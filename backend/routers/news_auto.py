"""Administrator-only controls; no provider details, diagnostics, or payloads in responses."""

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.config.config import API_PREFIX
from backend.dashboard.helpers import admin_check

router = APIRouter(prefix=f"{API_PREFIX}/news-auto", tags=["news-auto"])


def service_for(request: Request):
    service = getattr(request.app.state, "news_auto_service", None)
    if service is None:
        raise HTTPException(503, detail="自动处理服务尚未就绪")
    return service


@router.get("/status")
async def status(request: Request, _admin=Depends(admin_check)):
    return await service_for(request).status()


async def change(request: Request, paused: bool):
    raise HTTPException(409, detail="旧自动分析已停用；此接口不控制爬虫触发的四资产队列")


@router.post("/pause")
async def pause(request: Request, _admin=Depends(admin_check)):
    return await change(request, True)


@router.post("/resume")
async def resume(request: Request, _admin=Depends(admin_check)):
    return await change(request, False)
