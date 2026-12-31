"""核对模型请求标识和用量来源，区分已知用量与缺失信息。"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit


def _field(obj: Any, name: str):
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def _identifier(value):
    return value if isinstance(value, str) and 0 < len(value) <= 128 else None


def endpoint_fingerprint(endpoint: str | None) -> str | None:
    """对去掉凭据和查询参数的服务端点求摘要，区分请求来源且不暴露原地址。"""
    if not isinstance(endpoint, str) or not endpoint:
        return None
    parsed = urlsplit(endpoint)
    if not parsed.hostname:
        return None
    safe = f"{parsed.scheme}://{parsed.hostname}:{parsed.port or (443 if parsed.scheme == 'https' else 80)}{parsed.path.rstrip('/')}"
    return hashlib.sha256(safe.encode()).hexdigest()


def valid_token_count(value: Any) -> bool:
    """用量必须是非负整数，排除在 Python 中也属于整数的布尔值。"""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def observation(response=None, error=None) -> dict:
    """仅提取允许记录的数值用量和请求标识，避免保存请求与响应正文。"""
    transport = getattr(error, "response", None) if error else None
    headers = getattr(transport, "headers", {}) or {}
    request_id = _identifier(_field(response, "_request_id"))
    request_id = request_id or _identifier(headers.get("x-request-id"))
    usage = _field(response, "usage") if response is not None else None
    if usage is None and error is not None:
        body = getattr(error, "body", None)
        if isinstance(body, dict):
            usage = body.get("usage")
        if usage is None and transport is not None:
            try:
                body = transport.json()
                usage = body.get("usage") if isinstance(body, dict) else None
            except (ValueError, TypeError, RuntimeError):
                pass
    prompt = _field(usage, "prompt_tokens")
    completion = _field(usage, "completion_tokens")
    total = _field(usage, "total_tokens")
    known = valid_token_count(prompt) and valid_token_count(completion)
    if known and isinstance(total, int) and not isinstance(total, bool):
        known = total == prompt + completion
    status = getattr(transport, "status_code", None)
    return {
        "provider_request_id": request_id,
        "provider_response_id": _identifier(_field(response, "id")),
        "usage_known": known,
        "tokens": (prompt, completion, prompt + completion) if known else None,
        "provider_http_status": status if isinstance(status, int) else None,
    }


def build_audit(seen: dict, *, known: bool, endpoint: str | None = None) -> dict:
    """组合请求标识、端点摘要和用量可信状态，生成可随日志保存的审计信息。"""
    from backend.common.request_trace import request_context

    return {
        "version": "llm-usage-audit-v1",
        "local_call_id": str(uuid.uuid4()),
        "provider_request_id": seen["provider_request_id"],
        "provider_response_id": seen["provider_response_id"],
        "endpoint_fingerprint": endpoint_fingerprint(endpoint),
        "provider_http_status": seen["provider_http_status"],
        "operation_id": request_context.get(),
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "usage_status": "known" if known else "unknown",
        "estimate_status": "not_estimated" if known else "usage_unknown",
        "price_snapshot": None,
        "estimated_amount": None,
        "billed_amount": None,
        "reconciliation_status": "not_reconciled"
        if seen["provider_request_id"]
        else "missing_provider_request_id",
    }


def audit_column_available() -> bool:
    """检查当前数据库是否已有审计列，决定本次日志可写入的字段。"""
    from backend.common.database import execute_query

    return bool(
        execute_query(
            "SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() "
            "AND TABLE_NAME='llm_usage_log' AND COLUMN_NAME='audit_json'",
            one=True,
        )[0]
    )
