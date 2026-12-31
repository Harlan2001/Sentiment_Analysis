"""向旧版管理端说明轮询已停用，避免误操作爬虫触发的四资产队列。"""

from fastapi import APIRouter, Depends, HTTPException

from backend.common.datetime_util import local_now
from backend.config.config import API_PREFIX
from backend.dashboard.helpers import admin_check
from backend.event_analysis.policy import NEWS_START

router = APIRouter(
    prefix=f"{API_PREFIX}/news-auto", tags=["news-auto"], dependencies=[Depends(admin_check)]
)


# 保留旧页面需要的状态字段，停用的轮询器不代表四资产队列的运行状态。
@router.get("/status")
async def status():
    return {
        "enabled": False,
        "state": "旧自动分析已停用",
        "active": False,
        "window_start": str(NEWS_START),
        "window_end": str(local_now()),
        "batch_size": None,
        "concurrency": 0,
        "last_check": None,
        "daily_budget_cny": None,
        "reserved_today_cny": None,
        "missing_conditions": [],
        "next_step": "新闻入库后由爬虫触发四资产队列；此处不控制该队列",
    }


@router.post("/pause", name="pause")
@router.post("/resume", name="resume")
async def retired_control():
    raise HTTPException(409, detail="旧自动分析已停用；此接口不控制爬虫触发的四资产队列")
