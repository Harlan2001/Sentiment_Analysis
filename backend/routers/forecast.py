"""查询预测报告、历史诊断和标的能力，按指定来源预览预测样本。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from backend.common.api_response import ok
from backend.config.config import API_PREFIX
from backend.evaluation.forecast_evaluation import build_forecast_diagnosis
from backend.repositories.forecast_report_repository import ForecastReportRepository
from backend.repositories.research_forecast_repository import ResearchForecastRepository
from backend.research.forecast.service import ForecastEngineeringService
from backend.research.platform_readiness import FeatureDisabledError
from backend.research.source_binding import (
    ResearchSourceRequest,
    SourceReadUnavailable,
    SourceResearchLoader,
    SourceVersionConflict,
)

router = APIRouter(prefix=f"{API_PREFIX}/forecast", tags=["forecast"])


def _repository() -> ForecastReportRepository:
    return ForecastReportRepository.from_environment()


def _engineering_service() -> ForecastEngineeringService:
    return ForecastEngineeringService()


class SourceDatasetPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_key: str
    source: ResearchSourceRequest


# 固定前一步确认的行情版本，预览该预测目标可以使用的数据集。
@router.post("/dataset-preview/source")
def source_dataset_preview(body: SourceDatasetPreviewRequest):
    try:
        data = SourceResearchLoader().load(body.source, require_pin=True)
        return ok(_engineering_service().dataset_preview_from_source(body.target_key, data))
    except SourceVersionConflict as exc:
        raise HTTPException(409, "行情版本发生变化，请重新核验") from exc
    except (FeatureDisabledError, SourceReadUnavailable) as exc:
        raise HTTPException(503, "预测研究暂不可用") from exc
    except ValueError as exc:
        raise HTTPException(422, "预测目标、来源或证据不符合要求") from exc


# 指定日期时查询当天报告，未指定时取最新交易日并按预测类型选择结果。
@router.get("")
def get_forecast_report(date: str = Query(None), limit: int = Query(10)):
    repository = _repository()
    if date:
        reports = repository.list_reports(date)
    else:
        latest = repository.get_latest_trade_date()
        reports = repository.list_reports(latest, by_forecast_type=True) if latest else []
    return ok({"reports": reports, "count": len(reports)})


@router.get("/history")
def get_forecast_history(limit: int = Query(30)):
    repository = _repository()
    history = [
        {
            "date": trade_date,
            "reports": repository.list_reports_by_forecast_type(trade_date),
        }
        for trade_date in repository.list_recent_trade_dates(limit)
    ]
    return ok({"history": history})


@router.get("/diagnosis")
def get_forecast_diagnosis():
    """预测诊断：历史预测与事后实际收益率对账（只读，不建表）。

    返回三周期的命中率、**多数类基准**、差值、平均基点误差、样本数、
    置信区间、三档结论标签，以及校准度序列与置信度分档。

    注意：方向预测的正确对照线是多数类基准（无脑猜多数方向），不是 50%。
    """
    return ok(build_forecast_diagnosis())


@router.get("/capabilities")
def get_forecast_capabilities(
    asset_scope: str | None = Query(
        None,
        pattern="^(cn_gov_bond|credit_bond|cn_treasury_futures|us_treasury)$",
    ),
    instrument_id: str | None = Query(None),
):
    """统一目标与能力登记；返回真实门槛，不触发训练或模型调用。"""

    return ok(
        _engineering_service().capabilities(
            asset_scope=asset_scope,
            instrument_id=instrument_id,
        )
    )


@router.get("/capabilities/{target_key}")
def get_forecast_capability(target_key: str):
    try:
        return ok(_engineering_service().capability_view(target_key))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/dataset-preview")
def get_forecast_dataset_preview(
    target_key: str = Query(...),
    limit: int = Query(260, ge=30, le=2000),
):
    """只读评估真实行情能否构建数据集；不训练、不写库、不补造available_at。"""

    try:
        return ok(_engineering_service().dataset_preview(target_key, limit=limit))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/research-history")
def get_research_forecast_history(
    asset_scope: str | None = Query(
        None,
        pattern="^(cn_gov_bond|credit_bond|cn_treasury_futures|us_treasury)$",
    ),
    target_key: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
):
    """读取P5不可变预测/拒绝版本；未部署测试结构时明确返回空状态。"""

    rows, schema_available = ResearchForecastRepository.from_environment().list_runs(
        asset_scope=asset_scope,
        target_key=target_key,
        limit=limit,
    )
    return ok(
        {
            "items": rows,
            "count": len(rows),
            "schema_available": schema_available,
            "limitations": (
                []
                if schema_available
                else ["P5预测研究表尚未部署；旧中国国债预测历史继续使用原接口"]
            ),
        }
    )
