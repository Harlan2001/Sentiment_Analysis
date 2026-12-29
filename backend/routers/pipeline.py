from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from backend.common.vector_store import get_faiss_store
from backend.config.config import (
    API_PREFIX,
    get_default_analysis_model_name,
)

router = APIRouter(prefix=API_PREFIX, tags=["pipeline"])

logger = logging.getLogger(__name__)


class AnalysisTriggerRequest(BaseModel):
    idempotency_key: str
    mode: str = "model_missing"
    limit: Optional[int] = None  # Legacy input, ignored by the P2 submission path.
    model_name: Optional[str] = None
    news_ids: Optional[List[int]] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    run_vector_index: bool = False
    vector_batch_size: int = 200
    vector_limit: Optional[int] = None
    dry_run: bool = False
    resume: bool = False
    batch_size: int = 20
    max_cost_cny: str = "0"
    input_cny_per_million: Optional[str] = None
    output_cny_per_million: Optional[str] = None
    max_failure_rate: float = 0.2
    min_attempts: int = 1


def _run_vector_index_update(
    batch_size: int = 200, limit: Optional[int] = None
) -> Dict[str, Any]:
    # 连接池在应用启动时已初始化，这里不再重复 init_database（重建两个连接池）
    store = get_faiss_store()

    processed = 0
    added = 0
    loops = 0

    while True:
        if limit is not None and processed >= limit:
            break

        current_batch_size = batch_size
        if limit is not None:
            remaining = limit - processed
            if remaining <= 0:
                break
            current_batch_size = min(batch_size, remaining)

        pending_items = store.get_pending_news(batch_size=current_batch_size)
        if not pending_items:
            break

        loops += 1
        pending_ids = [news_id for news_id, _ in pending_items]
        added_count = store.batch_add(pending_items)
        added += added_count
        store.mark_as_indexed(pending_ids)
        store.save()
        processed += len(pending_items)

    return {
        "loops": loops,
        "processed": processed,
        "added": added,
        "index_size": store.size(),
        "batch_size": batch_size,
        "limit": limit,
    }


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
            mode=payload.mode, batch_size=payload.batch_size,
            model_name=payload.model_name or get_default_analysis_model_name(),
            start_time=payload.start_time, end_time=payload.end_time, news_ids=payload.news_ids,
            dry_run=payload.dry_run, idempotency_key=payload.idempotency_key, resume=payload.resume,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RepositoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {"success": True, "idempotency_key": payload.idempotency_key, **result}
