"""在统一任务队列上提交和执行事件因子分析，按事件版本保存结果。"""

from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timezone

from backend.common.datetime_util import SHANGHAI
from backend.common.llm_call import llm_chat
from backend.config.config import ANALYSIS_MODEL_REGISTRY
from backend.factor.pipeline import analyze_event_context, eligibility
from backend.factor.pipeline_contracts import PIPELINE_VERSION, Extraction, Review
from backend.factor.pipeline_prompts import prompt_digest
from backend.repositories.factor_analysis_task_repository import FactorAnalysisTaskRepository
from backend.repositories.factor_pipeline_repository import FactorPipelineRepository


@dataclass(frozen=True)
class FactorExecutionSettings:
    model_name: str
    reviewer_model: str
    provider_model: str
    reviewer_provider_model: str
    pipeline_version: str = PIPELINE_VERSION
    prompt_sha256: str = field(default_factory=prompt_digest)
    as_of: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def end_time(self):
        return self.as_of.astimezone(SHANGHAI).replace(tzinfo=None).isoformat()

    @property
    def validation_cutoff_at(self):
        return self.as_of.isoformat()


def execution_settings(model_name, reviewer_model=None):
    """将登记模型解析为提取和复核所用的实际模型配置，拒绝未启用的模型。"""
    reviewer_model = reviewer_model or model_name
    for model in (model_name, reviewer_model):
        if not ANALYSIS_MODEL_REGISTRY.get(model, {}).get("enabled"):
            raise ValueError("P3 必须使用已启用的登记模型")
    return FactorExecutionSettings(
        model_name, reviewer_model, ANALYSIS_MODEL_REGISTRY[model_name]["provider_model"],
        ANALYSIS_MODEL_REGISTRY[reviewer_model]["provider_model"],
    )


def input_reason(context, settings):
    """将事件资格检查返回的原因代码转换为面向任务调用方的说明。"""
    reason = eligibility(context, settings)
    return {
        "news_before_analysis_start": "新闻早于2026-11-22，不进行多资产因子分析",
        "missing_or_non_public_evidence": "缺少可用于因子提取的公开证据",
        "evidence_after_cutoff": "证据晚于本轮分析时间",
        "impact_after_cutoff": "资产影响晚于本轮分析时间",
        "no_directional_current_impact": "本轮没有证据支持的方向影响，无需提取因子",
    }.get(reason, reason)


def enqueue_event_factors(
    news_id=None, *, p2_task_id=None, p2_run_id=None, connection=None, dry_run=False,
    repository=None, tasks=None,
):
    """按当前事件及证据版本确定任务身份，跳过不合格输入并复用重复提交。"""
    repo = repository or FactorPipelineRepository.from_environment()
    tasks = tasks or FactorAnalysisTaskRepository.from_environment()
    with nullcontext(connection) if connection is not None else repo._connection() as conn:
        context = repo.load_event_context(
            news_id, p2_task_id=p2_task_id, p2_run_id=p2_run_id, connection=conn,
        )
        if context is None:
            return {"status": "skipped", "enqueued": False, "reason": "缺少范围内已完成的P2"}
        settings = execution_settings(context["model_name"])
        key = repo.marker(context, settings)
        reason = input_reason(context, settings)
        if dry_run:
            existing = tasks.get_by_key(key, connection=conn)
            synthesis = {"enqueued": False, "would_enqueue": existing is None and
                         eligibility(context, settings) == "no_directional_current_impact"}
            if existing and existing["status"] in {"completed", "skipped"}:
                from backend.analysis.synthesis import enqueue_event_synthesis

                synthesis = enqueue_event_synthesis(existing["id"], connection=conn, dry_run=True)
            return {"status": "dry_run", "enqueued": False,
                    "would_enqueue": reason is None and existing is None, "reason": reason,
                    "synthesis": synthesis}
        result = tasks.ensure_task(conn, context, settings, key, reason)
        if result["status"] in {"completed", "skipped"}:
            from backend.analysis.synthesis import enqueue_event_synthesis

            result["synthesis"] = enqueue_event_synthesis(result["id"], connection=conn)
        if connection is None:
            conn.commit()
    if connection is None and (result["enqueued"] or result.get("synthesis", {}).get("enqueued")):
        from backend.task_execution.dispatcher import wake_dispatcher

        wake_dispatcher()
    return result


def run_factor_analysis(handle, *, stage_callback=None, repository=None, tasks=None, llm_caller=None):
    """执行因子提取和独立复核，向队列报告阶段，核对输入后再发布研究结果。"""
    repo = repository or FactorPipelineRepository.from_environment()
    tasks = tasks or FactorAnalysisTaskRepository.from_environment()
    caller = llm_caller or llm_chat
    task = tasks.get_task(int(handle.domain_id))
    context = repo.load_event_context(task["news_id"], p2_run_id=task["p2_run_id"])
    if context is None:
        tasks.skip(handle, "P2 不再可用或新闻早于2026-11-22")
        return
    settings = execution_settings(task["requested_model"], task["reviewer_model"])
    if (settings.pipeline_version != task["pipeline_version"]
            or settings.prompt_sha256 != task["prompt_sha256"]
            or repo.marker(context, settings) != task["task_key"]):
        tasks.skip(handle, "P2、模型或提示词版本已更新，本轮输入过期")
        return
    reason = input_reason(context, settings)
    if reason:
        tasks.skip(handle, reason)
        return
    tasks.record_input(handle, context)
    if repo.cached(context, settings) is not None:
        result = repo.publish_event(context, Extraction(factors=[]), Review(reviews=[]),
                                    settings, handle, tasks)
        from backend.task_execution.dispatcher import wake_dispatcher

        wake_dispatcher()
        return result

    def call(stage, messages, model, provider, schema):
        if stage_callback:
            stage_callback(stage, "正在提取驱动因子" if stage == "factor_extract" else "正在独立审核应用")
        raw = caller(
            messages, model=model, provider_model=provider, call_source=stage,
            temperature=0.1, timeout=180, max_tokens=8000,
            response_format={"type": "json_object"}, extra_body={"enable_thinking": False},
        )
        tasks.record_stage(handle, stage, raw)
        return schema.model_validate_json(raw)

    def publishing():
        if stage_callback:
            stage_callback("factor_publish", "正在核对当前影响并发布因子关联")

    result = analyze_event_context(
        context, settings, call=call, before_publish=publishing,
        publish=lambda c, e, r: repo.publish_event(c, e, r, settings, handle, tasks),
    )
    from backend.task_execution.dispatcher import wake_dispatcher

    wake_dispatcher()
    return result
