"""P0/P1 多资产配置和统一只读市场数据 API。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.common.api_response import ok
from backend.config.config import API_PREFIX
from backend.research.historical_research import (
    StudyObservation,
    calculate_event_study,
    calculate_historical_correlation,
)
from backend.research.market_contracts import MarketOverview, MarketSnapshot
from backend.research.market_service import MarketDataService
from backend.research.platform_readiness import FeatureDisabledError

router = APIRouter(prefix=f"{API_PREFIX}/research", tags=["multi-asset-market"])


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
