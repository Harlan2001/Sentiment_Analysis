"""公共事件规范化与四资产独立影响分析服务。"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Callable

from backend.common.llm_call import llm_chat
from backend.common.llm_json import extract_json
from backend.config.config import get_analysis_model_info, get_default_analysis_model_name
from backend.event_analysis.contracts import ASSET_SCOPES, AssetImpact, NormalizedEvent
from backend.event_analysis.prompts import (
    ASSET_PROMPT_VERSIONS,
    PROMPT_BATCH_VERSION,
    asset_messages,
    normalization_messages,
)
from backend.repositories.event_analysis_repository import EventAnalysisRepository

logger = logging.getLogger(__name__)
DEDUP_VERSION = "event-dedup-v1"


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
) -> None:
    """规范化一次公共事件，再按资产逐一分析；单资产失败不会拖垮其他资产。"""
    repo = repository or EventAnalysisRepository.from_environment()
    task = repo.get_task(task_id)
    if not task or str(task.get("owner_username")) != owner_username:
        raise RuntimeError("事件分析任务不存在或当前用户无权访问")
    news = repo.get_news(int(task["news_id"]))
    if not news:
        raise RuntimeError("待分析新闻不存在")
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

    cutoff = datetime.now(timezone.utc).replace(tzinfo=None)
    impacts: list[dict[str, Any]] = []
    event_context = {
        "event_id": event["id"],
        "canonical_title": normalized.canonical_title,
        "event_type": normalized.event_type,
        "fact_state": normalized.fact_state,
        "summary": normalized.summary,
        "event_time": normalized.event_time.isoformat() if normalized.event_time else None,
    }
    for asset_scope in ASSET_SCOPES:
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
            for raw in raw_impacts:
                if not isinstance(raw, dict):
                    raise ValueError("impact 必须是对象")
                impact = AssetImpact.from_payload(asset_scope, raw)
                refs = impact.evidence_refs
                expected_ref = f"E{evidence['id']}"
                if refs and any(ref != expected_ref for ref in refs):
                    raise ValueError("模型引用了未提供的证据")
                item = asdict(impact)
                item["evidence_ids"] = [int(evidence["id"])] if expected_ref in refs else []
                item.pop("evidence_refs", None)
                item["prompt_version"] = ASSET_PROMPT_VERSIONS[asset_scope]
                impacts.append(item)
        except Exception as exc:
            logger.exception("事件资产影响分析失败: task=%s asset=%s", task_id, asset_scope)
            impacts.append(_failed_impact(asset_scope, str(exc) or exc.__class__.__name__))

    if impacts and all(item["analysis_state"] == "analysis_failed" for item in impacts):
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
    )


def enqueue_news_analysis(
    news_id: int,
    owner_username: str,
    *,
    model_name: str | None = None,
) -> dict[str, Any]:
    """幂等创建领域任务并进入统一持久化队列。"""
    from backend.task_execution.dispatcher import wake_dispatcher
    from backend.task_execution.queue import AITaskQueue

    repo = EventAnalysisRepository.from_environment()
    if not repo.get_news(news_id):
        raise LookupError("新闻不存在")
    task = repo.ensure_task(
        news_id,
        owner_username,
        requested_model=model_name or get_default_analysis_model_name(),
        prompt_version=PROMPT_BATCH_VERSION,
    )
    status = str(task.get("status"))
    if status in {"queued", "analyzing"}:
        return task
    queued = AITaskQueue.from_environment().enqueue(
        "event_analysis",
        int(task["id"]),
        allowed_statuses=("draft", "failed", "completed"),
        requested_model=model_name or get_default_analysis_model_name(),
    )
    if queued:
        wake_dispatcher()
        task["status"] = "queued"
    return task
