"""将多资产影响汇总为事件研判，按输入版本提交任务，保存结论和来源。"""

import hashlib
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timezone

from backend.analysis.analysis_prompts import (
    SYNTHESIS_VERSION,
    build_multi_asset_decision_prompt,
    synthesis_prompt_digest,
)
from backend.analysis.analysis_schemas import MultiAssetDecision
from backend.common.llm_call import llm_chat
from backend.config.config import ANALYSIS_MODEL_REGISTRY
from backend.event_analysis.contracts import ASSET_SCOPES, AssetImpact
from backend.factor.pipeline import eligibility
from backend.factor.pipeline_contracts import snapshot_hash
from backend.factor.research_factor import find_direct_conflicts
from backend.factor.service import FactorExecutionSettings
from backend.repositories.factor_pipeline_repository import encoded


@dataclass(frozen=True)
class SynthesisSettings:
    model_name: str
    provider_model: str
    pipeline_version: str = SYNTHESIS_VERSION
    prompt_sha256: str = field(default_factory=synthesis_prompt_digest)
    as_of: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


def execution_settings(model_name, *, as_of=None):
    info = ANALYSIS_MODEL_REGISTRY.get(model_name, {})
    if not info.get("enabled"):
        raise ValueError("综合研判必须使用已启用的登记模型")
    return SynthesisSettings(model_name, info["provider_model"],
                             as_of=as_of or datetime.now(timezone.utc))


def source_reason(source, settings):
    """检查因子结果是否对应当前事件版本，返回阻止综合研判的具体原因。"""
    task = source.get("task")
    if not task or source["factor_analysis"]["status"] == "outdated":
        return "缺少当前有效的 P3 输入"
    if task["status"] not in {"completed", "skipped"}:
        return "P3 失败，等待重试" if task["status"] == "failed" else "等待 P3 完成"
    context = source["context"]
    policy = FactorExecutionSettings(settings.model_name, settings.model_name,
                                     settings.provider_model, settings.provider_model,
                                     as_of=settings.as_of)
    reason = eligibility(context, policy)
    if reason not in {None, "no_directional_current_impact"}:
        return reason
    if task["status"] == "skipped" and reason != "no_directional_current_impact":
        return "P3 本轮未完成发布"
    if task["status"] == "completed" and source.get("publication") is None:
        return "缺少 P3 完成发布凭证"
    return None


def input_digest(source):
    """用事件快照、分析轮次和因子发布内容生成摘要，任一输入更新均可识别。"""
    context, task = source["context"], source["task"]
    return hashlib.sha256(encoded({
        "p2_snapshot": snapshot_hash(context), "p2_run_id": context["p2_run_id"],
        "p3_key": task["task_key"], "p3_status": task["status"],
        "publication": source.get("publication"),
        "factors": source["research_factors"],
        "failed_assets": sorted(context.get("failed_assets", [])),
    }).encode()).hexdigest()


def task_key(source, settings):
    return "event-synthesis:" + hashlib.sha256(encoded([
        input_digest(source), settings.model_name, settings.provider_model,
        settings.pipeline_version, settings.prompt_sha256,
    ]).encode()).hexdigest()


def load_synthesis_context(source, settings):
    """只装入本轮已发布的研究依据，排除未发布提案及上次留存的资产结果。"""
    context = source["context"]
    return {"event": context["event"], "evidence": context["evidence"],
            "impacts": context["impacts"], "approved_applications": source["research_factors"],
            "failed_assets": context.get("failed_assets", []),
            "direct_conflicts": find_direct_conflicts(context["impacts"]),
            "data_cutoff_at": settings.as_of.isoformat()}


def _unique_subset(values, allowed, message):
    if len(values) != len(set(values)) or not set(values) <= set(allowed):
        raise ValueError(message)


def assemble_result(source, settings, decision=None):
    """沿用事件分析确认的金融字段，在发布前逐一核对模型引用。"""
    context = source["context"]
    impacts = context["impacts"]
    by_id = {i["id"]: i for i in impacts}
    factors = source["research_factors"]
    evidence = {e["id"] for e in context["evidence"] if e["authorization_scope"] == "public"}
    direct = find_direct_conflicts(impacts)
    conflicted = {i for pair in direct for i in pair}
    if decision is not None:
        explanations = {row.impact_id: row for row in decision.assessments}
        if len(explanations) != len(decision.assessments) or set(explanations) != set(by_id):
            raise ValueError("综合研判必须完整且唯一覆盖本轮所有影响")
    else:
        explanations = {}
    assessments = []
    for impact in impacts:
        validated = AssetImpact.from_payload(impact["asset_scope"], impact)
        allowed_evidence = set(impact["evidence_ids"]) & evidence
        allowed_apps = {f["application_id"] for f in factors if f["impact_id"] == impact["id"]}
        explanation = explanations.get(impact["id"])
        if explanation is not None:
            _unique_subset(explanation.application_ids, allowed_apps, "因子应用不属于本轮当前影响")
            _unique_subset(explanation.evidence_ids, allowed_evidence, "引用了未授权或跨影响证据")
            if impact["analysis_state"] == "impact_identified" and not explanation.evidence_ids:
                raise ValueError("有方向的综合说明必须引用对应影响证据")
        assessments.append({
            **{k: impact.get(k) for k in (
                "asset_scope", "instrument_id", "target_metric", "horizon", "analysis_state",
                "target_direction", "market_effect", "strength", "confidence", "invalidations",
            )},
            "strength": validated.strength,
            "confidence": validated.confidence,
            "impact_id": impact["id"],
            "synthesis_state": "conflicted" if impact["id"] in conflicted else impact["analysis_state"],
            "reason": explanation.reason if explanation else impact["reason"],
            "dominant_logic": explanation.dominant_logic if explanation else "本轮无合格方向影响",
            "application_ids": explanation.application_ids if explanation else [],
            "evidence_ids": explanation.evidence_ids if explanation else sorted(allowed_evidence),
            "information_gaps": explanation.information_gaps if explanation else [],
        })
    notes = []
    for note in decision.cross_asset_notes if decision is not None else []:
        _unique_subset(note.impact_ids, by_id, "跨资产说明引用了无效影响")
        related = {e for i in note.impact_ids for e in by_id[i]["evidence_ids"]} & evidence
        _unique_subset(note.evidence_ids, related, "跨资产说明引用了无效证据")
        notes.append(note.model_dump())
    failed = set(context.get("failed_assets", []))
    coverage = []
    for scope in ASSET_SCOPES:
        rows = [r for r in assessments if r["asset_scope"] == scope]
        coverage.append({"asset_scope": scope,
                         "status": "analysis_failed" if scope in failed else
                                   "available" if rows else "not_analyzed",
                         "impact_ids": [r["impact_id"] for r in rows]})
    return {
        "schema_version": settings.pipeline_version, "event_id": context["event"]["id"],
        "p2_run_id": context["p2_run_id"], "p3_task_id": source["task"]["id"],
        "context_sha256": input_digest(source), "p2_context_sha256": snapshot_hash(context),
        "model_name": settings.model_name, "provider_model": settings.provider_model,
        "prompt_sha256": settings.prompt_sha256, "data_cutoff_at": settings.as_of.isoformat(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overall_summary": decision.overall_summary if decision else
                           "本轮没有可用于因子提取的方向影响，各资产状态及信息缺口如下。",
        "assessments": assessments, "cross_asset_notes": notes,
        "conflicts": [{"impact_ids": list(pair)} for pair in direct], "coverage": coverage,
        "approved_factor_count": len({f["factor_id"] for f in factors}),
    }


def enqueue_event_synthesis(p3_task_id, *, connection=None, dry_run=False, repository=None):
    """只为已有有效因子输入的事件提交研判，复用相同输入版本的任务。"""
    from backend.repositories.event_synthesis_repository import EventSynthesisRepository

    repo = repository or EventSynthesisRepository.from_environment()
    with nullcontext(connection) if connection is not None else repo._connection() as conn:
        source = repo.load_source(p3_task_id, connection=conn)
        if not source.get("task"):
            return {"status": "skipped", "enqueued": False, "reason": "缺少当前 P3 输入"}
        settings = execution_settings(source["task"]["requested_model"])
        reason = source_reason(source, settings)
        if reason:
            return {"status": "skipped", "enqueued": False, "reason": reason}
        key = task_key(source, settings)
        if dry_run:
            existing = repo.get_by_key(key, connection=conn)
            return {"status": "dry_run", "enqueued": False, "would_enqueue": existing is None}
        result = repo.ensure_task(conn, source, settings, key)
        if connection is None:
            conn.commit()
    if connection is None and result["enqueued"]:
        from backend.task_execution.dispatcher import wake_dispatcher

        wake_dispatcher()
    return result


def run_event_synthesis(handle, *, stage_callback=None, repository=None, llm_caller=None):
    """读取当前证据，按方向信息决定是否生成解释，核对引用后发布并补算评分。"""
    from backend.repositories.event_synthesis_repository import EventSynthesisRepository

    repo = repository or EventSynthesisRepository.from_environment()
    task = repo.get_task(int(handle.domain_id))
    cutoff = datetime.fromisoformat(task["data_cutoff_at"]).replace(tzinfo=timezone.utc)
    settings = execution_settings(task["requested_model"], as_of=cutoff)
    source = repo.load_source(task["p3_task_id"])
    reason = source_reason(source, settings)
    if reason or task_key(source, settings) != task["task_key"]:
        repo.skip(handle, reason or "P2/P3、模型或提示词版本已变化")
        return
    repo.record_input(handle, load_synthesis_context(source, settings))
    directional = any(i["analysis_state"] == "impact_identified" and
                      i["target_direction"] in {"up", "down"}
                      for i in source["context"]["impacts"])
    decision = None
    if directional:
        if stage_callback:
            stage_callback("synthesizing", "正在归纳主导逻辑、证据和分歧")
        raw = (llm_caller or llm_chat)(
            build_multi_asset_decision_prompt(load_synthesis_context(source, settings)),
            model=settings.model_name, provider_model=settings.provider_model,
            call_source="event_synthesis", temperature=0.2, timeout=180, max_tokens=8000,
            response_format={"type": "json_object"}, extra_body={"enable_thinking": False},
        )
        repo.record_response(handle, raw)
        decision = MultiAssetDecision.model_validate_json(raw)
    result = assemble_result(source, settings, decision)
    if stage_callback:
        stage_callback("saving", "正在核对当前输入并保存综合研判")
    published = repo.complete_task(handle, source, settings, result)
    if published.get("schema_version"):
        from backend.recommend.scoring import score_completed_synthesis

        score_completed_synthesis(int(handle.domain_id))
    return published
