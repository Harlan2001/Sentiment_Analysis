"""按指定行情来源预览数据并开展研究，由服务端验证版本和资格证据。"""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, model_validator

from backend.common.api_response import ok
from backend.repositories.event_study_repository import StudyPlan
from backend.research.instrument_catalog import CatalogNotFound
from backend.research.platform_readiness import FeatureDisabledError
from backend.research.source_binding import (
    ResearchSourceRequest,
    SourceResearchLoader,
    SourceVersionConflict,
)
from backend.research.source_forecast import SourceForecastAdmissionRepository
from backend.research.source_studies import SourceEventStudyRepository


class SourceResearchRoute(APIRoute):
    def get_route_handler(self):
        """在指定来源的研究接口中区分版本冲突、标的缺失、参数错误和数据不可用。"""
        handler = super().get_route_handler()

        # 将业务异常映射到固定响应，避免向调用方暴露数据源和数据库的内部错误。
        async def source_handler(request):
            try:
                return await handler(request)
            except SourceVersionConflict:
                return JSONResponse(
                    status_code=409, content={"detail": "数据版本已变化或尚未指定，请重新核验"}
                )
            except FeatureDisabledError:
                return JSONResponse(status_code=503, content={"detail": "所选研究功能暂不可用"})
            except CatalogNotFound:
                return JSONResponse(status_code=404, content={"detail": "所选资产或标的不存在"})
            except (RequestValidationError, ValueError):
                return JSONResponse(
                    status_code=422, content={"detail": "研究参数、时点或资格证据不符合要求"}
                )
            except Exception:
                return JSONResponse(
                    status_code=503, content={"detail": "研究数据暂不可用，请稍后重试"}
                )

        return source_handler


router = APIRouter(
    route_class=SourceResearchRoute, prefix="/source-research", tags=["source-research"]
)


def _loader():
    return SourceResearchLoader()


# 返回本次读取的数据版本，供后续研究请求固定同一份输入。
@router.post("/data-preview")
def source_data_preview(source: ResearchSourceRequest):
    data = _loader().load(source)
    try:
        data.require_ready()
        state = "可用于后续证据核验"
    except ValueError:
        state = "研究数据条件尚待补齐"
    return ok(
        {
            "source_binding": data.header(),
            "status": state,
            "note": "内容版本不是审核凭证，不授予正式研究、风险或回测资格",
        }
    )


class SourceStudyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: ResearchSourceRequest
    plan: StudyPlan

    @model_validator(mode="after")
    def bounded_plan(self):
        if self.plan.validation_cutoff_at != self.source.as_of:
            raise ValueError("计划与行情截止点不一致")
        if len(self.plan.calendars) > 4 or any(
            len(c.marks) > 400 for c in self.plan.calendars.values()
        ):
            raise ValueError("研究日历超过有界预览范围")
        return self


def _study_repository(data, *, factor_id=None):
    return SourceEventStudyRepository(data, factor_id=factor_id)


def _preview_study(body, *, factor_id=None):
    data = _loader().load(body.source, require_pin=True)
    data.require_ready()
    plan = body.plan.model_copy(
        update={
            "calendars": {
                scope: calendar.model_copy(update={"valuation_time_verified": False})
                for scope, calendar in body.plan.calendars.items()
            }
        }
    )
    return ok(_study_repository(data, factor_id=factor_id).run(plan, execute=False))


@router.post("/event-study")
def source_event_study(body: SourceStudyRequest):
    return _preview_study(body)


@router.post("/factor-study")
def source_factor_study(body: SourceStudyRequest, factor_id: int = Query(..., gt=0)):
    return _preview_study(body, factor_id=factor_id)


# 固定预览时的行情版本，将研究计划与预测目标交给准入检查。
@router.post("/forecast-admission")
def source_forecast_admission(
    body: SourceStudyRequest, target_key: str = Query(..., max_length=512)
):
    data = _loader().load(body.source, require_pin=True)
    data.require_ready()
    plan = body.plan.model_copy(
        update={
            "calendars": {
                scope: calendar.model_copy(update={"valuation_time_verified": False})
                for scope, calendar in body.plan.calendars.items()
            }
        }
    )
    return ok(SourceForecastAdmissionRepository(data, target_key).run(plan, execute=False))
