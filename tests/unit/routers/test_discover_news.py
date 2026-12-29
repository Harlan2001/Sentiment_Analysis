"""News routing paginates current projections; score validation is tested at the repository."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.repositories.news_research_repository import NewsResearchRepository
from backend.routers import discover


def item(nid, score=None, published="2026-12-20T00:00:00"):
    return {"id": nid, "title": "测试新闻", "pub_time": published,
            "final_score": score, "importance_score": score, "asset_impacts": []}


@pytest.fixture
def reader(monkeypatch):
    window = Mock(return_value=[])
    monkeypatch.setattr(NewsResearchRepository, "from_environment", lambda: SimpleNamespace(news_window=window))
    return window


def call(**changes):
    return discover.discover_news(**{
        "page": 1, "page_size": 20, "direction": None, "source": None,
        "sort": "latest", "days": None, "asset_scope": None, **changes,
    })["data"]


def test_latest_stable_order_uses_current_scores_without_decay_sort(reader):
    reader.return_value = [item(1, 99, "2026-12-19"), item(2, 10), item(3, 20)]
    result = call()
    assert [r["id"] for r in result["items"]] == [3, 2, 1]
    assert result["items"][0]["importance_score"] == 20
    assert reader.call_args.kwargs["days"] is None


def test_recommend_valid_score_then_zero_then_missing_and_correct_pagination(reader):
    reader.return_value = [item(1, None), item(2, 0), item(3, 80)]
    first = call(sort="recommend", page_size=2)
    second = call(sort="recommend", page_size=2, page=2)
    assert first["total"] == 3 and [n["id"] for n in first["items"]] == [3, 2]
    assert second["items"][0]["id"] == 1
    assert second["items"][0]["importance_score"] is None


@pytest.mark.parametrize("days,expected", [(None, 7), (90, 30), (3, 3)])
def test_recommend_window_is_a_display_window(reader, days, expected):
    call(sort="recommend", days=days)
    assert reader.call_args.kwargs["days"] == expected


def test_unknown_sort_and_direction_preserve_read_semantics(reader):
    call(sort="unknown", direction="unknown", days=3)
    assert reader.call_args.kwargs["direction"] is None
    assert reader.call_args.kwargs["days"] == 3


def test_direction_scope_is_explicit_and_target_filters_forwarded(reader):
    result = call(direction="positive")
    assert result["effective_direction_scope"] == "cgb"
    result = call(direction="negative", asset_scope="ust", instrument_id="10Y", horizon="short")
    assert result["effective_direction_scope"] == "ust"
    assert reader.call_args.kwargs["instrument_id"] == "10Y"
    assert reader.call_args.kwargs["horizon"] == "short"


def test_all_actual_asset_tenors_survive_enrichment(reader):
    n = item(1)
    n["asset_impacts"] = [{"asset_scope": scope, "instrument_id": instrument,
                           "market_effect": "bullish"} for scope, instrument in [
        ("cgb", "ALL"), ("credit", "ALL"), ("futures", "T"),
        ("ust", "2Y"), ("ust", "5Y"), ("ust", "10Y"), ("ust", "30Y"),
    ]]
    reader.return_value = [n]
    assert len(call()["items"][0]["asset_impacts"]) == 7


def test_new_rankings_are_not_served_from_a_stale_qualification_cache(monkeypatch):
    build = Mock(side_effect=[{"generation": 1}, {"generation": 2}])
    monkeypatch.setattr(discover, "build_rankings", build)
    assert discover.recommend_rankings(7)["data"]["generation"] == 1
    assert discover.recommend_rankings(7, asset_scope="ust")["data"]["generation"] == 2
    assert build.call_count == 2
    assert build.call_args.kwargs["asset_scope"] == "ust"


def test_empty_page_keeps_total(reader):
    reader.return_value = [item(1)]
    result = call(page=2)
    assert result["total"] == 1 and result["items"] == []
