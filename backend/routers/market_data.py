"""提供行情数据约定、固定快照观测值和已生成的市场解读。"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from backend.common.api_response import ok
from backend.config.config import API_PREFIX
from backend.market_data.adapters import FixedSampleAdapter
from backend.market_data.contracts import CONTRACT_VERSION, MATRIX, DataReply, Observation
from backend.repositories.market_snapshot_repository import MarketSnapshotRepository

router = APIRouter(prefix=f"{API_PREFIX}/research/market-data", tags=["customer-market-data"])
VALIDATION_SNAPSHOT_KEY = "t05-four-assets-20261215"


@router.get("/contract")
def data_contract():
    return ok({"contract_version": CONTRACT_VERSION, "matrix": MATRIX,
               "observation_schema": Observation.model_json_schema(),
               "schedule_required": False, "default_method": "GET", "max_records": 200})


@router.get("/commentary")
def market_commentary():
    """读取与当前快照绑定的已有解读，查询时不触发模型调用。"""
    from backend.market_data.commentary import MarketCommentaryRepository, present

    snapshot = MarketSnapshotRepository().get(VALIDATION_SNAPSHOT_KEY)
    result = MarketCommentaryRepository().get(snapshot) if snapshot else None
    return ok({"state": "available" if result else "not_generated", "commentary": present(result) if result else None})


# 只读取固定验收快照，按资产筛选后再截取指定数量的观测。
@router.get("/observations", response_model=dict[str, DataReply])
def data_observations(
    mode: Literal["snapshot"] = "snapshot",
    asset_scope: str | None = None,
    limit: int = Query(64, ge=1, le=200),
):
    if asset_scope and asset_scope not in MATRIX:
        raise HTTPException(422, "未知资产范围")
    snapshot = MarketSnapshotRepository().get(VALIDATION_SNAPSHOT_KEY)
    if snapshot is None:
        return ok(DataReply(state="not_found", message="尚无固定验收快照"))
    result = FixedSampleAdapter(snapshot).read()
    result.records = [
        r for r in result.records if not asset_scope or r.asset_scope == asset_scope
    ][:limit]
    return ok(result)
