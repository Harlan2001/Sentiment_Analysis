"""首页布局仓储单测：脚本化假连接，不访问真实数据库。"""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime
from unittest.mock import MagicMock

import pymysql
import pytest

from backend.repositories.workbench_home_repository import (
    HomeLayoutConflictError,
    WorkbenchHomeRepository,
)

CONFIG = {
    "schema_version": 1,
    "layouts": {
        "desktop": {
            "items": [{"id": "market_snapshot", "x": 0, "y": 0, "w": 6, "h": 3}]
        },
        "mobile": {
            "items": [{"id": "market_snapshot", "x": 0, "y": 0, "w": 2, "h": 3}]
        },
    },
}
UPDATED_AT = datetime(2026, 12, 1, 10, 20, 30, 123456)


def _row(revision=1, config=None):
    return {
        "config_json": json.dumps(config if config is not None else CONFIG),
        "revision": revision,
        "updated_at": UPDATED_AT,
    }


@pytest.fixture
def fake_db(monkeypatch):
    cursor = MagicMock()
    cursor.execute.return_value = 1
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor
    connection.cursor.return_value.__exit__.return_value = False

    @contextmanager
    def fake_connection():
        yield connection

    monkeypatch.setattr("backend.repositories.base.get_repo_connection", fake_connection)
    return cursor, connection


def _normalized_calls(cursor):
    return [(" ".join(call.args[0].split()), call.args[1]) for call in cursor.execute.call_args_list]


def test_get_returns_none_for_uninitialized_owner(fake_db):
    cursor, connection = fake_db
    cursor.fetchone.return_value = None

    result = WorkbenchHomeRepository().get("alice")

    assert result is None
    sql, params = _normalized_calls(cursor)[0]
    assert sql.startswith("SELECT config_json, revision, updated_at")
    assert "WHERE owner_username = %s" in sql
    assert params == ("alice",)
    connection.commit.assert_not_called()
    connection.rollback.assert_not_called()


def test_get_deserializes_config_and_timestamp(fake_db):
    cursor, _ = fake_db
    cursor.fetchone.return_value = _row(revision=4)

    result = WorkbenchHomeRepository().get("alice")

    assert result == {
        "config": CONFIG,
        "revision": 4,
        "updated_at": "2026-12-01T10:20:30.123456",
    }


def test_first_save_uses_plain_insert_then_select_and_commit(fake_db):
    cursor, connection = fake_db
    cursor.fetchone.return_value = _row(revision=1)

    result = WorkbenchHomeRepository().save(
        "alice", expected_revision=0, config=CONFIG
    )

    calls = _normalized_calls(cursor)
    assert len(calls) == 2
    insert_sql, insert_params = calls[0]
    assert insert_sql.startswith("INSERT INTO workbench_home_layouts")
    assert "VALUES (%s, %s, 1)" in insert_sql
    assert "ON DUPLICATE KEY UPDATE" not in insert_sql
    assert insert_params == (
        "alice",
        json.dumps(CONFIG, ensure_ascii=False, separators=(",", ":")),
    )
    assert calls[1][0].startswith("SELECT config_json, revision, updated_at")
    assert calls[1][1] == ("alice",)
    connection.commit.assert_called_once_with()
    connection.rollback.assert_not_called()
    assert result == {
        "config": CONFIG,
        "revision": 1,
        "updated_at": "2026-12-01T10:20:30.123456",
    }


def test_existing_save_uses_conditional_update_and_returns_selected_row(fake_db):
    cursor, connection = fake_db
    updated_config = {**CONFIG, "schema_version": 1}
    cursor.fetchone.return_value = _row(revision=5, config=updated_config)

    result = WorkbenchHomeRepository().save(
        "alice", expected_revision=4, config=updated_config
    )

    calls = _normalized_calls(cursor)
    assert len(calls) == 2
    update_sql, update_params = calls[0]
    assert update_sql.startswith("UPDATE workbench_home_layouts")
    assert "SET config_json = %s, revision = %s" in update_sql
    assert "WHERE owner_username = %s AND revision = %s" in update_sql
    assert update_params == (
        json.dumps(updated_config, ensure_ascii=False, separators=(",", ":")),
        5,
        "alice",
        4,
    )
    assert calls[1][0].startswith("SELECT config_json, revision, updated_at")
    connection.commit.assert_called_once_with()
    connection.rollback.assert_not_called()
    assert result["config"] == updated_config
    assert result["revision"] == 5


def test_first_save_duplicate_primary_key_is_409_and_rolls_back(fake_db):
    cursor, connection = fake_db
    cursor.execute.side_effect = pymysql.err.IntegrityError(1062, "Duplicate entry 'alice'")

    with pytest.raises(HomeLayoutConflictError) as exc_info:
        WorkbenchHomeRepository().save("alice", expected_revision=0, config=CONFIG)

    assert exc_info.value.status_code == 409
    assert "已初始化" in str(exc_info.value)
    connection.rollback.assert_called_once_with()
    connection.commit.assert_not_called()
    cursor.fetchone.assert_not_called()


def test_stale_or_missing_conditional_update_is_409_and_rolls_back(fake_db):
    cursor, connection = fake_db
    cursor.execute.return_value = 0

    with pytest.raises(HomeLayoutConflictError) as exc_info:
        WorkbenchHomeRepository().save("alice", expected_revision=3, config=CONFIG)

    assert exc_info.value.status_code == 409
    assert "版本已变化" in str(exc_info.value)
    connection.rollback.assert_called_once_with()
    connection.commit.assert_not_called()
    assert len(cursor.execute.call_args_list) == 1
    cursor.fetchone.assert_not_called()


def test_non_duplicate_integrity_error_is_not_misreported_as_revision_conflict(fake_db):
    cursor, connection = fake_db
    error = pymysql.err.IntegrityError(1048, "Column cannot be null")
    cursor.execute.side_effect = error

    with pytest.raises(pymysql.err.IntegrityError) as exc_info:
        WorkbenchHomeRepository().save("alice", expected_revision=0, config=CONFIG)

    assert exc_info.value is error
    connection.rollback.assert_called_once_with()
    connection.commit.assert_not_called()


def test_select_runs_before_commit_on_the_same_connection(fake_db):
    cursor, connection = fake_db
    events = []
    cursor.fetchone.return_value = _row()

    def execute(sql, params=()):
        events.append("select" if sql.lstrip().startswith("SELECT") else "insert")
        return 1

    cursor.execute.side_effect = execute
    connection.commit.side_effect = lambda: events.append("commit")

    WorkbenchHomeRepository().save("alice", expected_revision=0, config=CONFIG)

    assert events == ["insert", "select", "commit"]
