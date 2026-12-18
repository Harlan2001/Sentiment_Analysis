"""Batch control for the legacy analyzer; previews never create tasks or call models."""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path

from backend.analysis.batch_policy import BatchPolicy, NewsCursor
from backend.common.llm_budget import BatchStopped, RequestBudget, request_budget
from backend.repositories.analysis_batch_repository import BatchBusy, decode


class BatchExecutionMixin:
    def request_stop(self):
        self._stop = True

    def _rows(self, policy, cursor, size):
        return self.db_ops.get_pending_news_by_mode(
            mode=policy.mode, model_name=policy.model_name, limit=size,
            start_time=policy.start_time, end_time=policy.end_time,
            news_ids=list(policy.news_ids) or None, cursor=NewsCursor(**cursor) if cursor else None)

    async def run(self, batch_size=20, limit=100, mode="model_missing", start_time=None,
                  end_time=None, news_ids=None, *, dry_run=True, idempotency_key=None,
                  resume=False, cursor=None, max_cost_cny="0", input_cny_per_million=None,
                  output_cny_per_million=None, max_failure_rate=0.2, min_attempts=1,
                  stop_file=None, lease_seconds=120):
        from backend.config.config import ANALYSIS_MODEL_REGISTRY

        if not ANALYSIS_MODEL_REGISTRY.get(self.model_name, {}).get("enabled"):
            raise ValueError("须显式选择已启用的登记模型，禁止回退后标记为其他模型")
        if limit is None or not 10 <= lease_seconds <= 86400:
            raise ValueError("须提供最大条数及 10..86400 秒租约")
        if resume and not idempotency_key:
            raise ValueError("恢复必须指定原幂等键")
        explicit_end = end_time is not None
        if (resume or not dry_run) and idempotency_key and not end_time:
            previous = self.repository.read_job(idempotency_key)
            if previous:
                end_time = decode(previous["payload_json"])["policy"]["end_time"]
        policy = BatchPolicy(self.model_name, mode, start_time or "2026-09-14 00:00:00",
                             end_time or "", limit, batch_size, str(max_cost_cny),
                             input_cny_per_million, output_cny_per_million,
                             max_failure_rate, min_attempts, tuple(sorted(news_ids or [])), cursor)
        if dry_run:
            selected = []
            position = asdict(cursor) if cursor else None
            while len(selected) < policy.limit:
                rows = self._rows(policy, position, min(policy.batch_size, policy.limit - len(selected)))
                if not rows:
                    break
                selected.extend(rows)
                position = asdict(NewsCursor.from_row(rows[-1]))
            return {"status": "dry_run", "dry_run": True, "policy": policy.to_dict(),
                    "selected_count": len(selected), "selected": selected, "cursor": position,
                    "writes": 0, "llm_requests": 0}
        policy.require_execution_budget()
        if not idempotency_key or len(idempotency_key) > 200:
            raise ValueError("执行需要不超过 200 字符的幂等键")
        try:
            with self.repository.locked("batch:" + idempotency_key) as (conn, name):
                if not explicit_end:
                    previous = self.repository.read_job(idempotency_key)
                    if previous:
                        policy = replace(policy, end_time=decode(previous["payload_json"])["policy"]["end_time"])
                session = self.repository.open(conn, name, idempotency_key, policy,
                                               resume=resume, lease_seconds=lease_seconds)
                if session.replayed:
                    return {**session.state, "status": "completed_with_errors" if session.state["failed_news"] else "completed", "replayed": True,
                            "run_id": session.run_id, "dry_run": False}
                return await self._execute(session, policy, stop_file, lease_seconds)
        except BatchBusy:
            return {"status": "running", "accepted": False, "reason": "active_executor"}

    async def _execute(self, session, policy, stop_file, lease_seconds):
        from backend.config.config import get_analysis_model_info

        state = session.state
        state["stop_reason"] = None
        provider = get_analysis_model_info(self.model_name)["provider_model"]

        def stopping():
            return self._stop or (stop_file and Path(stop_file).exists()) or self.repository.stop_requested(session)

        def reserve(amount):
            if stopping():
                state["stop_reason"] = "manual_stop"
                raise BatchStopped("人工停止")
            total = Decimal(state["reserved_cost_cny"]) + amount
            if total > Decimal(policy.max_cost_cny):
                state["stop_reason"] = "cost_limit"
                raise BatchStopped("达到费用上限")
            state["reserved_cost_cny"] = str(total)
            state["requests"] += 1
            self.repository.save(session, lease_seconds=lease_seconds)

        def record(usage):
            state["prompt_tokens"] += usage["prompt_tokens"]
            state["completion_tokens"] += usage["completion_tokens"]
            state["usage_cost_estimate_cny"] = str(Decimal(state["usage_cost_estimate_cny"]) + Decimal(usage["cost_estimate_cny"]))
            if usage.get("bound_exceeded"):
                state["stop_reason"] = "billing_mismatch"
            self.repository.save(session, lease_seconds=lease_seconds)

        def finish_item(row, result):
            state["processed_news"] += 1
            state[{"success": "success_news", "failed": "failed_news", "skipped": "skipped_news"}[result["status"]]] += 1
            state["cursor"] = asdict(NewsCursor.from_row(row))
            state["inflight"] = None
            self.repository.save(session, lease_seconds=lease_seconds, event=result)

        async def heartbeat():
            while True:
                await asyncio.sleep(lease_seconds / 3)
                self.repository.save(session, lease_seconds=lease_seconds)

        def failure_limit():
            attempts = state["success_news"] + state["failed_news"]
            return state["failed_news"] and attempts >= policy.min_attempts and state["failed_news"] / attempts >= policy.max_failure_rate

        pulse = asyncio.create_task(heartbeat())
        error = None
        try:
            if state.get("inflight"):
                row = state["inflight"]
                exists = policy.mode == "model_missing" and self.db_ops.get_analysis_exists(row["news_id"], self.model_name)
                finish_item(row, {"news_id": row["news_id"], "status": "success" if exists else "failed",
                                  "reason": "reconciled_saved_result" if exists else "uncertain_interrupted_call_not_repeated"})
            while state["processed_news"] < policy.limit:
                if failure_limit():
                    state["stop_reason"] = "failure_rate"
                    break
                if stopping():
                    state["stop_reason"] = "manual_stop"
                    break
                rows = self._rows(policy, state["cursor"], min(policy.batch_size, policy.limit - state["processed_news"]))
                if not rows:
                    state["stop_reason"] = "exhausted"
                    break
                for row in rows:
                    if pulse.done():
                        pulse.result()
                    if stopping():
                        state["stop_reason"] = "manual_stop"
                        break
                    try:
                        with self.repository.locked(f"news:{self.model_name}:{row['news_id']}"):
                            current = self.db_ops.get_pending_news_by_mode(
                                policy.mode, limit=1, start_time=policy.start_time, end_time=policy.end_time,
                                news_ids=[row["news_id"]], model_name=self.model_name)
                            if not current:
                                finish_item(row, {"news_id": row["news_id"], "status": "skipped", "reason": "no_longer_eligible"})
                                continue
                            state["inflight"] = {"news_id": row["news_id"], "pub_time": str(row["pub_time"])}
                            self.repository.save(session, lease_seconds=lease_seconds)
                            before_requests = state["requests"]
                            guard = RequestBudget(provider, policy.input_cny_per_million,
                                                  policy.output_cny_per_million, reserve, record)
                            with request_budget(guard):
                                try:
                                    result = await self._process_single_news(row["news_id"], policy.mode == "force_rerun")
                                except BatchStopped:
                                    state["stop_reason"] = state["stop_reason"] or "request_guard"
                                    result = {"news_id": row["news_id"], "status": "failed",
                                              "reason": state["stop_reason"]}
                            if state["stop_reason"] in {"cost_limit", "manual_stop"} and state["requests"] == before_requests:
                                state["inflight"] = None
                                break
                            finish_item(row, result)
                    except BatchBusy:
                        state["stop_reason"] = "item_busy"
                        break
                    if failure_limit():
                        state["stop_reason"] = state["stop_reason"] or "failure_rate"
                    if state["stop_reason"]:
                        break
                if state["stop_reason"]:
                    break
            state["stop_reason"] = state["stop_reason"] or "limit"
        except (asyncio.CancelledError, KeyboardInterrupt):
            state["stop_reason"] = "cancelled"
        except Exception as exc:
            state["stop_reason"] = "executor_error"
            error = exc
        finally:
            pulse.cancel()
            await asyncio.gather(pulse, return_exceptions=True)
            terminal = state["stop_reason"] in {"exhausted", "limit"}
            status = ("completed_with_errors" if state["failed_news"] else "completed") if terminal else "paused"
            self.repository.save(session, lease_seconds=lease_seconds, status=status)
        if error:
            raise error
        return {**state, "status": status, "run_id": session.run_id, "dry_run": False,
                "effective_concurrency": 1}


def build_parser():
    parser = argparse.ArgumentParser(description="有界新闻分析；默认 dry-run，执行仅限 *_test")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--execute", action="store_true")
    action.add_argument("--dry-run", action="store_true")
    parser.add_argument("--model")
    parser.add_argument("--max-concurrent", type=int, default=1,
                        help="兼容参数；门控执行按新到旧逐条提交，有效并发为 1")
    parser.add_argument("--mode", choices=["model_missing", "force_rerun"], default="model_missing")
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--start-time", default="2026-09-14 00:00:00")
    parser.add_argument("--end-time")
    parser.add_argument("--news-ids")
    parser.add_argument("--idempotency-key")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--cursor-time")
    parser.add_argument("--cursor-id", type=int)
    parser.add_argument("--max-cost-cny", default="0")
    parser.add_argument("--input-cny-per-million")
    parser.add_argument("--output-cny-per-million")
    parser.add_argument("--max-failure-rate", type=float, default=0.2)
    parser.add_argument("--min-attempts", type=int, default=1)
    parser.add_argument("--stop-file")
    parser.add_argument("--stop-key")
    parser.add_argument("--recover-run-id", type=int)
    parser.add_argument("--inactive-evidence")
    return parser


async def main():
    args = build_parser().parse_args()
    from backend.analysis.analyzer_runner import NewsAnalyzerRunner
    from backend.common.database import DatabaseConfig, init_database
    from backend.config.config import MYSQL_CONFIG

    init_database(DatabaseConfig(**MYSQL_CONFIG))
    runner = NewsAnalyzerRunner(model_name=args.model, max_concurrent=args.max_concurrent)
    if args.stop_key:
        if not args.execute:
            raise ValueError("写入人工停止标记需要 --execute")
        result = {"stop_requested": runner.repository.request_stop(args.stop_key)}
    elif args.recover_run_id:
        result = runner.repository.recover(args.recover_run_id, dry_run=not args.execute,
                                           inactive_evidence=args.inactive_evidence)
    else:
        if bool(args.cursor_time) != bool(args.cursor_id):
            raise ValueError("cursor-time 和 cursor-id 必须一起提供")
        result = await runner.run(
            mode=args.mode, limit=args.limit, batch_size=args.batch_size, start_time=args.start_time,
            end_time=args.end_time, news_ids=[int(n) for n in args.news_ids.split(",")] if args.news_ids else None,
            cursor=NewsCursor(args.cursor_time, args.cursor_id) if args.cursor_time else None,
            dry_run=not args.execute, idempotency_key=args.idempotency_key, resume=args.resume,
            max_cost_cny=args.max_cost_cny, input_cny_per_million=args.input_cny_per_million,
            output_cny_per_million=args.output_cny_per_million, max_failure_rate=args.max_failure_rate,
            min_attempts=args.min_attempts, stop_file=args.stop_file)
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))
