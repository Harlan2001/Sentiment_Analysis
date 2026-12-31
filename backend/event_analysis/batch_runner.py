"""同步执行指定样本的事件分析验证，每次调用模型前先持久化费用预留。"""

from __future__ import annotations

import time
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from backend.analysis.batch_policy import NewsCursor
from backend.common.llm_budget import BatchStopped, RequestBudget, request_budget
from backend.common.llm_call import llm_chat
from backend.config.config import get_analysis_model_info
from backend.event_analysis.batch_policy import content_hash, duplicate_key, qualification
from backend.event_analysis.service import EventAnalysisFailed, run_event_analysis
from backend.repositories.analysis_batch_repository import BatchBusy
from backend.repositories.base import ExecutionLeaseError
from backend.repositories.event_batch_repository import EventBatchRepository


class EventBatchRunner:
    def __init__(self, repository=None, llm_caller=None):
        self.repository = repository or EventBatchRepository.from_environment()
        self.llm_caller = llm_caller or llm_chat
        self._stop = False

    def request_stop(self):
        self._stop = True

    def run(
        self,
        policy,
        *,
        dry_run=True,
        idempotency_key=None,
        resume=False,
        retry_failed=False,
        stop_file=None,
        lease_seconds=600,
        owner="admin",
    ):
        """核对样本和已有任务，预览只选取新闻，执行时持有批次锁并恢复原断点。"""
        repo = self.repository
        repo.verify_target(policy.expected_server_uuid)
        rows = repo.selected_news(policy)
        if {r["id"] for r in rows} != set(policy.news_ids):
            raise ValueError("样本缺失或超出硬日期窗口，拒绝静默跳过")
        if any(content_hash(row) != dict(policy.news_hashes)[row["id"]] for row in rows):
            raise ValueError("来源正文哈希发生变化，需重新审阅样本")
        seen, preview = set(), []
        for row in rows:
            key = duplicate_key(row)
            reviewed = dict(policy.review_decisions).get(row["id"], "analyze")
            reason = qualification(row) or (reviewed if reviewed != "analyze" else None)
            reason = reason or ("duplicate_content" if key in seen else None)
            seen.add(key)
            if reason is None and repo.cached(row, policy):
                reason = "qualified_cached_p2"
            if reason is None and repo.duplicate_completed(row, policy):
                reason = "duplicate_completed_evidence"
            preview.append(
                {
                    "news_id": row["id"],
                    "pub_time": str(row["pub_time"]),
                    "decision": reason or "analyze",
                    "max_requests": 0 if reason else 5,
                }
            )
        if dry_run:
            return {
                "status": "dry_run",
                "selected": preview,
                "max_requests": sum(r["max_requests"] for r in preview),
                "writes": 0,
                "llm_requests": 0,
                "policy": policy.to_dict(),
            }
        policy.require_execution_budget()
        if get_analysis_model_info(policy.model_name)["provider_model"] != policy.provider_model:
            raise ValueError("登记的供应商模型与获批模型不一致")
        if not idempotency_key or len(idempotency_key) > 180 or not 10 <= lease_seconds <= 86400:
            raise ValueError("执行必须指定幂等键和有效租约")
        if retry_failed and not resume:
            raise ValueError("重试必须显式恢复同一幂等键，不得另建费用账本")
        try:
            with repo.locked("batch:" + idempotency_key) as (conn, lock):
                session = repo.open(
                    conn, lock, idempotency_key, policy, resume=resume, lease_seconds=lease_seconds
                )
                if session.replayed:
                    return {
                        **session.state,
                        "status": "completed",
                        "replayed": True,
                        "run_id": session.run_id,
                    }
                return self._execute(
                    session, policy, rows, preview, retry_failed, stop_file, lease_seconds, owner
                )
        except BatchBusy:
            return {"status": "paused", "accepted": False, "stop_reason": "active_executor"}

    def _execute(
        self, session, policy, rows, preview, retry_failed, stop_file, lease_seconds, owner
    ):
        """按新闻逐阶段执行验证，持续保存请求预留、阶段输出和租约，首个失败即暂停。"""
        repo, state = self.repository, session.state
        state.setdefault("items", {})
        state.setdefault("usage", [])
        state.setdefault("reserved_input_tokens", 0)
        state.setdefault("failed_attempts", 0)
        state["stop_reason"] = None
        handle = None
        guard = None

        def counts():
            """仅把已完成和失败的新闻计入失败率，达到最小尝试数后才判断是否超限。"""
            statuses = [item.get("status") for item in state["items"].values()]
            state["success_news"] = statuses.count("completed")
            state["skipped_news"] = statuses.count("skipped")
            state["failed_news"] = statuses.count("failed")
            state["processed_news"] = sum(
                status in {"completed", "skipped", "failed"} for status in statuses
            )
            attempts = state["success_news"] + state["failed_news"]
            state["failure_rate"] = state["failed_news"] / attempts if attempts else 0
            state["failure_rate_exceeded"] = bool(
                state["failed_news"]
                and attempts >= policy.min_attempts
                and state["failure_rate"] >= policy.max_failure_rate
            )

        def save(status="running"):
            counts()
            repo.save(session, lease_seconds=lease_seconds, status=status)

        def check_stop():
            """每次进入模型阶段前核对停止信号、批次锁和子任务租约，避免失去所有权后继续执行。"""
            if (
                self._stop
                or (stop_file and Path(stop_file).exists())
                or repo.stop_requested(session)
            ):
                state["stop_reason"] = "manual_stop"
                raise BatchStopped("人工停止")
            save()  # 每个阶段和每次模型调用前都核对命名锁归属。
            if handle is not None and not repo.heartbeat_news(handle, lease_seconds):
                raise ExecutionLeaseError("P2 子任务租约失效")

        def reserve(amount):
            """发送前检查停止条件和剩余计划额度，将本次预留持久化后才允许调用。"""
            check_stop()
            if state["requests"] >= policy.max_requests:
                state["stop_reason"] = "request_limit"
                raise BatchStopped("达到获批实际请求上限")
            total = Decimal(state["reserved_cost_cny"]) + amount
            if total > Decimal(policy.max_cost_cny):
                state["stop_reason"] = "cost_limit"
                raise BatchStopped("达到费用上限")
            if state["reserved_input_tokens"] + guard.prompt_bound > 682259:
                state["stop_reason"] = "input_limit"
                raise BatchStopped("达到输入预留上限")
            # 第三个连接串行化跨批次的计划预留，直接用它查询可避免再占一个连接。
            with repo.locked("p2-plan-budget:" + policy.approved_plan_sha256) as (plan_conn, _):
                repo.require_original_paid_ledger(plan_conn, policy, session.run_id)
                state["reserved_input_tokens"] += guard.prompt_bound
                state["reserved_cost_cny"] = str(total)
                state["requests"] += 1
                state["inflight"] = {
                    "news_id": row["id"],
                    "stage": active_stage,
                    "request": state["requests"],
                }
                save()  # 发送前持久化预留记录，重启后继续沿用。

        def record(usage):
            """累计实际用量和估算费用，发现超出预留或用量不一致时记录停止原因。"""
            state["prompt_tokens"] += usage["prompt_tokens"]
            state["completion_tokens"] += usage["completion_tokens"]
            state["usage_cost_estimate_cny"] = str(
                Decimal(state["usage_cost_estimate_cny"]) + Decimal(usage["cost_estimate_cny"])
            )
            state["usage"].append(
                {
                    **usage,
                    "news_id": row["id"],
                    "stage": active_stage,
                    "model": policy.provider_model,
                    "request": state["requests"],
                }
            )
            if not usage["usage_available"]:
                state["stop_reason"] = "unknown_billing"
            if usage["bound_exceeded"]:
                state["stop_reason"] = "billing_mismatch"
            save()

        active_stage = ""
        try:
            if state.get("inflight"):
                state["stop_reason"] = "uncertain_interrupted_request"
                raise BatchStopped("中断请求状态未知，禁止自动重发；须先核对供应商账单与响应")
            for row, decision in zip(rows, preview, strict=True):
                item = state["items"].setdefault(
                    str(row["id"]), {"stages": {}, "status": "pending"}
                )
                if item["status"] in {"completed", "skipped"}:
                    continue
                if item["status"] == "failed" and not retry_failed:
                    state["stop_reason"] = "explicit_retry_required"
                    break
                check_stop()
                with repo.locked(f"p2-evidence:{policy.model_name}:{duplicate_key(row)}"):
                    # 拿到新闻锁后重新检查记录，防止重叠批次重复付费。
                    reason = decision["decision"] if decision["decision"] != "analyze" else None
                    if reason is None and repo.cached(row, policy):
                        reason = "qualified_cached_p2"
                    if reason is None and repo.duplicate_completed(row, policy):
                        reason = "duplicate_completed_evidence"
                    if reason:
                        item.update(status="skipped", reason=reason)
                        state["cursor"] = asdict(NewsCursor(str(row["pub_time"]), row["id"]))
                        save()
                        continue
                    handle = repo.claim_news(
                        row["id"],
                        owner,
                        policy,
                        session.run_id,
                        lease_seconds=lease_seconds,
                        previous_run_id=item.get("child_run_id"),
                    )
                    item["child_run_id"] = handle.run_id
                    item["task_id"] = int(handle.domain_id)
                    item["status"] = "running"
                    save()

                    def caller(messages, **kwargs):
                        """恢复时复用已收到的阶段响应，只对允许重新执行的阶段发出新请求。"""
                        nonlocal active_stage, guard
                        check_stop()
                        active_stage = kwargs["call_source"]
                        stage = item["stages"].get(active_stage)
                        if stage and stage["status"] == "received":
                            return stage["raw"]
                        if stage and stage["status"] == "failed" and not retry_failed:
                            raise BatchStopped("失败阶段须显式重试")
                        guard = RequestBudget(
                            policy.provider_model,
                            policy.input_cny_per_million,
                            policy.output_cny_per_million,
                            reserve,
                            record,
                            strict_usage=True,
                        )
                        started = time.monotonic()
                        before = state["requests"]
                        try:
                            with request_budget(guard):
                                raw = self.llm_caller(messages, **kwargs)
                            # 自定义调用方也必须经过持久化的请求预留。
                            if state["requests"] != before + 1:
                                raise BatchStopped("模型调用未经过实际请求门控")
                            item["stages"][active_stage] = {
                                "status": "received",
                                "raw": raw,
                                "latency_ms": int((time.monotonic() - started) * 1000),
                            }
                            state["inflight"] = None
                            save()
                            return raw
                        except Exception as exc:
                            item["stages"][active_stage] = {
                                "status": "failed",
                                "error_type": type(exc).__name__,
                                "latency_ms": int((time.monotonic() - started) * 1000),
                            }
                            # 请求异常时远端可能已经计费，继续保留预留金额。
                            if state["requests"] > before:
                                state["stop_reason"] = state["stop_reason"] or "unknown_billing"
                            save()
                            raise

                    def validated(stage):
                        item["stages"][stage]["validated"] = True
                        save()

                    try:
                        run_event_analysis(
                            int(handle.domain_id),
                            owner,
                            lease_token=handle.lease_token,
                            run_id=handle.run_id,
                            repository=repo.event_repository(),
                            llm_caller=caller,
                            data_cutoff_at=policy.cutoff_utc,
                            fail_fast=True,
                            strict_coverage=True,
                            on_stage_validated=validated,
                        )
                    except EventAnalysisFailed:
                        # 校验失败时保留已完成阶段和已知费用。显式重试时跳过无效响应缓存。
                        item["stages"][active_stage]["status"] = "invalid"
                        raise
                    item["status"] = "completed"
                    state["cursor"] = asdict(NewsCursor(str(row["pub_time"]), row["id"]))
                    save()
                    handle = None
            state["stop_reason"] = state["stop_reason"] or "exhausted"
        except Exception as exc:
            # 首个请求、结构校验或任务失败后停止整个批次。
            state["stop_reason"] = state["stop_reason"] or type(exc).__name__
            if handle is not None:
                stage = item["stages"].get(active_stage, {})
                if stage.get("status") == "received" and not stage.get("validated"):
                    stage["status"] = "invalid"
                item["status"] = "failed"
                item["error_type"] = type(exc).__name__
                state["failed_attempts"] += 1
                repo.fail_news(handle, f"P2 批次停止：{type(exc).__name__}")
                counts()
                if state["failure_rate_exceeded"] and state["stop_reason"] == type(exc).__name__:
                    state["stop_reason"] = "failure_rate"
            state["last_error_type"] = type(exc).__name__
        finally:
            status = "completed" if state["stop_reason"] == "exhausted" else "paused"
            save(status)
        return {**state, "status": status, "run_id": session.run_id, "effective_concurrency": 1}
