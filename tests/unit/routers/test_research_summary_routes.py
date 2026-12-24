from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from backend.config.config import API_PREFIX
from backend.research.history_reader import BoundedHistoryReader
from backend.research.platform_readiness import (
    feature_decision,
    operational_rejection,
    route_feature,
)
from backend.research.user_summary import UserSummaryService
from backend.routers import market_data, research_market, research_summary
from tests.unit.research.test_source_reader import observation, snapshot

BASE = f"{API_PREFIX}/research"
QUERY = {
    "source_mode": "snapshot",
    "snapshot_key": "b02-test",
    "start": "2026-01-01",
    "end": "2026-01-05",
    "as_of": "2026-01-10T00:00:00Z",
}
SECRET = "private-token-url-sql-path"


def install_runtime_middleware(app):
    # 使用应用实际中间件函数；不导入整套应用，避免可选ML模块及数据库启动钩子。
    path = Path(__file__).resolve().parents[3] / "backend" / "app.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    function = next(
        n
        for n in tree.body
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "p8_operational_kill_switches"
    )
    function.decorator_list = []
    module = ast.Module(body=[function], type_ignores=[])
    namespace = {
        "Request": object,
        "JSONResponse": JSONResponse,
        "route_feature": route_feature,
        "feature_decision": feature_decision,
        "operational_rejection": operational_rejection,
    }
    exec(compile(module, str(path), "exec"), namespace)
    app.middleware("http")(namespace[function.name])


@pytest.fixture
async def summary_client(monkeypatch):
    repo = Mock()
    repo.return_value.get.return_value = snapshot(
        [observation(source=SECRET, source_version=SECRET)]
    )
    service = UserSummaryService(BoundedHistoryReader(snapshot_factory=repo))
    monkeypatch.setattr(research_summary, "UserSummaryService", lambda: service)
    app = FastAPI()
    app.include_router(market_data.router)
    app.include_router(research_market.router)
    install_runtime_middleware(app)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://unit"
    ) as client:
        yield client, service, repo


async def test_public_http_success_and_schema(summary_client):
    client, _, _ = summary_client
    result = await client.get(f"{BASE}/cgb/panel-summary", params={**QUERY, "selector": "10Y"})
    assert result.status_code == 200
    data = result.json()["data"]
    assert data["market"]["status"] == "可查看"
    assert data["market"]["latest_value"] == 0
    assert SECRET not in result.text
    assert all(c["missing_conditions"] and c["next_steps"] for c in data["capabilities"])
    coverage = await client.get(f"{BASE}/market-data/coverage", params=QUERY)
    assert coverage.status_code == 200 and len(coverage.json()["data"]["items"]) == 16
    assert SECRET not in coverage.text
    schema = (await client.get("/openapi.json")).json()
    assert "PanelSummary" in schema["components"]["schemas"]
    assert "CoverageSummary" in schema["components"]["schemas"]
    assert schema["components"]["schemas"]["MarketSummary"]["additionalProperties"] is False


@pytest.mark.parametrize(
    "path,params,status",
    [
        ("cgb/panel-summary", {}, 422),
        ("cgb/panel-summary", {**QUERY, "selector": "10Y", "source_version": ""}, 422),
        ("cgb/panel-summary", {**QUERY, "selector": "10Y", "horizon": SECRET}, 422),
        ("cgb/panel-summary", {**QUERY, "selector": SECRET}, 404),
        ("unknown/panel-summary", {**QUERY, "selector": "10Y"}, 404),
        ("market-data/coverage", {**QUERY, "start": SECRET}, 422),
        ("market-data/coverage", {**QUERY, "source_mode": SECRET}, 422),
        ("market-data/coverage", {**QUERY, "as_of": "2026-01-10T00:00:00"}, 422),
        ("market-data/coverage", {**QUERY, "snapshot_key": "../" + SECRET}, 422),
        ("market-data/coverage", {**QUERY, "asset_scope": SECRET}, 404),
    ],
)
async def test_errors_are_fixed_chinese_whitelist_without_pydantic_diagnostics(
    summary_client, path, params, status
):
    client, _, repo = summary_client
    reply = await client.get(f"{BASE}/{path}", params=params)
    assert reply.status_code == status
    assert set(reply.json()) == {"detail"} and isinstance(reply.json()["detail"], str)
    assert SECRET not in reply.text and "input" not in reply.text and "loc" not in reply.text
    repo.assert_not_called()


async def test_unexpected_public_error_is_safe(summary_client):
    client, service, _ = summary_client
    service.panel = Mock(side_effect=RuntimeError(SECRET))
    reply = await client.get(f"{BASE}/cgb/panel-summary", params={**QUERY, "selector": "10Y"})
    assert reply.status_code == 503 and set(reply.json()) == {"detail"}
    assert SECRET not in reply.text


async def test_actual_runtime_middleware_only_redacts_new_public_endpoint(
    summary_client, monkeypatch
):
    client, _, repo = summary_client
    monkeypatch.setenv("P8_FEATURE_MARKET_DATA_ENABLED", "false")
    public = await client.get(f"{BASE}/market-data/coverage", params=QUERY)
    assert public.status_code == 503
    assert public.json() == {"detail": "行情功能暂不可用，请联系管理员确认开放安排"}
    legacy = await client.get(f"{BASE}/market-data/status")
    assert legacy.status_code == 503
    assert legacy.json()["business_status"] == "operationally_disabled"
    assert "market_data" in legacy.json()["detail"]
    panel = await client.get(f"{BASE}/cgb/panel-summary", params={**QUERY, "selector": "10Y"})
    assert panel.status_code == 200 and panel.json()["data"]["market"]["status"] == "功能暂不可用"
    repo.assert_not_called()


async def test_old_routes_keep_their_existing_response_shapes(summary_client, monkeypatch):
    client, _, _ = summary_client
    monkeypatch.delenv("CUSTOMER_MARKET_CONFIG_FILE", raising=False)
    old = await client.get(f"{BASE}/market-data/status")
    assert old.status_code == 200
    assert old.json()["data"]["connection_tested"] is False
    assert (await client.get(f"{BASE}/market-data/contract")).json()["data"]["max_records"] == 200
    old_invalid = await client.get(f"{BASE}/cgb/chart", params={"start": SECRET})
    assert old_invalid.status_code == 422 and isinstance(old_invalid.json()["detail"], list)
