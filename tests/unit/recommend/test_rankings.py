"""Ranking aggregation on one validated window, not legacy best-model rows."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

from backend.recommend.rankings import build_rankings


def news(nid=1, score=80, direction="positive"):
    return {"id": nid, "title": "测试政策", "pub_time": "2026-12-20 10:00:00", "source": "wallstreetcn",
            "importance_score": score, "final_score": score, "top_category": "POLICY",
            "score_status": "completed" if score is not None else "pending", "score_version": "multi_asset_v2",
            "asset_directions": {s: {"direction": direction, "state": "identified"}
                                 for s in ("cgb", "credit", "futures", "ust")},
            "related_assets": ["cgb", "ust"], "research_factors": [{"factor_id": 9, "factor_ref": "r-9",
              "name": "测试因子", "category": "POLICY", "asset_scope": "cgb"}]}


def test_four_boards_mask_sources_and_do_not_invent_global_direction():
    reader = SimpleNamespace(news_window=Mock(return_value=[news(1), news(2, 70, "negative")]))
    data = build_rankings(7, repository=reader)
    assert reader.news_window.call_count == 1
    assert data["top_news"][0]["source_name"] == "数据源1"
    assert data["top_news"][0]["direction"] is None
    assert "wallstreetcn" not in str(data["top_news"])
    assert data["direction_board_asset_scope"] == "cgb"
    assert data["direction_boards"]["ust"]["negative"][0]["id"] == 2
    factor = data["hot_factors"][0]
    assert factor["factor_ref"] == "r-9" and factor["news_count"] == 2 and factor["hit_rate"] is None
    assert data["category_distribution"] == [{"category": "POLICY", "news_count": 2, "share": 1.0}]


def test_limits_are_display_limits_and_pending_scores_do_not_occupy_top_news():
    items = [news(i, 100 - i) for i in range(1, 22)] + [news(99, None)]
    data = build_rankings(30, repository=SimpleNamespace(news_window=lambda **kwargs: items))
    assert len(data["top_news"]) == 10
    assert len(data["direction_board"]["positive"]) == 5
    assert data["hot_factors"][0]["news_count"] == 22


def test_mixed_is_not_neutral_or_a_directional_vote_and_asset_filter_is_explicit():
    item = news()
    item["asset_directions"]["ust"] = {"direction": None, "state": "mixed"}
    reader = SimpleNamespace(news_window=Mock(return_value=[item]))
    data = build_rankings(7, repository=reader, asset_scope="ust", instrument_id="10Y", horizon="short")
    assert not data["direction_board"]["positive"] and not data["direction_board"]["negative"]
    assert data["top_news"][0]["direction_asset_scope"] == "ust"
    assert data["hot_factors"] == []
    assert reader.news_window.call_args.kwargs["instrument_id"] == "10Y"


def test_empty_boards_are_lists_and_each_factor_counts_once_per_news():
    empty = build_rankings(7, repository=SimpleNamespace(news_window=lambda **kwargs: []))
    assert empty["top_news"] == empty["hot_factors"] == []
    item = news()
    item["research_factors"].append(deepcopy(item["research_factors"][0]))
    data = build_rankings(7, repository=SimpleNamespace(news_window=lambda **kwargs: [item]))
    assert data["hot_factors"][0]["news_count"] == 1
