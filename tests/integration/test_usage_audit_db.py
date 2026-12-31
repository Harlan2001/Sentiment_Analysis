"""在隔离测试库中核对用量，不调用模型或回填历史数据。"""

import json
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from backend.common import llm_logger
from backend.common.usage_audit import endpoint_fingerprint
from backend.routers.dashboard import my_usage_overview, usage_audit

pytestmark = pytest.mark.integration


def test_usage_includes_failed_tokens_and_preserves_provider_trace_without_pricing(
    mysql_conn, test_db_name
):
    assert test_db_name.endswith("_test")
    with mysql_conn.cursor() as cursor:
        cursor.execute("SELECT DATABASE()")
        assert cursor.fetchone() == (test_db_name,)
        cursor.execute(
            "SELECT DATA_TYPE, IS_NULLABLE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='llm_usage_log' "
            "AND COLUMN_NAME='audit_json'"
        )
        assert cursor.fetchone() == ("json", "YES")
    owner = "development_test_usage_" + uuid4().hex[:12]
    endpoint = "https://unit.invalid/v1"
    response = SimpleNamespace(
        _request_id="development_test_provider_success",
        id="development_test_completion",
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20, total_tokens=120),
    )
    error = SimpleNamespace(
        response=httpx.Response(
            429,
            headers={"x-request-id": "development_test_provider_failure"},
            json={
                "usage": {"prompt_tokens": 25, "completion_tokens": 5, "total_tokens": 30},
                "prompt": "must-not-be-stored",
            },
        )
    )
    try:
        llm_logger.log_llm_usage(
            username=owner,
            call_source="development_test",
            model_name="test",
            provider_model="development_test_model",
            response=response,
            endpoint=endpoint,
        )
        llm_logger.log_llm_usage(
            username=owner,
            call_source="development_test",
            model_name="test",
            provider_model="development_test_model",
            error=error,
            success=False,
            endpoint=endpoint,
        )
        llm_logger.log_llm_usage(
            username=owner,
            call_source="development_test",
            model_name="test",
            provider_model="development_test_model",
            success=False,
            endpoint=endpoint,
        )
        overview = my_usage_overview(
            SimpleNamespace(state=SimpleNamespace(username=owner)), _a=True
        )
        assert overview["total_tokens"] == 150 and overview["total_calls"] == 3
        assert overview["successful_calls"] == 1 and overview["failed_calls"] == 2
        with mysql_conn.cursor() as c:
            c.execute(
                "SELECT request_id,total_tokens,audit_json FROM llm_usage_log WHERE username=%s ORDER BY id",
                (owner,),
            )
            rows = c.fetchall()
        assert [r[1] for r in rows] == [120, 30, 0]
        metadata = [json.loads(r[2]) for r in rows]
        assert all(m["estimated_amount"] is None for m in metadata)
        assert all(m["endpoint_fingerprint"] == endpoint_fingerprint(endpoint) for m in metadata)
        assert metadata[2]["estimated_amount"] is None and metadata[2]["usage_status"] == "unknown"
        assert rows[1][0] == "development_test_provider_failure"
        assert len({m["local_call_id"] for m in metadata}) == 3
        assert all(m["billed_amount"] is None for m in metadata)
        assert "must-not-be-stored" not in json.dumps(metadata)
        result = usage_audit(limit=200, offset=0, _a=True)["data"]
        selected = [
            r
            for r in result["items"]
            if r["recorded_request_id"] == "development_test_provider_success"
        ]
        assert selected[0]["audit"]["price_snapshot"] is None
    finally:
        with mysql_conn.cursor() as c:
            c.execute(
                "DELETE FROM llm_usage_log WHERE username=%s AND call_source=%s",
                (owner, "development_test"),
            )
        mysql_conn.commit()
