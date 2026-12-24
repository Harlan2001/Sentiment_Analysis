from __future__ import annotations

from unittest.mock import Mock

import httpx
import pytest
from fastapi import FastAPI

from backend.config.config import API_PREFIX
from backend.market_data.contracts import DataReply
from backend.research.platform_readiness import FeatureDisabledError
from backend.research.source_reader import UnifiedSourceReader
from backend.routers import market_data, research_market
from tests.unit.research.test_market_service import service

BASE = f"{API_PREFIX}/research"


@pytest.fixture
async def client(monkeypatch):
    customer = Mock()
    customer.return_value.read.return_value = DataReply(state="timeout", message="客户读取超时")
    repo = Mock()
    repo.return_value.get.return_value = None
    monkeypatch.setattr(
        research_market,
        "UnifiedSourceReader",
        lambda: UnifiedSourceReader(
            legacy_factory=service,
            config_loader=lambda: object(),
            customer_factory=customer,
            snapshot_factory=repo,
        ),
    )
    app = FastAPI()
    # 与应用注册顺序一致，验证既有market-data静态路由不遮挡新增入口。
    app.include_router(market_data.router)
    app.include_router(research_market.router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://unit",
    ) as http:
        yield http


async def test_source_http_returns_customer_failure_without_fallback(client):
    response = await client.get(
        f"{BASE}/market-data/read",
        params={
            "asset_scope": "cgb",
            "source_mode": "customer",
            "selector": "10Y",
        },
    )
    assert response.status_code == 200
    result = response.json()["data"]
    assert result["state"] == "timeout"
    assert result["source_mode"] == result["context"]["source_mode"] == "customer"
    assert result["points"] == []
    assert result["read_at"]


async def test_source_http_success_and_explicit_snapshot_not_found(client):
    response = await client.get(
        f"{BASE}/market-data/read",
        params={
            "asset_scope": "credit",
            "source_mode": "legacy",
            "selector": "10Y",
        },
    )
    assert response.status_code == 200
    result = response.json()["data"]
    assert result["context"]["instrument_id"] == "CREDIT_CURVE_ALL_10Y"
    assert result["points"][0]["unit"] == "bp"
    assert result["points"][0]["available_at"] is None
    missing = await client.get(
        f"{BASE}/market-data/read",
        params={
            "asset_scope": "cgb",
            "source_mode": "snapshot",
            "selector": "10Y",
            "snapshot_key": "no-such-snapshot",
        },
    )
    assert missing.status_code == 200 and missing.json()["data"]["state"] == "not_found"


@pytest.mark.parametrize(
    "params,status",
    [
        ({}, 422),
        ({"source_mode": "auto"}, 422),
        ({"limit": 1}, 422),
        ({"limit": 201}, 422),
        ({"source_mode": "snapshot"}, 422),
        ({"snapshot_key": "not-legacy"}, 422),
        ({"asset_scope": "unknown"}, 404),
        ({"selector": "4Y"}, 404),
        ({"metric": "close"}, 422),
    ],
)
async def test_source_http_request_errors(client, params, status):
    query = {"asset_scope": "cgb", "source_mode": "legacy", "selector": "10Y", **params}
    if not params:
        query = {}
    assert (await client.get(f"{BASE}/market-data/read", params=query)).status_code == status


async def test_source_disabled_keeps_503(client, monkeypatch):
    def disabled(*args):
        raise FeatureDisabledError("market disabled")

    monkeypatch.setattr("backend.research.source_reader.require_feature", disabled)
    reply = await client.get(
        f"{BASE}/market-data/read",
        params={
            "asset_scope": "cgb",
            "source_mode": "customer",
            "selector": "10Y",
        },
    )
    assert reply.status_code == 503


async def test_source_openapi_and_existing_contract(client):
    schema = (await client.get("/openapi.json")).json()
    assert "SourceReadReply" in schema["components"]["schemas"]
    assert "SourcePoint" in schema["components"]["schemas"]
    assert f"{BASE}/market-data/read" in schema["paths"]
    assert (await client.get(f"{BASE}/market-data/contract")).json()["data"]["max_records"] == 200
