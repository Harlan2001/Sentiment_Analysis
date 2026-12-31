"""记录每次模型调用的用量、耗时、来源和结果，写日志失败时保留业务结果。"""

from __future__ import annotations

import json
import logging
from typing import Optional

from backend.common.database import execute_update
from backend.common.redaction import redact_text

logger = logging.getLogger("llm_logger")

# 系统级调用的默认用户标识
SYSTEM_USER_ID = 0
SYSTEM_USERNAME = "system"


def log_llm_usage(
    *,
    user_id: int = SYSTEM_USER_ID,
    username: str = SYSTEM_USERNAME,
    call_source: str,
    model_name: str,
    provider_model: Optional[str] = None,
    prompt_tokens: Optional[int] = None,
    completion_tokens: Optional[int] = None,
    total_tokens: Optional[int] = None,
    request_id: Optional[str] = None,
    success: bool = True,
    error_message: Optional[str] = None,
    latency_ms: Optional[int] = None,
    response=None,
    error=None,
    endpoint: str | None = None,
    usage_known: bool | None = None,
) -> None:
    """优先使用供应商返回的用量，写入失败时只记录告警，避免干扰模型请求。"""
    try:
        from backend.common.usage_audit import (
            audit_column_available,
            build_audit,
            observation,
            valid_token_count,
        )

        seen = observation(response, error)
        if seen["tokens"] is not None:
            prompt_tokens, completion_tokens, total_tokens = seen["tokens"]
            known = True
        else:
            # 手工传入的用量只在没有供应商响应时作为已知值。缺失值按零入库，审计仍标为未知。
            prompt_valid = valid_token_count(prompt_tokens)
            completion_valid = valid_token_count(completion_tokens)
            prompt_tokens = prompt_tokens if prompt_valid else 0
            completion_tokens = completion_tokens if completion_valid else 0
            computed = prompt_tokens + completion_tokens
            known = (
                response is None
                and error is None
                and prompt_valid
                and completion_valid
                and (
                    total_tokens is None
                    or valid_token_count(total_tokens)
                    and total_tokens == computed
                )
            )
            total_tokens = computed
        request_id = seen["provider_request_id"] or request_id
        # 旧库缺少审计列时沿用原字段写入，运行期间不自动修改表结构。
        extended = audit_column_available()
        columns = ", audit_json" if extended else ""
        placeholder = ",%s" if extended else ""
        values = ()
        if extended:
            audit = build_audit(seen, known=known and usage_known is not False, endpoint=endpoint)
            values = (json.dumps(audit, ensure_ascii=False),)
        execute_update(
            f"""INSERT INTO llm_usage_log
            (user_id, username, call_source, model_name, provider_model,
             prompt_tokens, completion_tokens, total_tokens, request_id,
             success, error_message, latency_ms{columns})
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s{placeholder})""",
            (
                user_id,
                username,
                call_source,
                model_name,
                provider_model,
                prompt_tokens,
                completion_tokens,
                total_tokens,
                request_id,
                1 if success else 0,
                redact_text(error_message)[:1000] if error_message else None,
                latency_ms,
            )
            + values,
        )
    except Exception as e:
        logger.warning("LLM usage log 写入失败: %s", str(e)[:200])
