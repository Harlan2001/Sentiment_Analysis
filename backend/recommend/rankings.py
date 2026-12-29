"""推荐排行榜编排（S3-3）。

repository 只出 SQL 行，本模块负责：
- 行 → API 载荷的塑形与类型收窄（Decimal/float、日期格式化）；
- 数据源名称合规脱敏（NEWS_SOURCE_LABELS，不向前端暴露真实来源名）；
- 方向词归一化（与打分共用 recommend.importance.normalize_direction）。

四榜一次返回：新闻榜 / 热门因子 / 多空榜（利多利空各 Top5）/ 因子类别分布。
路由层负责 TTL 缓存与参数校验，本模块保持无 HTTP 依赖、可单测。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from backend.config.config import NEWS_SOURCE_LABELS
from backend.recommend.importance import normalize_direction

_TOP_NEWS_LIMIT = 10
_DIRECTION_BOARD_LIMIT = 5
_HOT_FACTOR_LIMIT = 10


def _fmt_pub_time(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value or "")


def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    return round(float(value), 4)


def _shape_news_row(row: dict[str, Any]) -> dict[str, Any]:
    source = row.get("source")
    return {
        "id": int(row["id"]),
        "title": row.get("title") or "",
        "pub_time": _fmt_pub_time(row.get("pub_time")),
        "source_name": NEWS_SOURCE_LABELS.get(source, source or ""),
        "direction": normalize_direction(row.get("best_direction")),
        "importance_score": _to_float(row.get("importance_score")),
        "final_score": _to_float(row.get("final_score")),
        "top_category": row.get("top_category"),
    }


def _shape_factor_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "name": row.get("name") or "",
        "category": row.get("category") or "",
        "news_count": int(row.get("news_count") or 0),
        "hit_rate": _to_float(row.get("hit_rate")),
    }


def build_rankings(days, repository=None, *, asset_scope=None, instrument_id=None, horizon=None):
    """Four boards share one current window; no final-payload cache hides invalidated research."""
    from backend.config.config import MULTI_ASSET_SCORE_VERSION
    from backend.event_analysis.contracts import ASSET_SCOPES
    from backend.repositories.news_research_repository import NewsResearchRepository

    reader = repository or NewsResearchRepository.from_environment()
    all_items = reader.news_window(days=days, asset_scope=asset_scope, instrument_id=instrument_id, horizon=horizon)
    items = [n for n in all_items if asset_scope is None or asset_scope in n["related_assets"]]
    scored = sorted((n for n in items if n["final_score"] is not None),
                    key=lambda n: (n["final_score"], str(n["pub_time"]), n["id"]), reverse=True)

    def shape(n, scope=None):
        direction = n["asset_directions"][scope]["direction"] if scope else None
        return {**_shape_news_row({**n, "best_direction": direction}),
                "score_version": n["score_version"], "score_status": n["score_status"],
                "direction_asset_scope": scope, "asset_directions": n["asset_directions"]}

    scopes = [asset_scope] if asset_scope else ASSET_SCOPES
    boards = {scope: {side: [shape(n, scope) for n in scored
                             if n["asset_directions"][scope]["direction"] == side][:_DIRECTION_BOARD_LIMIT]
                      for side in ("positive", "negative")} for scope in scopes}
    hot, categories = {}, {}
    for n in items:
        factors = {f["factor_ref"]: f for f in n["research_factors"]
                   if asset_scope is None or f["asset_scope"] == asset_scope}
        for ref, f in factors.items():
            row = hot.setdefault(ref, {"id": f["factor_id"], "factor_ref": ref, "origin": "research",
                                       "name": f["name"], "category": f["category"], "news_count": 0,
                                       "hit_rate": None})
            row["news_count"] += 1
        for category in {f["category"] for f in factors.values()}:
            categories[category] = categories.get(category, 0) + 1
    total = sum(categories.values())
    selected = asset_scope or "cgb"
    return {
        "days": int(days), "score_version": MULTI_ASSET_SCORE_VERSION,
        "top_news": [shape(n, asset_scope) for n in scored[:_TOP_NEWS_LIMIT]],
        "hot_factors": sorted(hot.values(), key=lambda f: (-f["news_count"], f["factor_ref"]))[:_HOT_FACTOR_LIMIT],
        "direction_boards": boards, "direction_board_asset_scope": selected,
        "direction_board": boards[selected],
        "category_distribution": [{"category": c, "news_count": count, "share": round(count / total, 4)}
                                  for c, count in sorted(categories.items(), key=lambda pair: (-pair[1], pair[0]))],
    }
