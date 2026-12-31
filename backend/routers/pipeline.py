"""接收爬虫提交的新闻范围，交给四资产队列处理幂等提交和恢复。"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from backend.config.config import (
    API_PREFIX,
    get_default_analysis_model_name,
)

router = APIRouter(prefix=API_PREFIX, tags=["pipeline"])


class AnalysisTriggerRequest(BaseModel):
    idempotency_key: str
    mode: str = "model_missing"
    model_name: str | None = None
    news_ids: list[int] | None = None
    start_time: str | None = None
    end_time: str | None = None
    run_vector_index: bool = False
    dry_run: bool = False
    resume: bool = False
    batch_size: int = 20


@router.post("/internal/pipeline/trigger")
async def trigger_hourly_pipeline(payload: AnalysisTriggerRequest, request: Request):
    """爬虫触发四资产任务提交；显式 dry_run=true 只预览，不限制处理总数。"""
    from backend.event_analysis.service import submit_news_analysis_pipeline
    from backend.repositories.base import RepositoryError

    if payload.run_vector_index:
        raise HTTPException(status_code=422, detail="新闻分析批次不隐式执行向量批处理")
    try:
        result = await asyncio.to_thread(
            submit_news_analysis_pipeline,
            owner_username=str(getattr(request.state, "username", None) or "admin"),
            mode=payload.mode,
            batch_size=payload.batch_size,
            model_name=payload.model_name or get_default_analysis_model_name(),
            start_time=payload.start_time,
            end_time=payload.end_time,
            news_ids=payload.news_ids,
            dry_run=payload.dry_run,
            idempotency_key=payload.idempotency_key,
            resume=payload.resume,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RepositoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {"success": True, "idempotency_key": payload.idempotency_key, **result}
