"""Shared P3 event flow and a bounded validation adapter; starts no background executor."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.analysis.batch_policy import BatchPolicy
from backend.common.llm_budget import BatchStopped, RequestBudget, request_budget
from backend.common.llm_call import llm_chat
from backend.config.config import get_analysis_model_info
from backend.event_analysis.policy import NEWS_START, local_datetime
from backend.factor.pipeline_contracts import PIPELINE_VERSION, Extraction, Review, snapshot_hash
from backend.factor.pipeline_prompts import extraction_messages, prompt_digest, reviewer_messages
from backend.repositories.analysis_batch_repository import BatchBusy
from backend.repositories.factor_pipeline_repository import FactorPipelineRepository


@dataclass(frozen=True)
class FactorPipelinePolicy(BatchPolicy):
    context_hashes: tuple[tuple[int, str], ...] = ()
    validation_cutoff_at: str = ""
    expected_server_uuid: str = ""
    provider_model: str = "deepseek-v4.1-flash-1017"
    reviewer_model: str = "deepseek"
    reviewer_provider_model: str = "deepseek-v4.1-flash-1017"
    max_requests: int = 6
    approved_plan_sha256: str = ""
    pricing_reference: str = ""
    pipeline_version: str = PIPELINE_VERSION
    prompt_sha256: str = ""

    def __post_init__(self):
        object.__setattr__(self, "start_time", str(max(local_datetime(self.start_time), NEWS_START)))
        super().__post_init__()
        if (
            self.mode != "model_missing"
            or self.cursor is not None
            or not self.news_ids
            or len(set(self.news_ids)) != len(self.news_ids)
        ):
            raise ValueError("P3 必须显式选择非重复新闻，恢复使用阶段账本")
        if (
            not 1 <= len(self.news_ids) <= self.limit <= 6
            or self.batch_size != 1
            or not 1 <= self.max_requests <= 12
        ):
            raise ValueError("P3 最多6个代表性事件，批次1，不允许全量默认")
        import re

        hashes = dict(self.context_hashes)
        if set(hashes) != set(self.news_ids) or any(
            not re.fullmatch("[0-9a-f]{64}", h) for h in hashes.values()
        ):
            raise ValueError("每条来源必须绑定 current P2 快照")
        if not re.fullmatch("[0-9a-f]{64}", self.approved_plan_sha256):
            raise ValueError("缺少本次任务授权清单引用")
        cutoff = datetime.fromisoformat(self.validation_cutoff_at.replace("Z", "+00:00"))
        if cutoff.tzinfo is None or cutoff.astimezone(ZoneInfo("Asia/Shanghai")).replace(
            tzinfo=None
        ) != datetime.fromisoformat(self.end_time):
            raise ValueError("P3 数据截止点与发布时间窗口不一致")
        if self.pipeline_version != PIPELINE_VERSION or (
            self.prompt_sha256 and self.prompt_sha256 != prompt_digest()
        ):
            raise ValueError("P3 提示词/程序版本变化，需重新预览")
        object.__setattr__(self, "prompt_sha256", prompt_digest())

    def require_execution_budget(self):
        super().require_execution_budget()
        if (
            self.provider_model != "deepseek-v4.1-flash-1017"
            or self.reviewer_provider_model != self.provider_model
        ):
            raise ValueError("本次核定单价只适用于获批的固定 DeepSeek 模型")
        if Decimal(self.max_cost_cny) > Decimal("0.50"):
            raise ValueError("本轮小样本费用上限为0.50元")
        if not self.expected_server_uuid or not self.pricing_reference:
            raise ValueError("缺少身份或计价依据")


def eligibility(context, policy):
    if local_datetime(context["pub_time"]) < NEWS_START:
        return "news_before_analysis_start"
    if not context["evidence"] or any(
        e["authorization_scope"] != "public" for e in context["evidence"]
    ):
        return "missing_or_non_public_evidence"
    end = datetime.fromisoformat(policy.end_time)
    utc = (
        datetime.fromisoformat(policy.validation_cutoff_at.replace("Z", "+00:00"))
        .astimezone(ZoneInfo("UTC"))
        .replace(tzinfo=None)
    )
    for evidence in context["evidence"]:
        available = datetime.fromisoformat(str(evidence["available_at"]))
        if available.tzinfo:
            available = available.astimezone(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None)
        if available > end:
            return "evidence_after_cutoff"
    if any(
        (
            datetime.fromisoformat(str(i["data_cutoff_at"]))
            .astimezone(ZoneInfo("UTC"))
            .replace(tzinfo=None)
            if datetime.fromisoformat(str(i["data_cutoff_at"])).tzinfo
            else datetime.fromisoformat(str(i["data_cutoff_at"]))
        )
        > utc
        for i in context["impacts"]
    ):
        return "impact_after_cutoff"
    if not any(
        i["analysis_state"] == "impact_identified"
        and i.get("target_direction") in {"up", "down"}
        and i.get("horizon")
        for i in context["impacts"]
    ):
        return "no_directional_current_impact"
    return None


def analyze_event_context(context, policy, *, call, publish, before_publish=lambda: None):
    """The event business flow shared by queued tasks and sample validation batches."""
    extraction = call(
        "factor_extract", extraction_messages(context), policy.model_name,
        policy.provider_model, Extraction,
    )
    review = call(
        "factor_review", reviewer_messages(context, extraction), policy.reviewer_model,
        policy.reviewer_provider_model, Review,
    ) if extraction.factors else Review(reviews=[])
    before_publish()
    return publish(context, extraction, review)


class FactorPipelineRunner:
    def __init__(self, repository=None, llm_caller=None):
        self.repository = repository or FactorPipelineRepository()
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
        stop_file=None,
        lease_seconds=600,
    ):
        repo = self.repository
        repo.verify_target(policy.expected_server_uuid)
        contexts = repo.contexts(policy)
        if {c["news_id"] for c in contexts} != set(policy.news_ids):
            raise ValueError("P3 来源缺失、超窗或 P2 未完成")
        if any(snapshot_hash(c) != dict(policy.context_hashes)[c["news_id"]] for c in contexts):
            raise ValueError("P2 current 快照已变化")
        seen = set()
        selected = []
        for context in contexts:
            event_id = context["event"]["id"]
            reason = "duplicate_event" if event_id in seen else eligibility(context, policy)
            seen.add(event_id)
            if reason is None and repo.cached(context, policy):
                reason = "completed_p3_version"
            selected.append(
                {
                    "news_id": context["news_id"],
                    "event_id": event_id,
                    "pub_time": context["pub_time"],
                    "decision": reason or "extract_and_review",
                    "max_requests": 0 if reason else 2,
                }
            )
        if dry_run:
            return {
                "status": "dry_run",
                "selected": selected,
                "max_requests": sum(r["max_requests"] for r in selected),
                "writes": 0,
                "llm_requests": 0,
            }
        policy.require_execution_budget()
        for name, provider in [
            (policy.model_name, policy.provider_model),
            (policy.reviewer_model, policy.reviewer_provider_model),
        ]:
            if get_analysis_model_info(name)["provider_model"] != provider:
                raise ValueError("P3 模型未按登记配置，禁止回退")
        if not idempotency_key or len(idempotency_key) > 180 or not 10 <= lease_seconds <= 86400:
            raise ValueError("须明确幂等键和租约")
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
                return self._execute(session, policy, contexts, selected, stop_file, lease_seconds)
        except BatchBusy:
            return {"status": "paused", "reason": "active_executor"}

    def _execute(self, session, policy, contexts, selected, stop_file, lease_seconds):
        repo = self.repository
        state = session.state
        state.setdefault("items", {})
        state.setdefault("usage", [])
        state["stop_reason"] = None
        current_item = None
        context = None
        stage = ""
        guard = None

        def save(status="running"):
            states = [i.get("status") for i in state["items"].values()]
            state.update(
                processed_news=sum(s in {"completed", "skipped", "failed"} for s in states),
                success_news=states.count("completed"),
                skipped_news=states.count("skipped"),
                failed_news=states.count("failed"),
            )
            repo.save(session, lease_seconds=lease_seconds, status=status)

        def stop():
            if (
                self._stop
                or (stop_file and Path(stop_file).exists())
                or repo.stop_requested(session)
            ):
                state["stop_reason"] = "manual_stop"
                raise BatchStopped("P3 人工停止")
            save()

        def reserve(amount):
            stop()
            if state["requests"] >= policy.max_requests:
                state["stop_reason"] = "request_limit"
                raise BatchStopped("P3 请求上限")
            total = Decimal(state["reserved_cost_cny"]) + amount
            if total > Decimal(policy.max_cost_cny):
                state["stop_reason"] = "cost_limit"
                raise BatchStopped("P3 费用上限")
            with repo.locked("p3-plan-budget:" + policy.approved_plan_sha256) as (conn, _):
                repo.require_original_paid_ledger(conn, policy, session.run_id)
                state["reserved_cost_cny"] = str(total)
                state["requests"] += 1
                state["inflight"] = {
                    "event_id": context["event"]["id"],
                    "stage": stage,
                    "request": state["requests"],
                }
                save()

        def record(usage):
            state["prompt_tokens"] += usage["prompt_tokens"]
            state["completion_tokens"] += usage["completion_tokens"]
            state["usage_cost_estimate_cny"] = str(
                Decimal(state["usage_cost_estimate_cny"]) + Decimal(usage["cost_estimate_cny"])
            )
            state["usage"].append(
                {
                    **usage,
                    "event_id": context["event"]["id"],
                    "stage": stage,
                    "request": state["requests"],
                    "provider_model": guard.provider,
                }
            )
            if not usage["usage_available"]:
                state["stop_reason"] = "unknown_billing"
            if usage["bound_exceeded"]:
                state["stop_reason"] = "billing_mismatch"
            save()

        def call(name, messages, short_model, provider, schema):
            nonlocal stage, guard
            stop()
            stage = name
            cached = current_item["stages"].get(stage)
            if cached and cached["status"] == "validated":
                return schema.model_validate_json(cached["raw"])
            if cached:
                raise BatchStopped("P3 失败或未知响应须人工核对，不自动追加调用")
            guard = RequestBudget(
                provider,
                policy.input_cny_per_million,
                policy.output_cny_per_million,
                reserve,
                record,
                strict_usage=True,
            )
            started = time.monotonic()
            before = state["requests"]
            with request_budget(guard):
                raw = self.llm_caller(
                    messages,
                    model=short_model,
                    provider_model=provider,
                    call_source=name,
                    temperature=0.1,
                    timeout=180,
                    max_tokens=2000,
                    response_format={"type": "json_object"},
                    extra_body={"enable_thinking": False},
                )
            if state["requests"] != before + 1:
                raise BatchStopped("模型绕过实际请求门控")
            current_item["stages"][stage] = {
                "status": "received",
                "raw": raw,
                "latency_ms": int((time.monotonic() - started) * 1000),
            }
            state["inflight"] = None
            save()
            result = schema.model_validate_json(raw)
            current_item["stages"][stage]["status"] = "validated"
            save()
            return result

        try:
            if state.get("inflight"):
                raise BatchStopped("中断请求外部状态未知，禁止自动重发")
            for context, selection in zip(contexts, selected, strict=True):
                current_item = state["items"].setdefault(
                    str(context["news_id"]), {"status": "pending", "stages": {}}
                )
                if current_item["status"] in {"completed", "skipped"}:
                    continue
                if current_item["status"] == "failed":
                    raise BatchStopped("失败项须人工核对后恢复，不能自动重跑")
                stop()
                with repo.locked("p3-event:" + str(context["event"]["id"])):
                    reason = (
                        selection["decision"]
                        if selection["decision"] != "extract_and_review"
                        else None
                    )
                    cached = repo.cached(context, policy)
                    if reason or cached:
                        current_item.update(
                            status="skipped", reason=reason or "completed_p3_version"
                        )
                        save()
                        continue
                    current_item["status"] = "running"
                    save()
                    publication = analyze_event_context(
                        context, policy, call=call, before_publish=stop,
                        publish=lambda c, e, r: repo.publish(c, e, r, policy, session),
                    )
                    current_item.update(status="completed", publication=publication)
                    state["cursor"] = {
                        "pub_time": context["pub_time"],
                        "news_id": context["news_id"],
                    }
                    save()
            state["stop_reason"] = "exhausted"
        except Exception as exc:
            state["stop_reason"] = state["stop_reason"] or type(exc).__name__
            state["last_error_type"] = type(exc).__name__
            if current_item is not None:
                current_item.update(status="failed", error_type=type(exc).__name__)
            save()
            attempts = state["success_news"] + state["failed_news"]
            state["failure_rate"] = state["failed_news"] / attempts if attempts else 0
            state["failure_rate_exceeded"] = (
                attempts >= policy.min_attempts and state["failure_rate"] >= policy.max_failure_rate
            )
        finally:
            status = "completed" if state["stop_reason"] == "exhausted" else "paused"
            save(status)
        return {**state, "status": status, "run_id": session.run_id}
