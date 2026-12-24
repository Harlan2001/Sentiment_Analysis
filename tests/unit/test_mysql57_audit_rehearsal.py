from unittest.mock import MagicMock

import pytest

from scripts.mysql57_audit_rehearsal import PRODUCTION_UUIDS, migrate


@pytest.mark.parametrize("db,server", [
    ("Sentiment_analysis", "test-uuid"),
    ("scratch_test", "ea3504ee-fb2d-11f0-8932-fa163e50f24d"),
    ("scratch_test`, DROP TABLE x", "test-uuid"),
])
def test_production_or_unsafe_target_stops_before_queries(monkeypatch, db, server):
    monkeypatch.setenv("MYSQL_TEST_DATABASE", db)
    conn = MagicMock()
    with pytest.raises(ValueError):
        migrate(conn, db, server)
    conn.cursor.assert_not_called()


@pytest.mark.parametrize("identity", [
    ("scratch_test", "wrong", "5.7.44"),
    ("scratch_test", "test-uuid", "8.0.13"),
])
def test_wrong_server_or_version_stops_before_ddl(monkeypatch, identity):
    monkeypatch.setenv("MYSQL_TEST_DATABASE", "scratch_test")
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    cur.fetchone.return_value = identity
    with pytest.raises(ValueError):
        migrate(conn, "scratch_test", "test-uuid")
    assert cur.execute.call_count == 1


def test_one_inplace_ddl_then_definition_verification(monkeypatch):
    monkeypatch.setenv("MYSQL_TEST_DATABASE", "scratch_test")
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    identity = ("scratch_test", "test-uuid", "5.7.44-log")
    cur.fetchone.side_effect = [identity, None, identity, ("json", "YES", None)]
    assert migrate(conn, "scratch_test", "test-uuid") is True
    sql = [c.args[0] for c in cur.execute.call_args_list]
    ddl = [s for s in sql if s.startswith("ALTER ")]
    assert len(ddl) == 1 and "ALGORITHM=INPLACE, LOCK=NONE" in ddl[0]
    assert "SET SESSION lock_wait_timeout=5" in sql
    conn.commit.assert_called_once()


def test_bad_existing_column_never_silently_skips(monkeypatch):
    monkeypatch.setenv("MYSQL_TEST_DATABASE", "scratch_test")
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    cur.fetchone.side_effect = [("scratch_test", "test-uuid", "5.7.44"), ("text", "YES", None)]
    with pytest.raises(ValueError):
        migrate(conn, "scratch_test", "test-uuid")
    conn.commit.assert_not_called()


def test_explicit_test_environment_is_required(monkeypatch):
    monkeypatch.delenv("MYSQL_TEST_DATABASE", raising=False)
    conn = MagicMock()
    with pytest.raises(ValueError, match="environment mismatch"):
        migrate(conn, "scratch_test", "test-uuid")
    conn.cursor.assert_not_called()


@pytest.mark.parametrize("server", sorted(PRODUCTION_UUIDS))
def test_every_known_production_instance_is_blocked(monkeypatch, server):
    monkeypatch.setenv("MYSQL_TEST_DATABASE", "scratch_test")
    conn = MagicMock()
    with pytest.raises(ValueError, match="isolated test server"):
        migrate(conn, "scratch_test", server)
    conn.cursor.assert_not_called()


def test_existing_valid_column_is_idempotent(monkeypatch):
    monkeypatch.setenv("MYSQL_TEST_DATABASE", "scratch_test")
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    cur.fetchone.side_effect = [
        ("scratch_test", "test-uuid", "5.7.44-log"),
        ("json", "YES", None),
    ]
    assert migrate(conn, "scratch_test", "test-uuid") is False
    assert not any(c.args[0].startswith("ALTER ") for c in cur.execute.call_args_list)
    conn.commit.assert_not_called()


def test_ddl_failure_propagates_without_algorithm_fallback(monkeypatch):
    monkeypatch.setenv("MYSQL_TEST_DATABASE", "scratch_test")
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    cur.fetchone.side_effect = [("scratch_test", "test-uuid", "5.7.44-log"), None]

    def execute(sql):
        if sql.startswith("ALTER "):
            raise RuntimeError("DDL rejected")

    cur.execute.side_effect = execute
    with pytest.raises(RuntimeError, match="DDL rejected"):
        migrate(conn, "scratch_test", "test-uuid")
    ddl = [c.args[0] for c in cur.execute.call_args_list if c.args[0].startswith("ALTER ")]
    assert len(ddl) == 1
    assert "ALGORITHM=INPLACE, LOCK=NONE" in ddl[0]
    conn.commit.assert_not_called()
