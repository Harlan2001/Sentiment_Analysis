"""查询资产目录、研究标的和指定来源的只读市场数据。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.common.api_response import ok
from backend.config.config import API_PREFIX
from backend.research.daily_chart import DailyChartReply, DailyChartService
from backend.research.historical_research import (
    StudyObservation,
    calculate_event_study,
    calculate_historical_correlation,
)
from backend.research.instrument_catalog import (
    CatalogNotFound,
    InstrumentCatalog,
    ResolvedInstrument,
    SourceMode,
    instrument_catalog,
    resolve_instrument,
)
from backend.research.market_contracts import MarketOverview, MarketSnapshot
from backend.research.market_service import MarketDataService
from backend.research.platform_readiness import FeatureDisabledError
from backend.research.source_reader import SourceReadReply, UnifiedSourceReader
from backend.routers.research_summary import router as summary_router
from backend.routers.source_research import router as source_research_router

router = APIRouter(prefix=f"{API_PREFIX}/research", tags=["multi-asset-market"])
router.include_router(summary_router)
router.include_router(source_research_router)


def _service() -> MarketDataService:
    return MarketDataService()


class EventStudyRequest(BaseModel):
    observations: list[StudyObservation]
    minimum_samples: int = Field(gt=0)


class CorrelationPair(BaseModel):
    x: float
    y: float


class CorrelationRequest(BaseModel):
    pairs: list[CorrelationPair]
    minimum_samples: int = Field(gt=1)


@router.get("/instruments", response_model=dict[str, InstrumentCatalog])
def list_instruments(asset_scope: str | None = Query(None)):
    """只读静态目录：兼容旧标的，不探测行情或研究资格。"""
    try:
        return ok(instrument_catalog(asset_scope))
    except CatalogNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/instruments/resolve", response_model=dict[str, ResolvedInstrument])
def resolve_instrument_alias(
    asset_scope: str = Query(...),
    source_mode: SourceMode = Query(...),
    instrument_id: str | None = Query(None),
    selector: str | None = Query(None),
    dataset_kind: str | None = Query(None),
    metric: str | None = Query(None),
    contract: str | None = Query(None),
):
    """显式来源下解析旧期限/品种；不做跨口径回退。"""
    try:
        return ok(resolve_instrument(
            asset_scope, source_mode, instrument_id=instrument_id, selector=selector,
            dataset_kind=dataset_kind, metric=metric, contract=contract,
        ))
    except CatalogNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/market-data/read", response_model=dict[str, SourceReadReply])
def read_market_source(
    asset_scope: str = Query(...),
    source_mode: SourceMode = Query(...),
    instrument_id: str | None = Query(None),
    selector: str | None = Query(None),
    dataset_kind: str | None = Query(None),
    metric: str | None = Query(None),
    contract: str | None = Query(None),
    snapshot_key: str | None = Query(None),
    limit: int = Query(60, ge=2, le=200),
):
    """统一只读来源，不自动回退、不组装K线或推定研究资格。"""
    try:
        return ok(UnifiedSourceReader().read(
            asset_scope, source_mode, instrument_id=instrument_id, selector=selector,
            dataset_kind=dataset_kind, metric=metric, contract=contract,
            snapshot_key=snapshot_key, limit=limit,
        ))
    except CatalogNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FeatureDisabledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/assets")
def list_assets():
    return ok({"assets": _service().assets()})


@router.get("/market/overview", response_model=dict[str, MarketOverview])
def market_overview(limit: int = Query(60, ge=2, le=250)):
    return ok(_service().overview(limit=limit))


@router.post("/event-study/calculate")
def event_study(payload: EventStudyRequest):
    result = calculate_event_study(payload.observations, minimum_samples=payload.minimum_samples)
    result.eligibility_state = "unverified_input"
    result.limitations.append("手工输入仅用于算术预览；不能作为 P4 审核凭证或授予后续资格")
    return ok(result)


@router.post("/historical-correlation/calculate")
def historical_correlation(payload: CorrelationRequest):
    pairs = [(item.x, item.y) for item in payload.pairs]
    return ok(calculate_historical_correlation(pairs, minimum_samples=payload.minimum_samples))


@router.get("/{asset_scope}/market", response_model=dict[str, MarketSnapshot])
def asset_market(
    asset_scope: str,
    selector: str | None = Query(None, description="期限、期货品种或其他资产选择项"),
    limit: int = Query(60, ge=2, le=250),
):
    try:
        return ok(_service().snapshot(asset_scope, selector=selector, limit=limit))
    except FeatureDisabledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{asset_scope}/chart", response_model=dict[str, DailyChartReply])
def daily_chart(
    asset_scope: str,
    source_mode: SourceMode = Query(...),
    start: date = Query(...),
    end: date = Query(...),
    instrument_id: str | None = Query(None),
    selector: str | None = Query(None),
    dataset_kind: str | None = Query(None),
    metric: str | None = Query(None),
    contract: str | None = Query(None),
    snapshot_key: str | None = Query(None),
    source_version: str | None = Query(None, min_length=1, max_length=128),
    as_of: datetime | None = Query(None),
    interval: Literal["1D"] = Query("1D"),
    limit: int = Query(60, ge=1, le=200),
):
    """有界日频图表；只返回可验证图点，不补造缺失OHLC。"""
    try:
        return ok(DailyChartService().chart(
            asset_scope, source_mode, start=start, end=end, as_of=as_of, interval=interval,
            limit=limit, instrument_id=instrument_id, selector=selector,
            dataset_kind=dataset_kind, metric=metric, contract=contract,
            snapshot_key=snapshot_key, source_version=source_version,
        ))
    except CatalogNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FeatureDisabledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# 按资产支持的指标和研究窗口计算变化，保留不可用原因。
@router.get("/{asset_scope}/performance")
def asset_performance(
    asset_scope: str,
    selector: str | None = Query(None, description="期限或期货品种"),
    horizon: str = Query("1D", pattern="^(1D|5D|20D)$"),
):
    try:
        return ok(
            {
                "result_type": "market_performance",
                "items": _service().performance(asset_scope, selector=selector, horizon=horizon),
            }
        )
    except FeatureDisabledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
