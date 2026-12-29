"""Retired legacy poller; crawler triggers now submit P2 through the hourly endpoint."""

from backend.event_analysis.policy import NEWS_START, local_now


class NewsAutoService:
    async def status(self) -> dict:
        return {
            "enabled": False, "state": "旧自动分析已停用", "active": False,
            "window_start": str(NEWS_START), "window_end": str(local_now()),
            "batch_size": None, "concurrency": 0, "last_check": None,
            "daily_budget_cny": None, "reserved_today_cny": None,
            "missing_conditions": [],
            "next_step": "新闻入库后由爬虫触发四资产队列；此处不控制该队列",
        }


async def start_news_auto(app) -> None:
    app.state.news_auto_service = NewsAutoService()


async def stop_news_auto(app) -> None:
    pass
