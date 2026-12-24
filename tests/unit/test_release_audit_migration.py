from unittest.mock import MagicMock

import pytest

from scripts.release_audit_migration import DDL, migrate


def connection(rows):
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value.fetchone.side_effect = rows
    return conn


def test_requires_explicit_test_target_before_any_query(monkeypatch):
    monkeypatch.setenv("MYSQL_TEST_DATABASE", "own_test")
    conn = connection([])
    for name in ("Sentiment_analysis", "other_test", "own_test`;DROP DATABASE x"):
        with pytest.raises(ValueError):
            migrate(conn, name, "uuid")
    conn.cursor.assert_not_called()


def test_wrong_server_stops_before_schema_query(monkeypatch):
    monkeypatch.setenv("MYSQL_TEST_DATABASE", "own_test")
    conn = connection([("own_test", "wrong")])
    with pytest.raises(ValueError, match="identity"):
        migrate(conn, "own_test", "expected")
    assert conn.cursor.return_value.__enter__.return_value.execute.call_count == 1


@pytest.mark.parametrize("column", [("text", "YES", None), ("json", "NO", None),
                                        ("json", "YES", "{}")])
def test_same_name_wrong_definition_must_not_skip(monkeypatch, column):
    monkeypatch.setenv("MYSQL_TEST_DATABASE", "own_test")
    conn = connection([("own_test", "uuid"), column])
    with pytest.raises(ValueError, match="incompatible"):
        migrate(conn, "own_test", "uuid")
    conn.commit.assert_not_called()


def test_apply_then_verify_then_idempotent_skip(monkeypatch):
    monkeypatch.setenv("MYSQL_TEST_DATABASE", "own_test")
    conn = connection([("own_test", "uuid"), None, ("own_test", "uuid"),
                       ("json", "YES", None)])
    assert migrate(conn, "own_test", "uuid") is True
    sql = [c.args[0] for c in conn.cursor.return_value.__enter__.return_value.execute.call_args_list]
    assert sql.count(DDL) == 1
    assert "ALGORITHM=INSTANT" in DDL
    assert "SET SESSION lock_wait_timeout=5" in sql
    conn.commit.assert_called_once()
    conn = connection([("own_test", "uuid"), ("json", "YES", None)])
    assert migrate(conn, "own_test", "uuid") is False
    conn.commit.assert_not_called()
