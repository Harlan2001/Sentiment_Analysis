from __future__ import annotations

import pytest

from backend.business_mcp import service


@pytest.mark.asyncio
async def test_analyze_bond_sentiment_returns_content_and_source_url(monkeypatch):
    monkeypatch.setattr(
        service,
        "get_news_detail",
        lambda *_args, **_kwargs: {
            "data": {
                "title": "政策新闻",
                "publish_time": "2026-09-23T09:00:00",
                "source": "第一财经",
                "source_url": "https://example.test/news/1",
                "content": "这是新闻原文。",
                "direction": "positive",
                "horizon": "medium",
                "reason": "政策支持",
                "factors": ["货币政策"],
                "model": "test-model",
            }
        },
    )

    result = await service.analyze_bond_sentiment(1)

    assert result["source_url"] == "https://example.test/news/1"
    assert result["content"] == "这是新闻原文。"
    assert result["direction"] == "利多"
    assert result["refreshed"] is False


def test_bond_summary_does_not_count_missing_or_mixed_as_neutral():
    result = service._market_sentiment_payload([
        {"direction": None, "direction_state": "mixed"},
        {"direction": None, "direction_state": "unavailable"},
        {"direction": "neutral"},
    ], start_date="2026-12-01", end_date="2026-12-25", keyword=None, source=None)
    assert result["summary"]["neutral_count"] == 1
    assert result["summary"]["unavailable_count"] == 2
    assert result["summary"]["direction_scope"] == "cgb"


@pytest.mark.asyncio
async def test_bond_summary_uses_projected_direction_and_research_refs(monkeypatch):
    monkeypatch.setattr(service, "get_news_detail", lambda *a, **kw: {"data": {
        "publish_time": "2026-12-10", "direction": None, "direction_state": "mixed",
        "reason": "跨期限分歧", "research_factors": [{"factor_ref": "r-1"}],
        "asset_impacts": [{"asset_scope": "cgb", "market_effect": "bullish", "model_name": "unit"}],
    }})
    result = await service.analyze_bond_sentiment(1)
    assert result["direction"] is None and result["reason"] == "跨期限分歧"
    assert result["factors"] == [{"factor_ref": "r-1"}]
