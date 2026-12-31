"""公共事件规范化与四资产独立影响分析服务。"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Callable

from backend.common.datetime_util import local_datetime, local_now
from backend.common.llm_budget import BatchStopped
from backend.common.llm_call import llm_chat
from backend.common.llm_json import extract_json
from backend.config.config import get_analysis_model_info, get_default_analysis_model_name
from backend.event_analysis.contracts import ASSET_SCOPES, AssetImpact, NormalizedEvent
from backend.event_analysis.policy import NEWS_START, news_eligible
from backend.event_analysis.prompts import (
    ASSET_PROMPT_VERSIONS,
    PROMPT_BATCH_VERSION,
    asset_messages,
    normalization_messages,
)
from backend.repositories.base import ExecutionLeaseError
from backend.repositories.event_analysis_repository import EventAnalysisRepository

logger = logging.getLogger(__name__)
DEDUP_VERSION = "event-dedup-v1"


class EventAnalysisFailed(RuntimeError):
    """有限批次保存各资产的成功和失败状态后终止。"""


def _fingerprint(*parts: str) -> str:
    normalized = "|".join(
        re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", (part or "").lower())
        for part in parts
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _event_keys(event: NormalizedEvent) -> tuple[str, str]:
    day = event.event_time.date().isoformat() if event.event_time else "unknown-date"
    family_key = _fingerprint(event.family_title or event.canonical_title, event.event_type)
    event_key = _fingerprint(event.canonical_title, event.event_type, day)
    return event_key, family_key


def _naive_utc(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _provider_model(short_name: str) -> str:
    return str(get_analysis_model_info(short_name).get("provider_model") or short_name)


def _call_json(
    messages: list[dict[str, str]],
    *,
    model_name: str,
    provider_model: str,
    call_source: str,
    llm_caller: Callable[..., str],
) -> dict[str, Any]:
    """使用统一的模型参数执行单次事件分析，解析回复并校验顶层 JSON 结构。"""
    raw = llm_caller(
        messages,
        model=model_name,
        provider_model=provider_model,
        call_source=call_source,
        temperature=0.1,
        timeout=180,
        max_tokens=2000,
        response_format={"type": "json_object"},
        extra_body={"enable_thinking": False},
    )
    return extract_json(raw)


def _failed_impact(asset_scope: str, reason: str) -> dict[str, Any]:
    """为失败资产记录模型、错误与来源，避免将分析失败误报为没有影响。"""
    metric = {
        "cgb": "yield",
        "credit": "credit_spread",
        "futures": "futures_price",
        "ust": "yield",
    }[asset_scope]
    return {
        "asset_scope": asset_scope,
        "instrument_id": "ALL",
        "target_metric": metric,
        "target_direction": None,
        "market_effect": None,
        "analysis_state": "analysis_failed",
        "horizon": None,
        "strength": None,
        "confidence": None,
        "reason": reason[:1000],
        "transmission_path": [],
        "decomposition": {},
        "invalidations": [],
        "evidence_ids": [],
        "prompt_version": ASSET_PROMPT_VERSIONS[asset_scope],
    }


def run_event_analysis(
    task_id: int,
    owner_username: str,
    *,
    lease_token: str,
    run_id: int,
    stage_callback: Callable[[str, str], None] | None = None,
    repository: EventAnalysisRepository | None = None,
    llm_caller: Callable[..., str] = llm_chat,
    data_cutoff_at: datetime | None = None,
    fail_fast: bool = False,
    strict_coverage: bool = False,
    on_stage_validated: Callable[[str], None] | None = None,
) -> None:
    """规范化一次公共事件，再按资产逐一分析；单资产失败不会拖垮其他资产。"""
    repo = repository or EventAnalysisRepository.from_environment()
    task = repo.get_task(task_id)
    if not task or str(task.get("owner_username")) != owner_username:
        raise RuntimeError("事件分析任务不存在或当前用户无权访问")
    news = repo.get_news(int(task["news_id"]))
    if not news:
        raise RuntimeError("待分析新闻不存在")
    if not news_eligible(news) or not str(news.get("content") or "").strip():
        repo.skip_task(task_id, lease_token, run_id, "不在2026-11-22起的分析范围或正文为空")
        return
    model_name = str(task.get("requested_model") or get_default_analysis_model_name())
    provider_model = _provider_model(model_name)

    if stage_callback:
        stage_callback("normalizing", "正在建立证据版本并规范化公共事件")
    evidence = repo.upsert_news_evidence(news)
    normalized_payload = _call_json(
        normalization_messages(news, int(evidence["id"])),
        model_name=model_name,
        provider_model=provider_model,
        call_source="event_normalization",
        llm_caller=llm_caller,
    )
    normalized = NormalizedEvent.from_payload(normalized_payload)
    if on_stage_validated:
        on_stage_validated("event_normalization")
    event_key, family_key = _event_keys(normalized)
    available_at = evidence.get("available_at") or news.get("pub_time") or datetime.now()
    event = repo.upsert_event(
        event_key=event_key,
        family_key=family_key,
        canonical_title=normalized.canonical_title,
        family_title=normalized.family_title,
        event_type=normalized.event_type,
        fact_state=normalized.fact_state,
        summary=normalized.summary,
        event_time=_naive_utc(normalized.event_time),
        event_time_precision=normalized.event_time_precision,
        published_at=news.get("pub_time"),
        available_at=available_at,
        dedup_version=DEDUP_VERSION,
        is_material_update=normalized.is_material_update,
    )
    repo.link_evidence(
        int(event["id"]), int(evidence["id"]), quote_text=str(evidence.get("excerpt") or "")[:2000]
    )

    cutoff = _naive_utc(data_cutoff_at or datetime.now(timezone.utc))
    impacts: list[dict[str, Any]] = []
    event_context = {
        "event_id": event["id"],
        "canonical_title": normalized.canonical_title,
        "event_type": normalized.event_type,
        "fact_state": normalized.fact_state,
        "summary": normalized.summary,
        "event_time": normalized.event_time.isoformat() if normalized.event_time else None,
    }
    failure = None
    for asset_index, asset_scope in enumerate(ASSET_SCOPES):
        if stage_callback:
            stage_callback(f"analyzing_{asset_scope}", f"正在独立分析 {asset_scope} 资产影响")
        try:
            payload = _call_json(
                asset_messages(
                    asset_scope,
                    event_context,
                    evidence,
                    data_cutoff=cutoff.isoformat(),
                ),
                model_name=model_name,
                provider_model=provider_model,
                call_source=f"event_impact_{asset_scope}",
                llm_caller=llm_caller,
            )
            raw_impacts = payload.get("impacts")
            if not isinstance(raw_impacts, list) or not raw_impacts:
                raise ValueError("模型未返回 impacts 数组")
            asset_impacts = []
            for raw in raw_impacts:
                if not isinstance(raw, dict):
                    raise ValueError("impact 必须是对象")
                impact = AssetImpact.from_payload(asset_scope, raw)
                expected_metric = {"cgb":"yield", "credit":"credit_spread", "futures":"futures_price", "ust":"yield"}[asset_scope]
                if strict_coverage and impact.target_metric != expected_metric:
                    raise ValueError("模型混用了本资产目标指标")
                if strict_coverage and impact.analysis_state == "insufficient_evidence" and (
                    impact.strength is not None or impact.confidence is not None
                ):
                    raise ValueError("证据不足不得输出强度或置信度")
                if impact.analysis_state in {"analysis_failed", "not_analyzed"}:
                    raise ValueError("模型未完成本资产分析")
                refs = impact.evidence_refs
                expected_ref = f"E{evidence['id']}"
                if refs and any(ref != expected_ref for ref in refs):
                    raise ValueError("模型引用了未提供的证据")
                if (strict_coverage or impact.analysis_state == "impact_identified") and expected_ref not in refs:
                    raise ValueError("有方向影响必须引用给定证据")
                item = asdict(impact)
                item["evidence_ids"] = [int(evidence["id"])] if expected_ref in refs else []
                item.pop("evidence_refs", None)
                item["prompt_version"] = ASSET_PROMPT_VERSIONS[asset_scope]
                asset_impacts.append(item)
            keys = [(item["instrument_id"], item["target_metric"]) for item in asset_impacts]
            if len(keys) != len(set(keys)):
                raise ValueError("同资产标的指标重复")
            if strict_coverage and asset_scope == "ust" and {k[0] for k in keys} != {"2Y", "5Y", "10Y", "30Y"}:
                raise ValueError("美债必须分别覆盖 2Y/5Y/10Y/30Y")
            impacts.extend(asset_impacts)
            if on_stage_validated:
                on_stage_validated(f"event_impact_{asset_scope}")
        except (BatchStopped, ExecutionLeaseError):
            # 取消、计费或租约异常必须中断任务，不能仅标记单个资产失败。
            raise
        except Exception as exc:
            logger.exception("事件资产影响分析失败: task=%s asset=%s", task_id, asset_scope)
            impacts.append(_failed_impact(asset_scope, str(exc) or exc.__class__.__name__))
            if fail_fast:
                failure = type(exc).__name__
                impacts.extend(_failed_impact(scope, "前序资产失败，未发送请求")
                               for scope in ASSET_SCOPES[asset_index + 1:])
                break

    if not fail_fast and impacts and all(item["analysis_state"] == "analysis_failed" for item in impacts):
        raise RuntimeError("四资产影响分析全部失败；任务不得标记为 completed")

    if stage_callback:
        stage_callback("saving", "四资产分析已完成，正在原子保存结果")
    repo.complete_task(
        task_id,
        event_id=int(event["id"]),
        impacts=impacts,
        model_name=model_name,
        provider_model=provider_model,
        data_cutoff_at=cutoff,
        lease_token=lease_token,
        run_id=run_id,
        **({"task_status": "failed"} if failure else {}),
    )
    from backend.task_execution.dispatcher import wake_dispatcher

    wake_dispatcher()
    if failure:
        raise EventAnalysisFailed("资产分析失败；已保留成功资产与失败状态，批次停止")


def enqueue_news_analysis(
    news_id: int,
    owner_username: str,
    *,
    model_name: str | None = None,
    force: bool = False,
    repository: EventAnalysisRepository | None = None,
    submission_run_id: int | None = None,
) -> dict[str, Any]:
    """幂等创建领域任务并进入统一持久化队列。"""
    from backend.task_execution.dispatcher import wake_dispatcher
    repo = repository or EventAnalysisRepository.from_environment()
    news = repo.get_news(news_id)
    if not news:
        raise LookupError("新闻不存在")
    if not news_eligible(news) or not str(news.get("content") or "").strip():
        return {"news_id": news_id, "status": "skipped", "enqueued": False,
                "reason": "不在2026-11-22起的分析范围或正文为空"}
    model = model_name or get_default_analysis_model_name()
    _require_model(model)
    task = repo.enqueue_news_task(
        news_id, owner_username, model, PROMPT_BATCH_VERSION,
        force=force, submission_run_id=submission_run_id,
    )
    if task["enqueued"]:
        wake_dispatcher()
    return task


def _require_model(model: str) -> None:
    from backend.config.config import ANALYSIS_MODEL_REGISTRY

    if not ANALYSIS_MODEL_REGISTRY.get(model, {}).get("enabled"):
        raise ValueError("请选择已启用的登记模型")


def submit_news_analysis_pipeline(
    *, idempotency_key: str, owner_username: str, mode: str = "model_missing",
    model_name: str | None = None, news_ids: list[int] | None = None,
    start_time: str | None = None, end_time: str | None = None,
    batch_size: int = 20, dry_run: bool = False, resume: bool = False,
    repository: EventAnalysisRepository | None = None,
) -> dict[str, Any]:
    """按游标遍历全部符合条件的新闻并提交四资产任务，分页大小只控制单次读取量。"""
    from backend.task_execution.queue import TaskConflictError

    repo = repository or EventAnalysisRepository.from_environment()
    model = model_name or get_default_analysis_model_name()
    _require_model(model)
    if mode not in {"model_missing", "force_rerun"} or batch_size <= 0:
        raise ValueError("mode 无效或 batch_size 不是正数")
    if not idempotency_key.strip() or len(idempotency_key) > 200:
        raise ValueError("须提供1..200字符的幂等键")
    start = max(local_datetime(start_time), NEWS_START) if start_time else NEWS_START
    requested = {
        "owner_username": owner_username, "model_name": model, "mode": mode,
        "news_ids": sorted(set(news_ids)) if news_ids is not None else None,
        "start_time": start.isoformat(),
        "end_time": local_datetime(end_time).isoformat() if end_time else None,
    }

    def process(policy, state, conn=None, run_id=None):
        """按游标逐页提交新闻。已有分析结果时检查下游因子与研判任务，保存逐条进度。"""
        while rows := repo.pipeline_news(policy, state["cursor"], batch_size):
            for row in rows:
                if row.get("status") == "completed" and mode != "force_rerun":
                    p3 = repo.submit_factors_for_news(row["news_id"], dry_run=dry_run)
                    state["p3_queued_count"] += int(p3["enqueued"])
                    state["p3_eligible_count"] += int(p3.get("would_enqueue", False))
                    synthesis = p3.get("synthesis", {})
                    state["synthesis_queued_count"] += int(synthesis.get("enqueued", False))
                    state["synthesis_eligible_count"] += int(synthesis.get("would_enqueue", False))
                    if synthesis.get("status") == "completed":
                        from backend.recommend.scoring import score_completed_synthesis

                        scores = score_completed_synthesis(synthesis["id"], dry_run=dry_run)
                        for name in ("written", "unchanged", "pending", "failed", "eligible"):
                            state["score_" + name] += scores[name]
                can_submit = bool(str(row.get("title") or "").strip()) and bool(
                    str(row.get("content") or "").strip()
                )
                if mode != "force_rerun" and row.get("status") not in {None, "draft"}:
                    can_submit = False
                if dry_run:
                    state["selected"].append({
                        "news_id": row["news_id"], "pub_time": row["pub_time"],
                        "decision": "enqueue" if can_submit else "skip",
                    })
                    state["eligible_count"] += int(can_submit)
                elif can_submit:
                    try:
                        task = enqueue_news_analysis(
                            row["news_id"], owner_username, model_name=model,
                            force=mode == "force_rerun", repository=repo,
                            submission_run_id=run_id,
                        )
                        state["queued_count"] += int(task["enqueued"])
                        state["skipped_count"] += int(not task["enqueued"])
                    except LookupError:
                        state["skipped_count"] += 1
                else:
                    state["skipped_count"] += 1
                state["selected_count"] += 1
                state["cursor"] = {"pub_time": row["pub_time"], "news_id": row["news_id"]}
                if not dry_run:
                    repo.save_submission(conn, run_id, state)
        return state

    state = {"selected_count": 0, "queued_count": 0, "skipped_count": 0, "cursor": None,
             "p3_queued_count": 0, "p3_eligible_count": 0,
             "synthesis_queued_count": 0, "synthesis_eligible_count": 0}
    state.update({"score_" + name: 0 for name in ("written", "unchanged", "pending", "failed", "eligible")})
    if dry_run:
        policy = {**requested, "end_time": requested["end_time"] or local_now().isoformat()}
        if local_datetime(policy["end_time"]) < start:
            raise ValueError("截止时间早于分析起点")
        state.update(selected=[], eligible_count=0)
        return {**process(policy, state), "status": "dry_run", "dry_run": True,
                "policy": policy, "writes": 0, "llm_requests": 0}
    with repo.pipeline_submission(idempotency_key) as (conn, previous):
        if previous:
            policy = previous["payload_json"]
            if policy["request"] != requested:
                raise TaskConflictError("同一幂等键的模型、范围或模式不同")
            state = previous["result_json"] or state
            state.setdefault("p3_queued_count", 0)
            state.setdefault("p3_eligible_count", 0)
            state.setdefault("synthesis_queued_count", 0)
            state.setdefault("synthesis_eligible_count", 0)
            for name in ("written", "unchanged", "pending", "failed", "eligible"):
                state.setdefault("score_" + name, 0)
            run_id = previous["id"]
            if previous["status"] == "completed":
                return {**state, "status": "submitted", "dry_run": False,
                        "run_id": run_id, "replayed": True}
            if not resume:
                raise TaskConflictError("已有提交断点，请使用原幂等键并设置 resume=true")
        else:
            if resume:
                raise ValueError("恢复键不存在")
            policy = {**requested, "end_time": requested["end_time"] or local_now().isoformat(),
                      "request": requested}
            if local_datetime(policy["end_time"]) < start:
                raise ValueError("截止时间早于分析起点")
            run_id = repo.start_submission(conn, idempotency_key, policy)
        try:
            process(policy, state, conn, run_id)
        except Exception:
            repo.save_submission(conn, run_id, state, status="paused")
            raise
        repo.save_submission(conn, run_id, state, status="completed")
        return {**state, "status": "submitted", "dry_run": False, "run_id": run_id}
