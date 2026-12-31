"""首页公共研究卡片的只读聚合服务。

首页前端当前仍复用各业务接口；本服务提供稳定的后端读模型，供后续联调或其他
客户端使用。它不创建任务、不调用模型，也不聚合账号私有数据。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from backend.research.market_service import MarketDataService

Loader = Callable[[], Any]


def _unwrap(response: Any) -> Any:
    if isinstance(response, dict) and "data" in response:
        return response["data"]
    return response


def _load_market() -> dict[str, Any]:
    return MarketDataService().overview(limit=2).model_dump(mode="json")


def _load_news() -> dict[str, Any]:
    from backend.routers.discover import discover_news

    return _unwrap(
        discover_news(
            page=1,
            page_size=6,
            direction=None,
            source=None,
            sort="recommend",
            days=7,
            asset_scope=None,
        )
    )


def _load_rankings() -> dict[str, Any]:
    from backend.routers.discover import recommend_rankings

    return _unwrap(recommend_rankings(days=7))


def _load_forecast_summary() -> dict[str, Any] | None:
    from backend.routers.discover import market_panel

    panel = _unwrap(market_panel())
    return panel.get("ai_summary") if isinstance(panel, dict) else None


class HomeOverviewService:
    """按区块隔离失败，避免一个数据源拖垮整个首页公共读模型。"""

    def __init__(
        self,
        *,
        market_loader: Loader = _load_market,
        news_loader: Loader = _load_news,
        rankings_loader: Loader = _load_rankings,
        forecast_loader: Loader = _load_forecast_summary,
    ) -> None:
        self.loaders = {
            "market_snapshot": market_loader,
            "top_news": news_loader,
            "research_rankings": rankings_loader,
            "forecast_summary": forecast_loader,
        }

    @staticmethod
    def _section(loader: Loader) -> dict[str, Any]:
        try:
            data = loader()
        except Exception as exc:
            return {
                "status": "error",
                "data": None,
                "error_code": type(exc).__name__,
            }
        return {
            "status": "empty" if data is None else "available",
            "data": data,
            "error_code": None,
        }

    def overview(self) -> dict[str, Any]:
        """逐块读取首页研究内容，个别数据源不可用时仍返回其余区块。"""
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "sections": {
                name: self._section(loader) for name, loader in self.loaders.items()
            },
            "personal_data": {
                "included": False,
                "reason": "账号布局、关注、组合和任务继续通过各自鉴权接口读取",
            },
            "limitations": [
                "只聚合已入库结果，打开首页不会触发LLM、分析任务或重试",
                "各资产指标口径不同，不生成统一多空总分",
            ],
            "contract_version": "home-overview-v1",
        }
