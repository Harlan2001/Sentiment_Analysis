"""过滤日志、任务记录和诊断信息中的凭据及指定业务字段。"""

from __future__ import annotations

import copy
import logging
import os
import re
from collections.abc import Mapping
from typing import Any

REDACTED = "[REDACTED]"
SENSITIVE_KEYS = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "secret",
        "api_key",
        "x_api_key",
        "apikey",
        "client_secret",
        "access_key",
        "access_token",
        "refresh_token",
        "token",
        "authorization",
        "proxy_authorization",
        "cookie",
        "set_cookie",
        "jwt_secret_key",
        "connection_string",
        "database_url",
        "prompt",
        "messages",
        "content",
        "body",
        "raw_response",
        "raw_result",
        "news_content",
        "positions",
        "holdings",
        "customer_positions",
        "client_positions",
        "account_number",
        "phone",
        "email",
    }
)
_KEYS = "|".join(key.replace("_", "[-_]") for key in sorted(SENSITIVE_KEYS, key=len, reverse=True))
_ASSIGNMENT = re.compile(
    rf"(?i)([\"']?(?:{_KEYS})[\"']?\s*[:=]\s*)"
    r"(\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|[^\s&,;}]+)"
)
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_BASIC = re.compile(r"(?i)\bBasic\s+[A-Za-z0-9+/=]+")
_HEADERS = re.compile(
    r"(?im)(\b(?:authorization|proxy[-_]authorization|cookie|set[-_]cookie)\s*[:=]\s*)[^\r\n]*"
)
_FREEFORM = re.compile(
    r"(?is)(\b(?:prompt|content|body|news[-_]content|raw[-_]response|raw[-_]result)\s*[:=]\s*)"
    r"(?![\s\[{'\"])(.+)"
)
_USERINFO = re.compile(r"(?i)([a-z][a-z0-9+.-]*://)[^\s/@:]+:[^\s/@]+@")
_STRUCTURED = re.compile(rf"(?i)([\"']?(?:{_KEYS})[\"']?\s*[:=]\s*)(?=[\[{{])")
_ENV_SECRET = re.compile(r"(?:PASSWORD|SECRET|SECRET_KEY|API_KEY|ACCESS_KEY|TOKEN)$", re.I)


def _redact_containers(value: str) -> str:
    """识别文本中需要隐藏的复合字段，避免只遮住嵌套对象的开头。"""
    offset = 0
    while match := _STRUCTURED.search(value, offset):
        start = match.end()
        stack, quote, escaped, end = [], None, False, len(value)
        for index in range(start, len(value)):
            char = value[index]
            if quote:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = None
            elif char in {"'", '"'}:
                quote = char
            elif char in "[{":
                stack.append(char)
            elif char in "]}":
                if stack:
                    stack.pop()
                if not stack:
                    end = index + 1
                    break
        value = value[:start] + REDACTED + value[end:]
        offset = start + len(REDACTED)
    return value


def redact_text(value: str) -> str:
    """遮蔽连接地址、认证头及业务文本中的敏感值，保留日志格式化占位符。"""
    value = _redact_containers(value)
    value = _USERINFO.sub(r"\1[REDACTED]@", value)
    value = _BEARER.sub("Bearer " + REDACTED, value)
    value = _BASIC.sub("Basic " + REDACTED, value)
    value = _HEADERS.sub(lambda match: match.group(1) + REDACTED, value)
    # 未加引号的多行业务文本没有可靠的结束标记，只保留结构化指标。
    value = _FREEFORM.sub(lambda match: match.group(1) + REDACTED, value)
    value = _ASSIGNMENT.sub(lambda match: match.group(1) + REDACTED, value)
    known = {v for k, v in os.environ.items() if _ENV_SECRET.search(k) and len(v) >= 4}
    for secret in sorted(known, key=len, reverse=True):
        value = value.replace(secret, REDACTED)
    return value


def redact_for_log(value: Any) -> Any:
    """递归处理日志参数中的字典与序列，保留非敏感数值供统计使用。"""
    if isinstance(value, Mapping):
        return {
            key: REDACTED
            if str(key).lower().replace("-", "_") in SENSITIVE_KEYS
            else redact_for_log(item)
            for key, item in value.items()
        }
    if isinstance(value, tuple):
        return tuple(redact_for_log(item) for item in value)
    if isinstance(value, list):
        return [redact_for_log(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        safe = copy.copy(record)
        # 日志组件尚未填入参数时，保留百分号格式的占位符。
        safe.msg = record.msg if isinstance(record.msg, str) else redact_for_log(record.msg)
        safe.args = redact_for_log(record.args)
        safe.exc_text = None
        return redact_text(super().format(safe))
