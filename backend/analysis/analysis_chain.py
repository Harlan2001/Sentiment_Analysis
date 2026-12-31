"""按固定依赖顺序执行的三阶段新闻分析链。"""

from __future__ import annotations

import hashlib
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, AsyncIterator

from pydantic import ValidationError

from backend.analysis.analysis_prompts import (
    ANALYSIS_PROCESS_VERSION,
    CHAIN_PROMPT_VERSION,
    DECISION_STAGE,
    EVENT_STAGE,
    FACTOR_STAGE,
    STAGE_TITLES,
    build_decision_prompt,
    build_event_extraction_prompt,
    build_factor_linking_prompt,
    build_repair_prompt,
)
from backend.analysis.analysis_schemas import STAGE_SCHEMAS
from backend.common.database import get_db_connection
from backend.common.llm_call import llm_completion_with_retry
from backend.common.llm_json import extract_json_string
from backend.factor.factor_management import get_factor_prompt_text

logger = logging.getLogger(__name__)

_STAGE_TEMPERATURES = {
    EVENT_STAGE: 0.2,
    FACTOR_STAGE: 0.2,
    DECISION_STAGE: 0.3,
}


class AnalysisError(RuntimeError):
    """模型调用或结构校验失败。新闻信息不足时仍可正常返回中性结果。"""


def _get_attr(obj: Any, key: str, default: Any = 0) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _usage_values(response: Any) -> tuple[int, int, int]:
    """兼容字典和客户端对象，在接口缺少总量时累加输入和输出用量。"""
    usage = getattr(response, "usage", None)
    prompt = int(_get_attr(usage, "prompt_tokens", 0) or 0)
    completion = int(_get_attr(usage, "completion_tokens", 0) or 0)
    total = int(_get_attr(usage, "total_tokens", 0) or 0)
    return prompt, completion, total or prompt + completion


def _format_validation_error(exc: ValidationError) -> str:
    """只取前十个错误的位置和原因，限制修复提示词的长度。"""
    details = []
    for error in exc.errors(include_url=False)[:10]:
        location = ".".join(str(part) for part in error.get("loc", ())) or "<root>"
        details.append(f"{location}: {error.get('msg', 'invalid value')}")
    return "\n".join(details)[:3000]


async def _run_structured_stage(
    *,
    stage: str,
    prompt: str,
    model_name: str,
    provider_model: str,
    run_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """执行单个阶段。结构不合法时附上具体错误再请求一次，合计两次用量。"""
    schema = STAGE_SCHEMAS[stage]
    messages: list[dict[str, str]] = [{"role": "user", "content": prompt}]
    temperature = _STAGE_TEMPERATURES[stage]

    total_latency_ms = 0
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_tokens = 0

    for attempts in (1, 2):
        started = datetime.now()
        try:
            response = await llm_completion_with_retry(
                call_source="analysis",
                model_name=model_name,
                model=provider_model,
                messages=messages,
                temperature=temperature,
                timeout=600,
                max_tokens=2000,
                response_format={"type": "json_object"},
                extra_body={"enable_thinking": False},
            )
        except Exception as exc:
            logger.error(
                "分析阶段 %s API 调用失败, news thread=%s: %s",
                stage,
                run_id,
                exc,
                exc_info=True,
            )
            raise AnalysisError(f"{stage} LLM API调用失败") from exc

        elapsed_ms = int((datetime.now() - started).total_seconds() * 1000)
        total_latency_ms += elapsed_ms
        prompt_tokens, completion_tokens, call_total = _usage_values(response)
        total_prompt_tokens += prompt_tokens
        total_completion_tokens += completion_tokens
        total_tokens += call_total

        try:
            content = response.choices[0].message.content
        except (AttributeError, IndexError, TypeError):
            content = None
        if not content:
            failure_kind = "empty"
            violations = "模型返回为空，请仅输出完整 JSON。"
        else:
            json_str = extract_json_string(content)
            if not json_str:
                failure_kind = "empty"
                violations = "响应中未找到 JSON 对象，请仅输出完整 JSON。"
            else:
                try:
                    parsed = schema.model_validate(json.loads(json_str))
                    result = parsed.model_dump(mode="json")
                    meta = {
                        "model": model_name,
                        "attempts": attempts,
                        "latency_ms": total_latency_ms,
                        "prompt_tokens": total_prompt_tokens,
                        "completion_tokens": total_completion_tokens,
                        "total_tokens": total_tokens,
                    }
                    return result, meta
                except json.JSONDecodeError as exc:
                    failure_kind = "json"
                    violations = f"JSON 解析失败：{exc.msg} at position {exc.pos}"
                except ValidationError as exc:
                    failure_kind = "validation"
                    violations = _format_validation_error(exc)
                except ValueError as exc:
                    failure_kind = "validation"
                    violations = str(exc)[:3000]

        logger.warning(
            "分析阶段 %s 第 %d 次输出无效: %s",
            stage,
            attempts,
            violations[:500],
        )
        if attempts == 1:
            messages.append({"role": "assistant", "content": content or "(空响应)"})
            messages.append({"role": "user", "content": build_repair_prompt(stage, violations)})
            continue

        if failure_kind == "json":
            raise AnalysisError(f"{stage} LLM JSON解析错误: {violations[:300]}")
        if failure_kind == "empty":
            raise AnalysisError(f"{stage} LLM API调用失败: {violations[:300]}")
        raise AnalysisError(f"{stage} 结果校验失败: {violations[:500]}")


def _lock_name(news_id: int, model_name: str) -> str:
    raw = f"news_analysis:{news_id}:{model_name}"
    if len(raw) <= 64:
        return raw
    # 命名锁最多允许 64 个字符，长模型名直接使用完整摘要。
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@asynccontextmanager
async def news_analysis_lock(news_id: int, model_name: str) -> AsyncIterator[None]:
    """在同一数据库会话申请和释放命名锁，串行处理同一条新闻的同一模型。"""
    name = _lock_name(news_id, model_name)
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT GET_LOCK(%s, 5)", (name,))
            row = cur.fetchone()
        if not row or row[0] != 1:
            raise AnalysisError("另一个新闻分析任务正在进行，请稍后重试")
        try:
            yield
        finally:
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT RELEASE_LOCK(%s)", (name,))
            except Exception:
                logger.warning("释放新闻分析锁失败", exc_info=True)


async def _execute_chain(
    *,
    news_info: dict[str, Any],
    model_name: str,
    provider_model: str,
) -> dict[str, Any]:
    """依次抽取事件、匹配因子、生成结论。每个阶段只接收前面已校验的结果。"""
    title = str(news_info.get("title") or "")
    content = str(news_info.get("content") or "")
    publish_date = str(news_info.get("publish_date") or "")
    news_id = int(news_info["news_id"])
    content_hash = hashlib.sha256(f"{title}\n{content}".encode("utf-8")).hexdigest()[:16]
    run_id = f"bond-news:{news_id}:{model_name}:{CHAIN_PROMPT_VERSION}:{content_hash}"

    stages = []

    async def run(stage: str, prompt: str) -> dict[str, Any]:
        """执行当前阶段并保留原始输出与用量，后续阶段只接收已校验的业务结果。"""
        output, meta = await _run_structured_stage(
            stage=stage,
            prompt=prompt,
            model_name=model_name,
            provider_model=provider_model,
            run_id=run_id,
        )
        stages.append(
            {
                "key": stage,
                "title": STAGE_TITLES[stage],
                "status": "completed",
                **meta,
                "output": output,
            }
        )
        return output

    events = await run(EVENT_STAGE, build_event_extraction_prompt(title, content, publish_date))
    linked = await run(
        FACTOR_STAGE,
        build_factor_linking_prompt(title, content, publish_date, events, get_factor_prompt_text()),
    )
    decision = await run(DECISION_STAGE, build_decision_prompt(title, publish_date, events, linked))

    # 展示和落库按代码保留首次匹配，阶段记录仍保存模型返回的完整因子列表。
    factors = {}
    for factor in linked["factors"]:
        code = factor["code"].strip()
        if code and code not in factors:
            factors[code] = {**factor, "code": code}

    return {
        "direction": decision["direction"],
        "horizon": decision["horizon"],
        "reason": decision["reason"],
        "factors": list(factors.values()),
        "analysis_process": {
            "version": ANALYSIS_PROCESS_VERSION,
            "prompt_version": CHAIN_PROMPT_VERSION,
            "stages": stages,
        },
    }


async def run_analysis_chain(
    *,
    news_info: dict[str, Any],
    model_name: str,
    provider_model: str,
) -> dict[str, Any]:
    """按新闻和模型加锁，每次都从事件抽取开始执行。"""
    news_id = int(news_info["news_id"])
    async with news_analysis_lock(news_id, model_name):
        return await _execute_chain(
            news_info=news_info,
            model_name=model_name,
            provider_model=provider_model,
        )
