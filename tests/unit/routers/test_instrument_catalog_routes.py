from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder

from backend.config.config import API_PREFIX
from backend.research.profiles import ASSET_PROFILES
from backend.routers import research_market
from tests.unit.research.test_market_service import service


@pytest.fixture
async def client(monkeypatch):
    def no_service():
        pytest.fail("目录接口不得初始化行情仓储或访问外部服务")

    monkeypatch.setattr(research_market, "_service", no_service)
    app = FastAPI()
    app.include_router(research_market.router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://unit",
    ) as test_client:
        yield test_client


BASE = f"{API_PREFIX}/research"


async def test_catalog_http_and_openapi(client):
    reply = await client.get(f"{BASE}/instruments")
    assert reply.status_code == 200
    data = reply.json()["data"]
    assert data["catalog_version"] == "research-instruments-v1"
    assert len(data["items"]) == 27
    assert (await client.get(f"{BASE}/instruments", params={"asset_scope": "credit"})).json()[
        "data"
    ]["items"][0]["asset_scope"] == "credit_bond"
    schema = (await client.get("/openapi.json")).json()
    assert f"{BASE}/instruments/resolve" in schema["paths"]
    assert "InstrumentCatalog" in schema["components"]["schemas"]
    assert "ResolvedInstrument" in schema["components"]["schemas"]


async def test_resolve_http_preserves_contract_and_canonical_scope(client):
    response = await client.get(
        f"{BASE}/instruments/resolve",
        params={
            "asset_scope": "futures",
            "source_mode": "customer",
            "selector": "T",
            "metric": "ohlc",
            "contract": "T2703",
        },
    )
    assert response.status_code == 200
    result = response.json()["data"]
    assert result["asset_scope"] == "cn_treasury_futures"
    assert result["contract"] == "T2703"
    assert result["instrument_id"] == "FUT_T"
    assert result["availability"] == "not_checked"


@pytest.mark.parametrize(
    "params,status",
    [
        ({}, 422),
        ({"asset_scope": "cgb"}, 422),
        ({"asset_scope": "cgb", "source_mode": "bogus", "selector": "10Y"}, 422),
        ({"asset_scope": "cgb", "source_mode": "legacy"}, 422),
        ({"asset_scope": "cgb", "source_mode": "legacy", "selector": "4Y"}, 404),
        ({"asset_scope": "unknown", "source_mode": "legacy", "selector": "10Y"}, 404),
        (
            {
                "asset_scope": "credit",
                "source_mode": "customer",
                "instrument_id": "CREDIT_CURVE_ALL_10Y",
            },
            422,
        ),
        (
            {"asset_scope": "ust", "source_mode": "customer", "selector": "10Y", "metric": "ohlc"},
            422,
        ),
    ],
)
async def test_resolve_http_errors(client, params, status):
    assert (await client.get(f"{BASE}/instruments/resolve", params=params)).status_code == status


async def test_catalog_unknown_asset(client):
    assert (
        await client.get(f"{BASE}/instruments", params={"asset_scope": "unknown"})
    ).status_code == 404


async def test_existing_routes_remain_compatible(client, monkeypatch):
    monkeypatch.setattr(research_market, "_service", service)
    assert (await client.get(f"{BASE}/assets")).json() == {
        "data": {"assets": jsonable_encoder([p.to_dict() for p in ASSET_PROFILES.values()])},
    }
    market = await client.get(f"{BASE}/cgb/market", params={"selector": "10Y", "limit": 2})
    assert market.status_code == 200
    assert market.json()["data"]["instruments"][0]["instrument_id"] == "CN_GB_10Y"
    assert (await client.get(f"{BASE}/ust/market", params={"selector": "4Y"})).status_code == 404
