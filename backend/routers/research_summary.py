"""仅B04使用用户响应与错误白名单，不改变既有诊断接口。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from backend.common.api_response import ok
from backend.research.instrument_catalog import CatalogNotFound, SourceMode
from backend.research.user_summary import (
    CoverageSummary,
    PanelSummary,
    PublicModel,
    UserSummaryService,
)


class PublicError(PublicModel):
    detail: str


class PublicSummaryRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def public_handler(request):
            try:
                return await handler(request)
            except RequestValidationError:
                return JSONResponse(
                    status_code=422,
                    content={
                        "detail": "参数不完整或不符合要求，请检查选择项和日期范围",
                    },
                )
            except CatalogNotFound:
                return JSONResponse(status_code=404, content={"detail": "未找到所选资产或标的"})
            except ValueError:
                return JSONResponse(
                    status_code=422,
                    content={
                        "detail": "选择项或日期范围不符合要求，请核对后重试",
                    },
                )
            except Exception:
                return JSONResponse(
                    status_code=503,
                    content={
                        "detail": "暂时无法读取研究摘要，请稍后重试",
                    },
                )

        return public_handler


router = APIRouter(
    route_class=PublicSummaryRoute,
    tags=["multi-asset-summary"],
    responses={status: {"model": PublicError} for status in (404, 422, 503)},
)


@router.get("/market-data/coverage", response_model=dict[str, CoverageSummary])
def market_coverage(
    source_mode: SourceMode = Query(...),
    start: date = Query(...),
    end: date = Query(...),
    asset_scope: str | None = Query(None),
    as_of: datetime | None = Query(None),
    snapshot_key: str | None = Query(None),
    contract: str | None = Query(None),
):
    return ok(
        UserSummaryService().coverage(
            source_mode,
            start=start,
            end=end,
            asset_scope=asset_scope,
            as_of=as_of,
            snapshot_key=snapshot_key,
            contract=contract,
        )
    )


@router.get("/{asset_scope}/panel-summary", response_model=dict[str, PanelSummary])
def panel_summary(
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
    horizon: Literal["1D", "5D", "20D"] = Query("1D"),
    forecast_type: Literal[
        "direction", "qualitative", "probability", "magnitude", "interval"
    ] = Query("direction"),
):
    return ok(
        UserSummaryService().panel(
            asset_scope,
            source_mode,
            start=start,
            end=end,
            as_of=as_of,
            instrument_id=instrument_id,
            selector=selector,
            dataset_kind=dataset_kind,
            metric=metric,
            contract=contract,
            snapshot_key=snapshot_key,
            source_version=source_version,
            horizon=horizon,
            forecast_type=forecast_type,
        )
    )
