"""news_summary/service：新闻行格式化与真实 query_news / dispatcher 路径单测（不触真 DB/LLM）。"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.news_summary import service as news_summary_service
from backend.news_summary.service import _news_line, generate_daily_news_summary
from backend.routers import news as news_router
from backend.task_execution.dispatcher import AITaskDispatcher
from backend.task_execution.queue import TaskHandle


class TestNewsLine:
    def _item(self, **overrides):
        item = {
            "id": 1,
            "publish_time": "2026-09-01",
            "source": "新华网",
            "direction": "positive",
            "horizon": "短期",
            "title": "央行降低存款准备金率",
            "reason": "释放流动性支持实体经济",
        }
        item.update(overrides)
        return item

    def test_full_line(self):
        out = _news_line(self._item())
        assert out == (
            "- [1] 2026-09-01 | 新华网 | positive/短期 | 央行降低存款准备金率 | 释放流动性支持实体经济"
        )

    def test_missing_reason_defaults_to_waiting(self):
        item = self._item()
        item.pop("reason", None)
        assert "待分析" in _news_line(item)

    def test_reason_truncated_and_collapsed(self):
        item = self._item(reason=" 长" + "字" * 500 + " 短")
        out = _news_line(item)
        reason_part = out.split(" | ")[-1]
        assert len(reason_part) <= 260

    def test_missing_title_ok(self):
        out = _news_line(self._item(title=""))
        assert out.startswith("- [1]")


def _patch_news_db(monkeypatch, rows: list[dict]):
    cursor = MagicMock()
    cursor.fetchall.return_value = rows
    conn = MagicMock()
    conn.cursor.return_value = cursor

    @contextmanager
    def _fake_conn():
        yield conn

    monkeypatch.setattr(news_router, "get_db_connection", _fake_conn)
    monkeypatch.setattr(news_router, "_attach_asset_impacts", lambda items: items)
    return cursor


class TestGenerateDailyNewsSummary:
    @pytest.mark.asyncio
    async def test_empty_date_range_uses_real_query_news_without_query_object_error(
        self, monkeypatch
    ):
        """回归 T14 阻断项：服务层复用 query_news，不再拿到 FastAPI Query 默认对象或 ok() 包装字典。"""
        cursor = _patch_news_db(monkeypatch, [])
        complete_llm = AsyncMock()
        monkeypatch.setattr(news_summary_service, "_complete", complete_llm)

        repo = MagicMock()
        repo.get_task.return_value = {
            "id": 371,
            "start_date": "2026-12-12",
            "end_date": "2026-12-12",
            "sources_json": ["yicai"],
            "focus": "",
        }
        stages: list[tuple[str, str]] = []

        await generate_daily_news_summary(
            repo,
            "admin",
            371,
            lease_token="lease-1",
            run_id=10,
            stage_callback=lambda name, msg: stages.append((name, msg)),
        )

        cursor.execute.assert_called_once()
        sql, params = cursor.execute.call_args.args
        assert "BETWEEN %s AND %s" in sql
        assert "LIMIT %s OFFSET %s" not in sql
        assert params == ["2026-12-12", "2026-12-12", "yicai"]
        complete_llm.assert_not_awaited()
        repo.complete_task.assert_called_once_with(
            "admin",
            371,
            status="empty",
            news_count=0,
            source_stats={},
            summary="该日期范围和来源下没有可总结的新闻，未调用 AI。",
            references=[],
            lease_token="lease-1",
            run_id=10,
        )
        assert [name for name, _ in stages] == ["loading", "saving"]

    @pytest.mark.asyncio
    async def test_non_empty_range_reads_list_items_and_completes_summary(
        self, monkeypatch
    ):
        _patch_news_db(
            monkeypatch,
            [
                {
                    "id": 101,
                    "title": "央行开展逆回购操作",
                    "pub_time": datetime(2026, 12, 11, 9, 30, 0),
                    "source": "yicai",
                    "url": "https://example.local/101",
                    "global_uid": "u-101",
                    "author": None,
                    "source_news_id": "s-101",
                    "direction": "利多",
                    "horizon": "短期",
                    "reason": "维护流动性充裕",
                    "model": "deepseek",
                },
                {
                    "id": 102,
                    "title": "国债发行需求稳健",
                    "pub_time": datetime(2026, 12, 11, 10, 0, 0),
                    "source": "yicai",
                    "url": "https://example.local/102",
                    "global_uid": "u-102",
                    "author": None,
                    "source_news_id": "s-102",
                    "direction": "中性",
                    "horizon": "中期",
                    "reason": "投标倍数平稳",
                    "model": "deepseek",
                },
            ],
        )
        complete_llm = AsyncMock(return_value="## 当日债市摘要\n\n流动性保持合理充裕。")
        monkeypatch.setattr(news_summary_service, "_complete", complete_llm)

        repo = MagicMock()
        repo.get_task.return_value = {
            "id": 372,
            "start_date": "2026-12-11",
            "end_date": "2026-12-11",
            "sources_json": [],
            "focus": "流动性",
        }

        await generate_daily_news_summary(
            repo,
            "admin",
            372,
            lease_token="lease-2",
            run_id=11,
        )

        complete_llm.assert_awaited_once()
        repo.complete_task.assert_called_once()
        kwargs = repo.complete_task.call_args.kwargs
        assert kwargs["status"] == "succeeded"
        assert kwargs["news_count"] == 2
        assert kwargs["source_stats"] == {"数据源2": 2}
        assert len(kwargs["references"]) == 2

    @pytest.mark.asyncio
    async def test_dispatcher_executes_daily_news_empty_range_cleanly(self, monkeypatch):
        """验证真实 AITaskDispatcher._execute 路径对空新闻日期范围正常收敛为 empty 而非 failed。"""
        _patch_news_db(monkeypatch, [])
        repo = MagicMock()
        repo.get_task.return_value = {
            "id": 373,
            "start_date": "2026-12-12",
            "end_date": "2026-12-12",
            "sources_json": [],
            "focus": "",
        }
        monkeypatch.setattr(
            "backend.repositories.news_summary_repository.DailyNewsSummaryRepository.from_environment",
            lambda: repo,
        )

        queue = MagicMock()
        queue.heartbeat.return_value = True
        dispatcher = AITaskDispatcher(queue=queue, heartbeat_seconds=60)
        handle = TaskHandle(
            task_type="daily_news",
            domain_id="373",
            owner_username="admin",
            lease_token="lease-3",
            run_id=12,
            requested_model=None,
        )

        await dispatcher._execute(handle)

        queue.fail.assert_not_called()
        repo.complete_task.assert_called_once()
        assert repo.complete_task.call_args.kwargs["status"] == "empty"
