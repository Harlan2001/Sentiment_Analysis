"""Administrator-only controls; no provider details, diagnostics, or payloads in responses."""

import asyncio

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
    result = await service_for(request).status()
    if getattr(request.app.state, "news_auto_config_invalid", False):
        result.update(state="配置未完成", missing_conditions=["模型、预算、单价或目标身份配置不完整"],
                      next_step="补齐配置并重新启动后端；不会在配置缺失时调用模型")
    return result


async def change(request: Request, paused: bool):
    service = service_for(request)
    if not service.settings.enabled:
        raise HTTPException(409, detail="自动处理尚未启用，请先完成发布配置")
    try:
        await asyncio.to_thread(service.repository.change_pause, paused)
    except Exception:
        raise HTTPException(503, detail="运行条件未满足，未改变处理状态") from None
    return {"success": True, "state": "已暂停" if paused else "等待处理",
            "next_step": "当前请求结束后停止后续调用" if paused else "继续处理未尝试的新闻，不自动重发失败任务"}


@router.post("/pause")
async def pause(request: Request, _admin=Depends(admin_check)):
    return await change(request, True)


@router.post("/resume")
async def resume(request: Request, _admin=Depends(admin_check)):
    return await change(request, False)
