"""测试新闻查询、详情投影与相似结果排序。"""

from contextlib import contextmanager
from datetime import datetime
from typing import Any
from unittest.mock import Mock

from backend.routers import news as news_router


def test_current_projection_replaces_new_legacy_fields_and_masks_source(monkeypatch):
    from backend.repositories.news_research_repository import NewsResearchRepository

    new = {"id": 1, "publish_time": "2026-11-22T00:00:00", "direction": "negative", "reason": "旧理由"}
    current = {"id": 1, "direction": None, "direction_state": "mixed", "model": "glm",
               "source_name": "数据源1", "reason": "当前综合", "score_status": "outdated"}
    monkeypatch.setattr(NewsResearchRepository, "project_news_many", lambda self, ids, **kw: {1: current})
    result = news_router._attach_asset_impacts([new], model="glm")[0]
    assert result["direction"] is None and result["reason"] == "当前综合"
    assert result["source"] == "数据源1" and result["selected_model"] == "glm"
    assert result["analysis_process"] is None and result["analyses"] == []


def test_new_detail_keeps_content_blocks_and_all_asset_factors_without_legacy_queries(monkeypatch):
    from unittest.mock import Mock

    from backend.repositories.news_research_repository import NewsResearchRepository

    def query(sql, *args, **kwargs):
        if "FROM news_content_blocks" in sql:
            return [(2, 1, "image", 1, "", None, "https://unit.invalid/image", "图片", 100,
                     None, None, None, None, "2026-12-10")]
        assert "FROM news" in sql and "analysis" not in sql and "news_factor" not in sql
        return (1, "新闻", "2026-12-10", "正文", "wallstreetcn", "https://unit.invalid", "uid", None, None)

    project = Mock(return_value={1: {"model": "glm", "research_factors": [{"factor_ref": "r-1"}],
                                    "score_status": "completed", "importance_score": 88}})
    monkeypatch.setattr(news_router, "execute_query", query)
    monkeypatch.setattr(NewsResearchRepository, "project_news_many", project)
    result = news_router.get_news_detail(1, model=None, include_all_models=True)["data"]
    assert result["content_blocks"][0]["image_alt"] == "图片"
    assert result["research_factors"] == [{"factor_ref": "r-1"}] and result["importance_score"] == 88
    assert project.call_args.kwargs["include_all_factors"] is True
    assert result["analyses"] == [] and result["selected_model"] == "glm"


def test_asset_list_paginates_current_filtered_window_and_forwards_targets(monkeypatch):
    from unittest.mock import Mock

    from backend.repositories.news_research_repository import NewsResearchRepository

    window = Mock(return_value=[{"id": 1, "pub_time": "2026-12-10"},
                                {"id": 2, "pub_time": "2026-12-11"}])
    monkeypatch.setattr(NewsResearchRepository, "news_window", window)
    result = news_router.query_news(date="2026-12-10", start_date=None, end_date=None,
                                   source="unit", keyword="政策", model="glm", view="best",
                                   include_content=False, limit=1, offset=1,
                                   asset_scope="ust", instrument_id="10Y", horizon="short")
    assert result == [{"id": 1, "pub_time": "2026-12-10"}]
    args = window.call_args.kwargs
    assert args["asset_scope"] == "ust" and args["instrument_id"] == "10Y"
    assert args["horizon"] == "short" and args["end"].day == 10


class _FakeCursor:
    def __init__(self, responses: list[list[dict[str, Any]]]) -> None:
        self._responses = list(responses)
        self.executed: list[tuple[str, Any]] = []

    def execute(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, params))

    def fetchall(self) -> list[dict[str, Any]]:
        if not self._responses:
            return []
        return self._responses.pop(0)


class _FakeConnection:
    def __init__(self, cursor: _FakeCursor) -> None:
        self._cursor = cursor

    def cursor(self, *_args: Any, **_kwargs: Any) -> _FakeCursor:
        return self._cursor


def _patch_db(monkeypatch, responses: list[list[dict[str, Any]]]) -> _FakeCursor:
    cursor = _FakeCursor(responses)

    @contextmanager
    def fake_get_db_connection():
        yield _FakeConnection(cursor)

    monkeypatch.setattr(news_router, "get_db_connection", fake_get_db_connection)
    monkeypatch.setattr(news_router, "_attach_asset_impacts", lambda items, **kwargs: items)
    return cursor


def _sample_row(news_id: int = 101) -> dict[str, Any]:
    return {
        "id": news_id,
        "title": "央行开展逆回购操作",
        "pub_time": datetime(2026, 12, 12, 9, 30, 0),
        "source": "yicai",
        "url": "https://example.com/news/101",
        "global_uid": f"uid-{news_id}",
        "author": "记者",
        "source_news_id": f"src-{news_id}",
        "direction": "看涨",
        "horizon": "短期",
        "reason": "流动性偏宽",
        "model": "deepseek",
    }


def test_query_news_single_view_returns_raw_list(monkeypatch) -> None:
    cursor = _patch_db(monkeypatch, [[_sample_row(101)]])
    monkeypatch.setattr(news_router, "get_default_analysis_model_name", lambda: "deepseek")

    items = news_router.query_news(date="2026-12-12", view="single", limit=10, offset=0)

    assert isinstance(items, list)
    assert len(items) == 1
    assert items[0]["id"] == 101
    assert items[0]["model"] == "deepseek"
    assert "LEFT JOIN analysis a" in cursor.executed[0][0]


def test_query_news_all_view_empty_returns_empty_list(monkeypatch) -> None:
    cursor = _patch_db(monkeypatch, [[]])

    items = news_router.query_news(start_date="2026-12-12", end_date="2026-12-12", view="all")

    assert items == []
    assert len(cursor.executed) == 1


def test_query_news_all_view_merges_analyses_and_returns_list(monkeypatch) -> None:
    news_row = _sample_row(202)
    analysis_rows = [
        {
            "news_id": 202,
            "direction": "看涨",
            "horizon": "中期",
            "reason": "降准预期",
            "model": "deepseek",
        }
    ]
    _patch_db(monkeypatch, [[news_row], analysis_rows])

    items = news_router.query_news(
        start_date="2026-12-12",
        end_date="2026-12-12",
        view="all",
        model="deepseek",
    )

    assert len(items) == 1
    assert items[0]["id"] == 202
    assert items[0]["direction"] == "看涨"
    assert len(items[0]["analyses"]) == 1


def test_get_news_route_delegates_to_query_news_with_ok_envelope(monkeypatch) -> None:
    captured: dict[str, Any] = {}

    def fake_query_news(**kwargs: Any) -> list[dict[str, Any]]:
        captured.update(kwargs)
        return [{"id": 303, "title": "测试新闻"}]

    monkeypatch.setattr(news_router, "query_news", fake_query_news)

    response = news_router.get_news(
        date=None,
        start_date="2026-12-10",
        end_date="2026-12-12",
        source="yicai",
        keyword="降息",
        model=None,
        view="best",
        include_content=False,
        limit=20,
        offset=0,
    )

    assert response == {"data": [{"id": 303, "title": "测试新闻"}]}
    assert captured == {
        "date": None,
        "start_date": "2026-12-10",
        "end_date": "2026-12-12",
        "source": "yicai",
        "keyword": "降息",
        "model": None,
        "view": "best",
        "include_content": False,
        "limit": 20,
        "offset": 0,
        "asset_scope": None, "instrument_id": None, "horizon": None,
    }


def test_similar_news_loads_titles_once_and_preserves_rank(monkeypatch):
    """按向量相似度返回新闻，过滤自身和数据库中已删除的记录。"""
    query = Mock(side_effect=[("测试正文",), [(7, "次相关"), (3, "最相关")]])
    store = Mock()
    store.search.return_value = [
        {"news_id": 1, "score": 1.0},
        {"news_id": 3, "score": 0.9919},
        {"news_id": 8, "score": 0.9826},
        {"news_id": 7, "score": 0.9561},
    ]
    monkeypatch.setattr(news_router, "execute_query", query)
    monkeypatch.setattr(news_router, "get_faiss_store", lambda: store)

    assert news_router.similar_news(1, top_k=3)["data"] == [
        {"news_id": 3, "score": 0.992, "title": "最相关"},
        {"news_id": 7, "score": 0.956, "title": "次相关"},
    ]
    store.search.assert_called_once_with("测试正文", 4)
    assert query.call_count == 2
    assert query.call_args.args[1] == (3, 8, 7)


def test_similar_news_does_not_issue_an_empty_in_query(monkeypatch):
    query = Mock(return_value=("测试正文",))
    store = Mock()
    store.search.return_value = [{"news_id": 1, "score": 1.0}]
    monkeypatch.setattr(news_router, "execute_query", query)
    monkeypatch.setattr(news_router, "get_faiss_store", lambda: store)
    assert news_router.similar_news(1)["data"] == []
    query.assert_called_once()
