"""Unit tests for inline chat charts, WebSearch/web_fetch, multi-source citations,
research cards, and multi-date yield curve comparison API.
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.agent.chat_charts import extract_chat_charts, merge_chat_charts
from backend.agent.references import cited_references, extract_references, merge_references
from backend.agent.web_search import (
    execute_web_fetch,
    execute_web_search,
    is_safe_public_url,
)
from backend.app import app
from backend.repositories.research_card_repository import build_research_card_report

# ── 1. Inline Chat Charts ─────────────────────────────────────────────────


def test_extract_chat_charts_yield_and_spread_and_panel():
    yield_res = {
        "period": "10Y",
        "yield_series": [
            {"date": "2026-11-25", "value": 2.08},
            {"date": "2026-11-26", "value": 2.05},
            {"date": "2026-11-27", "value": 2.03},
        ],
    }
    charts = extract_chat_charts("news_get_yield", yield_res)
    assert len(charts) == 1
    assert charts[0]["unit"] == "%"
    assert charts[0]["date_range"] == "2026-11-25 ~ 2026-11-27"
    assert len(charts[0]["table"]["rows"]) == 3

    spread_res = {
        "series": [
            {"date": "2026-11-25", "spread_bp": 42.5},
            {"date": "2026-11-26", "spread_bp": 44.0},
        ]
    }
    spread_charts = extract_chat_charts("credit_spread_overview", spread_res)
    assert len(spread_charts) == 1
    assert spread_charts[0]["asset"] == "信用债"
    assert spread_charts[0]["unit"] == "bp"

    panel_res = {
        "yields": {
            "items": [
                {
                    "period": "10Y",
                    "sparkline": {
                        "dates": ["2026-11-24", "2026-11-25"],
                        "values": [2.10, 2.08],
                    },
                }
            ]
        }
    }
    panel_charts = extract_chat_charts("discover_market_panel", panel_res)
    assert len(panel_charts) == 1

    merged = merge_chat_charts(charts, [*spread_charts, *panel_charts, *charts])
    assert len(merged) == 3


# ── 2. WebSearch & SSRF-Safe web_fetch ────────────────────────────────────


def test_is_safe_public_url_blocks_private_and_local():
    assert is_safe_public_url("http://127.0.0.1:8000/secret")[0] is False
    assert is_safe_public_url("http://localhost/admin")[0] is False
    assert is_safe_public_url("http://10.0.0.5/internal")[0] is False
    assert is_safe_public_url("http://169.254.169.254/latest/meta-data")[0] is False
    assert is_safe_public_url("file:///etc/passwd")[0] is False
    assert is_safe_public_url("https://8.8.8.8/test")[0] is True


def test_web_search_unavailable_without_key(monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_ENABLED", "false")
    monkeypatch.setenv("WEB_SEARCH_API_KEY", "")
    res = execute_web_search("央行最新降准公告")
    assert res["status"] == "unavailable"
    assert res["results"] == []


def test_web_search_tavily_normalization(monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_ENABLED", "true")
    monkeypatch.setenv("WEB_SEARCH_PROVIDER", "tavily")
    monkeypatch.setenv("WEB_SEARCH_API_KEY", "test-key")

    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "results": [
            {
                "title": "中国人民银行公开市场业务交易公告",
                "url": "https://www.pbc.gov.cn/notice/123",
                "content": "开展 7 天期逆回购操作 1000 亿元。",
                "published_date": "2026-12-02",
            }
        ]
    }
    mock_client = MagicMock()
    mock_client.__enter__.return_value.post.return_value = mock_resp

    with patch("backend.agent.web_search.httpx.Client", return_value=mock_client):
        res = execute_web_search("央行逆回购")

    assert res["status"] == "ok"
    assert res["untrusted_web_content"] is True
    assert len(res["results"]) == 1
    hit = res["results"][0]
    assert hit["source_type"] == "web"
    assert hit["publisher"] == "pbc.gov.cn"
    assert hit["citation_id"].startswith("web:")


def test_web_fetch_blocks_ssrf():
    res = execute_web_fetch("http://127.0.0.1:3306/")
    assert res["status"] == "blocked"


# ── 3. Multi-Source References Validation ─────────────────────────────────


def test_multi_source_references_reject_hallucinated_urls():
    news_refs = extract_references(
        "news_search",
        [{"id": 101, "title": "央行宣布降准25bp", "source": "财联社", "pub_time": "2026-12-01"}],
    )
    web_refs = extract_references(
        "web_search",
        {
            "status": "ok",
            "results": [
                {
                    "citation_id": "web:abc123",
                    "source_type": "web",
                    "title": "财政部国债发行计划",
                    "publisher": "mof.gov.cn",
                    "url": "https://www.mof.gov.cn/plan",
                    "fetched_at": "2026-12-02T00:00:00Z",
                }
            ],
        },
    )
    merged = merge_references(news_refs, web_refs)
    assert len(merged) == 2

    markdown = (
        "综合来看，央行宣布降准25bp（新闻ID：101），同时参考 财政部国债发行计划 "
        "https://www.mof.gov.cn/plan 以及模型编造链接 https://fake.example.com/nope 。"
    )
    verified = cited_references(markdown, merged)
    assert len(verified) == 2
    assert {item["source_type"] for item in verified} == {"news", "web"}
    assert all("fake.example.com" not in str(item.get("url") or "") for item in verified)


# ── 4. Research Card Report & Router ──────────────────────────────────────


def test_build_research_card_report_markdown():
    md = build_research_card_report(
        title="10Y 国债下行复盘",
        asset_label="中国国债",
        date_range="2026-11-20 ~ 2026-11-30",
        conclusion_markdown="## 核心结论\n资金面宽松带动利率下行。",
        citations=[
            {"source_type": "news", "news_id": 101, "title": "央行降准", "source": "财联社", "publish_time": "2026-11-25"},
            {"source_type": "web", "title": "财政部公告", "publisher": "mof.gov.cn", "url": "https://www.mof.gov.cn/a"},
        ],
        charts=[{"title": "10Y收益率", "date_range": "2026-11-20 ~ 2026-11-30", "unit": "%", "source": "中债"}],
        created_at_iso="2026-12-03 15:00:00",
    )
    assert "# 10Y 国债下行复盘" in md
    assert "新闻ID：101" in md
    assert "https://www.mof.gov.cn/a" in md


def test_research_card_router_create_and_list():
    fake_card = {
        "id": "card-1",
        "title": "利率债观察",
        "asset_key": "cn_gov_bond",
        "asset_label": "中国国债",
        "date_range": "2026-11-01 ~ 2026-11-30",
        "conclusion_markdown": "核心结论",
        "citations": [],
        "charts": [],
        "report_markdown": "# 利率债观察",
        "file_library_id": "research_card:card-1",
        "created_at": "2026-12-03T15:00:00",
    }
    mock_repo = MagicMock()
    mock_repo.create_card.return_value = fake_card
    mock_repo.list_cards.return_value = [fake_card]

    with patch("backend.routers.workbench_research_cards._repository", return_value=mock_repo):
        client = TestClient(app)
        resp = client.post(
            "/sapi/workbench/research-cards",
            json={"title": "利率债观察", "conclusion_markdown": "核心结论", "asset_key": "cn_gov_bond"},
        )
        assert resp.status_code == 201
        assert resp.json()["data"]["id"] == "card-1"

        list_resp = client.get("/sapi/workbench/research-cards")
        assert list_resp.status_code == 200
        assert list_resp.json()["data"]["total"] == 1


# ── 5. Multi-Date Yield Curve Comparison API ──────────────────────────────


def test_discover_yield_curves_substitution_and_diffs():
    fake_cursor = MagicMock()
    # Queries: MAX(date) -> 2026-12-01; then for 2 requested dates:
    # 1) 2026-12-01 -> effective 2026-12-01
    # 2) 2026-11-29 (Sunday) -> effective 2026-11-27 (substituted=True)
    fake_cursor.fetchone.side_effect = [
        (date(2026, 12, 1),),
        (date(2026, 12, 1),),
        (date(2026, 11, 27),),
    ]
    fake_cursor.fetchall.side_effect = [
        [("2Y", 1.45), ("10Y", 2.05)],
        [("2Y", 1.40), ("10Y", 2.00)],
    ]
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value.cursor.return_value = fake_cursor

    with patch("backend.routers.discover.get_db_connection", return_value=fake_conn):
        client = TestClient(app)
        resp = client.get("/sapi/discover/yield-curves?dates=2026-12-01,2026-11-29")
        assert resp.status_code == 200
        payload = resp.json()["data"]
        assert payload["latest_trade_date"] == "2026-12-01"
        assert len(payload["curves"]) == 2
        assert payload["curves"][0]["substituted"] is False
        assert payload["curves"][1]["substituted"] is True
        assert payload["curves"][1]["effective_date"] == "2026-11-27"
        row_10y = next(r for r in payload["comparison_rows"] if r["period"] == "10Y")
        assert row_10y["values"] == [2.05, 2.0]
        assert row_10y["diffs_bp"] == [None, 5.0]

        too_many = client.get("/sapi/discover/yield-curves?dates=2026-12-01,2026-11-28,2026-11-20,2026-11-10,2026-11-01")
        assert too_many.status_code == 400
