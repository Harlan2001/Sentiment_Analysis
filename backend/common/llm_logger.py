"""
LLM Token 使用日志 — 异步写入工具

在所有 LLM 调用点（chat / analysis / strategy / change）复用此模块，
将每次调用的 token 消耗、延迟、成功/失败信息写入 llm_usage_log 表。
"""

from __future__ import annotations

import json
import logging
import threading
from typing import Optional

from backend.common.database import execute_update
from backend.common.redaction import redact_text

logger = logging.getLogger("llm_logger")

# 系统级调用的默认用户标识
SYSTEM_USER_ID = 0
SYSTEM_USERNAME = "system"

_table_checked = False
_table_lock = threading.Lock()

_LLM_USAGE_LOG_DDL = """CREATE TABLE IF NOT EXISTS `llm_usage_log` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `user_id` int(11) NOT NULL DEFAULT 0 COMMENT '用户ID，系统调用为0',
  `username` varchar(100) NOT NULL DEFAULT 'system' COMMENT '用户名',
  `call_source` varchar(50) NOT NULL COMMENT '调用来源: chat/analysis/strategy/change',
  `model_name` varchar(128) NOT NULL COMMENT '模型名称',
  `provider_model` varchar(255) DEFAULT NULL COMMENT 'provider完整模型名',
  `prompt_tokens` int(11) NOT NULL DEFAULT 0,
  `completion_tokens` int(11) NOT NULL DEFAULT 0,
  `total_tokens` int(11) NOT NULL DEFAULT 0,
  `request_id` varchar(128) DEFAULT NULL,
  `success` tinyint(1) NOT NULL DEFAULT 1,
  `error_message` text COMMENT '失败原因',
  `latency_ms` int(10) unsigned DEFAULT NULL COMMENT '请求耗时(ms)',
  `audit_json` json DEFAULT NULL COMMENT '本地调用、供应商标识及版本化用量估算；非账单',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_user_date` (`user_id`, `created_at`),
  KEY `idx_call_source` (`call_source`),
  KEY `idx_created_at` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='LLM调用Token消耗日志'"""


def _ensure_table() -> None:
    """首次调用时自动创建 llm_usage_log 表（幂等）"""
    global _table_checked
    if _table_checked:
        return
    with _table_lock:
        if _table_checked:
            return
        try:
            execute_update(_LLM_USAGE_LOG_DDL)
            logger.info("llm_usage_log 表已就绪")
        except Exception:
            logger.exception("llm_usage_log 表创建失败，Token 记录将不可用")
        _table_checked = True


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
    """写入 LLM 调用日志（自动建表，失败不影响主流程）"""
    _ensure_table()
    try:
        from backend.common.usage_audit import audit_column_available, build_audit, observation

        seen = observation(response, error)
        if seen["tokens"] is not None:
            prompt_tokens, completion_tokens, total_tokens = seen["tokens"]
        known = (
            seen["usage_known"]
            if response is not None or error is not None
            else (
                isinstance(prompt_tokens, int)
                and isinstance(completion_tokens, int)
                and prompt_tokens >= 0
                and completion_tokens >= 0
            )
        )
        if usage_known is not None:
            known = known and usage_known

        def valid(value):
            return isinstance(value, int) and not isinstance(value, bool) and value >= 0

        if not valid(prompt_tokens) or not valid(completion_tokens):
            known = False
        prompt_tokens = prompt_tokens if valid(prompt_tokens) else 0
        completion_tokens = completion_tokens if valid(completion_tokens) else 0
        total_tokens = (
            total_tokens if total_tokens is not None else prompt_tokens + completion_tokens
        )
        if not valid(total_tokens) or total_tokens != prompt_tokens + completion_tokens:
            known = False
            total_tokens = prompt_tokens + completion_tokens
        request_id = seen["provider_request_id"] or request_id
        audit = build_audit(
            provider_model=provider_model,
            tokens=(prompt_tokens, completion_tokens),
            known=known,
            endpoint=endpoint,
            response=response,
            error=error,
        )
        # No implicit ALTER on deployed databases. Legacy schema remains writable, visibly untracked.
        extended = audit_column_available()
        columns = ", audit_json" if extended else ""
        placeholder = ",%s" if extended else ""
        values = (json.dumps(audit, ensure_ascii=False),) if extended else ()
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
