"""Request provenance and versioned estimates; never fabricate provider billing evidence."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit


def _field(obj: Any, name: str):
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def _identifier(value):
    return value if isinstance(value, str) and 0 < len(value) <= 128 else None


def endpoint_fingerprint(endpoint: str | None) -> str | None:
    if not isinstance(endpoint, str) or not endpoint:
        return None
    parsed = urlsplit(endpoint)
    if not parsed.hostname:
        return None
    safe = f"{parsed.scheme}://{parsed.hostname}:{parsed.port or (443 if parsed.scheme == 'https' else 80)}{parsed.path.rstrip('/')}"
    return hashlib.sha256(safe.encode()).hexdigest()


def observation(response=None, error=None) -> dict:
    """Only extract whitelisted numeric usage and IDs, never request or response text."""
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
    values = [_field(usage, key) for key in ("prompt_tokens", "completion_tokens", "total_tokens")]
    known = all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in values[:2])
    if known:
        total = (
            values[2]
            if isinstance(values[2], int) and not isinstance(values[2], bool)
            else sum(values[:2])
        )
        known = total == sum(values[:2])
    return {
        "provider_request_id": request_id,
        "provider_response_id": _identifier(_field(response, "id")),
        "usage_known": known,
        "tokens": (values[0], values[1], sum(values[:2])) if known else None,
    }


def build_audit(*, provider_model, tokens, known, endpoint=None, response=None, error=None):
    seen = observation(response, error)
    fingerprint = endpoint_fingerprint(endpoint)
    result = {
        "version": "llm-usage-audit-v1",
        "local_call_id": str(uuid.uuid4()),
        "provider_request_id": seen["provider_request_id"],
        "provider_response_id": seen["provider_response_id"],
        "endpoint_fingerprint": fingerprint,
        "usage_status": "known" if known else "unknown",
        "estimate_status": "price_not_configured" if known else "usage_unknown",
        "price_snapshot": None,
        "estimated_amount": None,
        "billed_amount": None,
        "reconciliation_status": "not_reconciled"
        if seen["provider_request_id"]
        else "missing_provider_request_id",
    }
    from backend.common.request_trace import request_context

    result["operation_id"] = request_context.get()
    result["recorded_at_utc"] = datetime.now(timezone.utc).isoformat()
    status = getattr(getattr(error, "response", None), "status_code", None)
    result["provider_http_status"] = status if isinstance(status, int) else None
    if known and not fingerprint:
        result["estimate_status"] = "endpoint_unknown"
    if not known or not fingerprint:
        return result
    try:
        catalog = json.loads(os.getenv("LLM_USAGE_PRICES_JSON", "[]"))
        prices = [
            p
            for p in catalog
            if p["provider_model"] == provider_model and p["endpoint_fingerprint"] == fingerprint
        ]
        if len(prices) != 1:
            return result
        price = prices[0]
        if not all(
            isinstance(price.get(k), str) and price[k].strip()
            for k in ("version", "currency", "source")
        ):
            raise ValueError("missing price provenance")
        rates = [Decimal(str(price[k])) for k in ("input_per_million", "output_per_million")]
        if not all(r.is_finite() and r >= 0 for r in rates):
            raise ValueError("invalid price")
        amount = (tokens[0] * rates[0] + tokens[1] * rates[1]) / Decimal(1000000)
        snapshot = {
            k: price[k]
            for k in ("version", "currency", "source", "provider_model", "endpoint_fingerprint")
        }
        snapshot.update(
            dict(zip(("input_per_million", "output_per_million"), map(str, rates), strict=True))
        )
        result.update(
            estimate_status="estimated_not_billed",
            price_snapshot=snapshot,
            estimated_amount=str(amount),
        )
    except (ValueError, KeyError, TypeError, InvalidOperation):
        result["estimate_status"] = "invalid_price_configuration"
    return result


def audit_column_available() -> bool:
    from backend.common.database import execute_query

    return bool(
        execute_query(
            "SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() "
            "AND TABLE_NAME='llm_usage_log' AND COLUMN_NAME='audit_json'",
            one=True,
        )[0]
    )
