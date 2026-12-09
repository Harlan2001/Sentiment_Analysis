"""AI 策略历史表启动时的轻量 schema 兜底测试。"""

from __future__ import annotations

from unittest.mock import MagicMock

from backend.repositories.ai_strategy_history_repository import (
    AiStrategyHistoryRepository,
)


def test_ensure_progress_schema_adds_missing_validation_json():
    repository = object.__new__(AiStrategyHistoryRepository)
    connection = MagicMock()
    connection.__enter__.return_value = connection
    cursor = MagicMock()
    cursor.__enter__.return_value = cursor
    connection.cursor.return_value = cursor
    repository._connection = MagicMock(return_value=connection)

    # 前四个进度字段已存在，仅 SaaS 漏掉的 validation_json 需要补齐。
    cursor.fetchone.side_effect = [{"count": 1}] * 4 + [{"count": 0}]

    repository.ensure_progress_schema()

    alter_statements = [
        call.args[0]
        for call in cursor.execute.call_args_list
        if call.args and str(call.args[0]).startswith("ALTER TABLE")
    ]
    assert any("ADD COLUMN validation_json JSON" in sql for sql in alter_statements)
    connection.commit.assert_called_once()
