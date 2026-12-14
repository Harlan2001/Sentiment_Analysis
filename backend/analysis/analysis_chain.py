"""LangGraph 三阶段新闻分析链。"""

from __future__ import annotations

import hashlib
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, AsyncIterator, Optional, TypedDict

import aiomysql
from langgraph.checkpoint.mysql.aio import AIOMySQLSaver
from langgraph.graph import END, START, StateGraph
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
from backend.analysis.errors import AnalysisError
from backend.common.database import get_active_database_config, get_connection
from backend.common.llm_call import async_chat_completion
from backend.common.llm_json import extract_json_string
from backend.common.llm_logger import log_llm_usage
from backend.factor.factor_management import get_factor_prompt_text

logger = logging.getLogger(__name__)

_STAGE_TEMPERATURES = {
    EVENT_STAGE: 0.2,
    FACTOR_STAGE: 0.2,
    DECISION_STAGE: 0.3,
}

_REQUIRED_PRIOR_OUTPUT = {
    FACTOR_STAGE: EVENT_STAGE,
    DECISION_STAGE: FACTOR_STAGE,
    "assemble_result": DECISION_STAGE,
}


class AnalysisState(TypedDict, total=False):
    news_id: int
    title: str
    content: str
    publish_date: str
    model_name: str
    provider_model: str
    thread_id: str
    event_extraction: dict[str, Any]
    factor_linking: dict[str, Any]
    decision: dict[str, Any]
    stage_meta: dict[str, Any]
    final_result: dict[str, Any]
    analysis_process: dict[str, Any]


def _get_attr(obj: Any, key: str, default: Any = 0) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _usage_values(response: Any) -> tuple[int, int, int]:
    usage = getattr(response, "usage", None)
    prompt = int(_get_attr(usage, "prompt_tokens", 0) or 0)
    completion = int(_get_attr(usage, "completion_tokens", 0) or 0)
    total = int(_get_attr(usage, "total_tokens", 0) or 0)
    return prompt, completion, total or prompt + completion


def _format_validation_error(exc: ValidationError) -> str:
    details = []
    for error in exc.errors(include_url=False):
        location = ".".join(str(part) for part in error.get("loc", ())) or "<root>"
        details.append(f"{location}: {error.get('msg', 'invalid value')}")
    return "\n".join(details[:10])[:3000]


async def _run_structured_stage(
    *,
    stage: str,
    prompt: str,
    model_name: str,
    provider_model: str,
    thread_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """调用一个阶段；结构校验失败时把 violations 回灌并最多重出一次。"""
    schema = STAGE_SCHEMAS[stage]
    messages: list[dict[str, str]] = [{"role": "user", "content": prompt}]
    temperature = _STAGE_TEMPERATURES[stage]

    total_latency_ms = 0
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_tokens = 0
    attempts = 0

    for attempt in range(2):
        attempts = attempt + 1
        started = datetime.now()
        try:
            response = await async_chat_completion(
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
                thread_id,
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
            log_llm_usage(
                call_source="analysis",
                model_name=model_name,
                provider_model=provider_model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=call_total,
                request_id=thread_id,
                success=True,
                latency_ms=elapsed_ms,
            )
        except Exception:
            logger.exception("Token 日志记录失败（不影响分析）")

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
        if attempt == 0:
            messages.append({"role": "assistant", "content": content or "(空响应)"})
            messages.append(
                {"role": "user", "content": build_repair_prompt(stage, violations)}
            )
            continue

        if failure_kind == "json":
            raise AnalysisError(f"{stage} LLM JSON解析错误: {violations[:300]}")
        if failure_kind == "empty":
            raise AnalysisError(f"{stage} LLM API调用失败: {violations[:300]}")
        raise AnalysisError(f"{stage} 结果校验失败: {violations[:500]}")

    raise AnalysisError(f"{stage} 结果校验失败")


def _build_graph(checkpointer: Any):
    async def extract_events(state: AnalysisState) -> dict[str, Any]:
        result, meta = await _run_structured_stage(
            stage=EVENT_STAGE,
            prompt=build_event_extraction_prompt(
                state["title"], state["content"], state["publish_date"]
            ),
            model_name=state["model_name"],
            provider_model=state["provider_model"],
            thread_id=state["thread_id"],
        )
        return {
            EVENT_STAGE: result,
            "stage_meta": {**state.get("stage_meta", {}), EVENT_STAGE: meta},
        }

    async def link_factors(state: AnalysisState) -> dict[str, Any]:
        result, meta = await _run_structured_stage(
            stage=FACTOR_STAGE,
            prompt=build_factor_linking_prompt(
                state["title"],
                state["content"],
                state["publish_date"],
                state[EVENT_STAGE],
                get_factor_prompt_text(),
            ),
            model_name=state["model_name"],
            provider_model=state["provider_model"],
            thread_id=state["thread_id"],
        )
        return {
            FACTOR_STAGE: result,
            "stage_meta": {**state.get("stage_meta", {}), FACTOR_STAGE: meta},
        }

    async def make_decision(state: AnalysisState) -> dict[str, Any]:
        result, meta = await _run_structured_stage(
            stage=DECISION_STAGE,
            prompt=build_decision_prompt(
                state["title"],
                state["publish_date"],
                state[EVENT_STAGE],
                state[FACTOR_STAGE],
            ),
            model_name=state["model_name"],
            provider_model=state["provider_model"],
            thread_id=state["thread_id"],
        )
        return {
            DECISION_STAGE: result,
            "stage_meta": {**state.get("stage_meta", {}), DECISION_STAGE: meta},
        }

    def assemble_result(state: AnalysisState) -> dict[str, Any]:
        decision = state[DECISION_STAGE]
        seen_codes: set[str] = set()
        factors: list[dict[str, Any]] = []
        for factor in state[FACTOR_STAGE].get("factors", []):
            code = str(factor.get("code", "")).strip()
            if not code or code in seen_codes:
                continue
            seen_codes.add(code)
            normalized = dict(factor)
            normalized["code"] = code
            factors.append(normalized)

        final_result = {
            "direction": decision["direction"],
            "horizon": decision["horizon"],
            "reason": decision["reason"],
            "factors": factors,
        }
        stages = []
        for stage in (EVENT_STAGE, FACTOR_STAGE, DECISION_STAGE):
            stages.append(
                {
                    "key": stage,
                    "title": STAGE_TITLES[stage],
                    "status": "completed",
                    **state.get("stage_meta", {}).get(stage, {}),
                    "output": state[stage],
                }
            )
        analysis_process = {
            "version": ANALYSIS_PROCESS_VERSION,
            "prompt_version": CHAIN_PROMPT_VERSION,
            "stages": stages,
        }
        return {"final_result": final_result, "analysis_process": analysis_process}

    graph = StateGraph(AnalysisState)
    graph.add_node(EVENT_STAGE, extract_events)
    graph.add_node(FACTOR_STAGE, link_factors)
    graph.add_node(DECISION_STAGE, make_decision)
    graph.add_node("assemble_result", assemble_result)
    graph.add_edge(START, EVENT_STAGE)
    graph.add_edge(EVENT_STAGE, FACTOR_STAGE)
    graph.add_edge(FACTOR_STAGE, DECISION_STAGE)
    graph.add_edge(DECISION_STAGE, "assemble_result")
    graph.add_edge("assemble_result", END)
    return graph.compile(checkpointer=checkpointer)


def _lock_name(news_id: int, model_name: str) -> str:
    raw = f"news_analysis:{news_id}:{model_name}"
    if len(raw) <= 64:
        return raw
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"news_analysis:{news_id}:{digest}"


@asynccontextmanager
async def news_analysis_lock(news_id: int, model_name: str) -> AsyncIterator[None]:
    """保护同一新闻/模型的 LangGraph 线程；连接关闭时 MySQL 也会释放锁。"""
    conn = get_connection()
    acquired = False
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT GET_LOCK(%s, 5)", (_lock_name(news_id, model_name),))
            row = cur.fetchone()
            acquired = bool(row and row[0] == 1)
        if not acquired:
            raise AnalysisError("另一个新闻分析任务正在进行，请稍后重试")
        yield
    finally:
        if acquired:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT RELEASE_LOCK(%s)",
                        (_lock_name(news_id, model_name),),
                    )
            except Exception:
                logger.warning("释放新闻分析 MySQL lock 失败，连接关闭后会自动释放", exc_info=True)
        conn.close()


@asynccontextmanager
async def open_mysql_checkpointer() -> AsyncIterator[AIOMySQLSaver]:
    """创建与业务库一致排序规则的异步检查点连接。

    ``AIOMySQLSaver.from_conn_string`` 会忽略 URL 中的 charset 参数，导致 MySQL 8
    默认 ``utf8mb4_0900_ai_ci`` 与既有检查点表的 ``utf8mb4_unicode_ci`` 在 JOIN
    时触发 1267。这里显式设置字符集和连接排序规则，不修改表结构。
    """
    params = get_active_database_config().get_connection_params()
    connection = await aiomysql.connect(
        host=str(params.get("host", "127.0.0.1")),
        port=int(params.get("port", 3306)),
        user=str(params.get("user", "")),
        password=str(params.get("password", "")),
        db=str(params.get("database", "")),
        charset="utf8mb4",
        init_command="SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci",
        autocommit=True,
    )
    class UnicodeCollationSaver(AIOMySQLSaver):
        UPSERT_CHECKPOINTS_SQL = """
            INSERT INTO checkpoints
                (thread_id, checkpoint_ns, checkpoint_ns_hash, checkpoint_id,
                 parent_checkpoint_id, checkpoint, metadata)
            VALUES (%s, %s, UNHEX(MD5(%s)), %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                checkpoint = VALUES(checkpoint), metadata = VALUES(metadata)
        """
        UPSERT_CHECKPOINT_WRITES_SQL = """
            INSERT INTO checkpoint_writes
                (thread_id, checkpoint_ns, checkpoint_ns_hash, checkpoint_id,
                 task_id, task_path, idx, channel, type, `blob`)
            VALUES (%s, %s, UNHEX(MD5(%s)), %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                channel = VALUES(channel), type = VALUES(type), `blob` = VALUES(`blob`)
        """

        @staticmethod
        def _select_sql(where: str) -> str:
            sql = AIOMySQLSaver._select_sql(where)
            return sql.replace(
                "bl.channel = channel_versions.channel",
                "bl.channel COLLATE utf8mb4_unicode_ci = "
                "channel_versions.channel COLLATE utf8mb4_unicode_ci",
            ).replace(
                "bl.version = channel_versions.version",
                "bl.version COLLATE utf8mb4_unicode_ci = "
                "channel_versions.version COLLATE utf8mb4_unicode_ci",
            )

    try:
        yield UnicodeCollationSaver(conn=connection)
    finally:
        connection.close()


def _can_resume(snapshot: Any) -> bool:
    if not snapshot.next:
        return False
    values = snapshot.values or {}
    for node in snapshot.next:
        prior = _REQUIRED_PRIOR_OUTPUT.get(node)
        if prior and not values.get(prior):
            return False
        if node not in _REQUIRED_PRIOR_OUTPUT and node != EVENT_STAGE:
            return False
    return True


async def _delete_thread(checkpointer: Any, thread_id: str) -> None:
    await checkpointer.adelete_thread(thread_id)


async def _execute_with_checkpointer(
    *,
    news_info: dict[str, Any],
    model_name: str,
    provider_model: str,
    force_restart: bool,
    checkpointer: Any,
) -> dict[str, Any]:
    title = str(news_info.get("title") or "")
    content = str(news_info.get("content") or "")
    publish_date = str(news_info.get("publish_date") or "")
    news_id = int(news_info["news_id"])
    content_hash = hashlib.sha256(f"{title}\n{content}".encode("utf-8")).hexdigest()[:16]
    thread_id = (
        f"bond-news:{news_id}:{model_name}:{CHAIN_PROMPT_VERSION}:{content_hash}"
    )

    graph = _build_graph(checkpointer)
    config = {"configurable": {"thread_id": thread_id}}
    snapshot = await graph.aget_state(config)
    has_state = bool(snapshot.values)
    can_resume = _can_resume(snapshot)

    if has_state and (force_restart or not can_resume or not snapshot.next):
        try:
            await _delete_thread(checkpointer, thread_id)
        except Exception as exc:
            raise AnalysisError(f"无法清理旧分析检查点: {thread_id}") from exc
        has_state = False
        can_resume = False

    initial_state: AnalysisState = {
        "news_id": news_id,
        "title": title,
        "content": content,
        "publish_date": publish_date,
        "model_name": model_name,
        "provider_model": provider_model,
        "thread_id": thread_id,
        "stage_meta": {},
    }

    if can_resume and not force_restart:
        logger.info("从检查点续跑新闻分析: news_id=%s, thread=%s", news_id, thread_id)
        graph_input: Any = None
    else:
        graph_input = initial_state

    result_state = await graph.ainvoke(graph_input, config)
    final_result = result_state.get("final_result")
    analysis_process = result_state.get("analysis_process")
    if not final_result or not analysis_process:
        raise AnalysisError("分析链完成但未生成最终结果")

    # 成功结果已复制到业务表的 process_json；无需长期保留正文检查点。
    try:
        await _delete_thread(checkpointer, thread_id)
    except Exception:
        logger.warning("清理已完成分析检查点失败: %s", thread_id, exc_info=True)

    return {**final_result, "analysis_process": analysis_process}


async def run_analysis_chain(
    *,
    news_info: dict[str, Any],
    model_name: str,
    provider_model: str,
    force_restart: bool = False,
    checkpointer: Optional[Any] = None,
) -> dict[str, Any]:
    """运行分析链。

    checkpointer 仅用于单元测试注入；注入时跳过 MySQL named lock。
    """
    if checkpointer is not None:
        return await _execute_with_checkpointer(
            news_info=news_info,
            model_name=model_name,
            provider_model=provider_model,
            force_restart=force_restart,
            checkpointer=checkpointer,
        )

    news_id = int(news_info["news_id"])
    async with news_analysis_lock(news_id, model_name):
        async with open_mysql_checkpointer() as mysql_checkpointer:
            return await _execute_with_checkpointer(
                news_info=news_info,
                model_name=model_name,
                provider_model=provider_model,
                force_restart=force_restart,
                checkpointer=mysql_checkpointer,
            )
