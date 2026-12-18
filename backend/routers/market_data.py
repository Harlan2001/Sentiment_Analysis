from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from backend.common.api_response import ok
from backend.config.config import API_PREFIX
from backend.market_data.adapters import (
    CustomerHTTPAdapter,
    FixedSampleAdapter,
    load_customer_config,
)
from backend.market_data.contracts import CONTRACT_VERSION, MATRIX, DataReply, Observation
from backend.repositories.market_snapshot_repository import MarketSnapshotRepository

router = APIRouter(prefix=f"{API_PREFIX}/research/market-data", tags=["customer-market-data"])


def _customer():
    try:
        config = load_customer_config()
        if config is None:
            return None, DataReply(state="not_configured", message="客户数据接口暂未配置，请由管理员设置端点、认证和字段映射")
        adapter = CustomerHTTPAdapter(config)
        adapter.credentials()
        return adapter, None
    except (ValueError, OSError):
        return None, DataReply(state="configuration_error", message="客户数据配置不完整，请核对配置文件及认证环境变量")


@router.get("/contract")
def data_contract():
    return ok({"contract_version": CONTRACT_VERSION, "matrix": MATRIX,
               "observation_schema": Observation.model_json_schema(),
               "schedule_required": False, "default_method": "GET", "max_records": 200})


@router.get("/status")
def data_status():
    adapter, error = _customer()
    return ok({"state": error.state if error else "available", "configured": adapter is not None,
               "message": error.message if error else "客户接口配置完整，尚未执行连接测试",
               "connection_tested": False, "schedule_required": False,
               "auth_mode": adapter.config.auth_mode if adapter else None,
               "snapshot_key": os.getenv("MARKET_VALIDATION_SNAPSHOT_KEY", "t05-four-assets-20261215")})


@router.get("/commentary")
def market_commentary():
    """Read a previously generated, source-bound interpretation; never call an LLM on GET."""
    from backend.market_data.commentary import MarketCommentaryRepository, present

    snapshot = MarketSnapshotRepository().get(
        os.getenv("MARKET_VALIDATION_SNAPSHOT_KEY", "t05-four-assets-20261215")
    )
    result = MarketCommentaryRepository().get(snapshot) if snapshot else None
    return ok({"state": "available" if result else "not_generated", "commentary": present(result) if result else None})


@router.get("/observations", response_model=dict[str, DataReply])
def data_observations(mode: Literal["customer", "snapshot"] = "customer",
                      asset_scope: str | None = None, limit: int = Query(64, ge=1, le=200)):
    if asset_scope and asset_scope not in MATRIX:
        raise HTTPException(422, "未知资产范围")
    if mode == "snapshot":
        snapshot = MarketSnapshotRepository().get(os.getenv("MARKET_VALIDATION_SNAPSHOT_KEY", "t05-four-assets-20261215"))
        if snapshot is None:
            return ok(DataReply(state="not_found", message="尚无固定验收快照；可配置客户数据接口"))
        result = FixedSampleAdapter(snapshot).read()
        result.records = [r for r in result.records if not asset_scope or r.asset_scope == asset_scope][:limit]
        return ok(result)
    adapter, error = _customer()
    return ok(error or adapter.read(cutoff=datetime.now(timezone.utc), asset_scope=asset_scope, limit=limit))


@router.post("/connection-test", response_model=dict[str, DataReply])
def data_connection_test(request: Request):
    if not getattr(request.state, "is_admin", False):
        raise HTTPException(403, "仅管理员可测试客户数据连接")
    adapter, error = _customer()
    return ok(error or adapter.read(cutoff=datetime.now(timezone.utc), limit=1))
