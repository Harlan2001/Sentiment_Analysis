"""查询公共事件、来源证据和资产影响，提交单条新闻分析。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from backend.common.api_response import ok
from backend.config.config import API_PREFIX
from backend.event_analysis.service import enqueue_news_analysis
from backend.repositories.event_analysis_repository import EventAnalysisRepository

router = APIRouter(prefix=f"{API_PREFIX}/research-events", tags=["research-events"])


def _repository() -> EventAnalysisRepository:
    return EventAnalysisRepository.from_environment()


def _owner(request: Request) -> str:
    return str(getattr(request.state, "username", None) or "admin")


# 手动分析与爬虫共用四资产队列，强制刷新只作用于指定新闻。
@router.post("/news/{news_id}/analyze")
def analyze_news(
    request: Request, news_id: int, model: str | None = Query(None, max_length=128),
    force: bool = Query(False),
):
    try:
        task = enqueue_news_analysis(news_id, _owner(request), model_name=model, force=force)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ok(task)


@router.get("/tasks/{task_id}")
def get_task(request: Request, task_id: int):
    task = _repository().get_task(task_id)
    if not task or str(task.get("owner_username")) != _owner(request):
        raise HTTPException(status_code=404, detail="事件分析任务不存在")
    return ok(task)


def _can_view_internal(request: Request) -> bool:
    return str(getattr(request.state, "username", "anonymous")) != "anonymous"


@router.get("/{event_id}")
def get_event(request: Request, event_id: int):
    event = _repository().get_event_detail(
        event_id, include_internal_evidence=_can_view_internal(request)
    )
    if not event:
        raise HTTPException(status_code=404, detail="公共事件不存在")
    return ok(event)


@router.get("/{event_id}/impact-versions")
def get_impact_versions(
    request: Request,
    event_id: int,
    asset_scope: str = Query(..., pattern="^(cgb|credit|futures|ust)$"),
    instrument_id: str | None = Query(None, max_length=64),
):
    if not _repository().get_event_detail(
        event_id, include_internal_evidence=_can_view_internal(request)
    ):
        raise HTTPException(status_code=404, detail="公共事件不存在")
    return ok(_repository().list_impact_versions(event_id, asset_scope, instrument_id))


@router.get("/evidence/{evidence_id}/detail")
def get_evidence(request: Request, evidence_id: int):
    evidence = _repository().get_evidence(evidence_id)
    if not evidence:
        raise HTTPException(status_code=404, detail="证据不存在")
    if evidence.get("authorization_scope") != "public" and not _can_view_internal(request):
        raise HTTPException(status_code=403, detail="当前用户无权查看该证据")
    return ok(evidence)
