"""连接池只重试取连接，事务由调用方负责。"""

from unittest.mock import MagicMock, Mock, call

import pymysql
import pytest

from backend.common import database
from backend.config.config import MYSQL_CONFIG


def test_shutdown_releases_both_pools_once(monkeypatch):
    main, repo = Mock(), Mock()
    monkeypatch.setattr(database, "_db_pool", main)
    monkeypatch.setattr(database, "_repo_pool", repo)
    database.close_database()
    database.close_database()
    assert database._db_pool is None and database._repo_pool is None
    main.close.assert_called_once_with()
    repo.close.assert_called_once_with()


def test_mysql_pools_keep_their_transaction_behavior(monkeypatch):
    pool = Mock()
    monkeypatch.setattr(database, "PooledDB", pool)
    for attr in ("_db_pool", "_repo_pool"):
        monkeypatch.setattr(database, attr, None)

    assert "autocommit" not in MYSQL_CONFIG
    config = database.DatabaseConfig(**MYSQL_CONFIG)
    database.init_database(config)
    main, repository = pool.call_args_list
    assert main.kwargs["charset"] == repository.kwargs["charset"] == "utf8mb4"
    assert "autocommit" not in main.kwargs
    assert repository.kwargs["autocommit"] is False


def test_failed_pool_replacement_keeps_working_connections(monkeypatch):
    old_main, old_repo, new_main = Mock(), Mock(), Mock()
    monkeypatch.setattr(database, "_db_pool", old_main)
    monkeypatch.setattr(database, "_repo_pool", old_repo)
    factory = Mock(side_effect=[new_main, RuntimeError("仓储池初始化失败")])
    monkeypatch.setattr(database, "PooledDB", factory)

    with pytest.raises(RuntimeError, match="仓储池初始化失败"):
        database.init_database(database.DatabaseConfig(**MYSQL_CONFIG))
    new_main.close.assert_called_once()
    assert database._db_pool is old_main and database._repo_pool is old_repo
    old_main.close.assert_not_called()
    old_repo.close.assert_not_called()


@pytest.mark.parametrize("repository", [True, False])
def test_only_connection_acquisition_is_retried(monkeypatch, repository):
    main, repo, conn, sleep = Mock(), Mock(), Mock(), Mock()
    monkeypatch.setattr(database, "_db_pool", main)
    monkeypatch.setattr(database, "_repo_pool", repo)
    monkeypatch.setattr(database.time, "sleep", sleep)
    pool = repo if repository else main
    pool.connection.side_effect = [pymysql.OperationalError("暂不可用"), conn]
    acquire = database.get_repo_connection if repository else database.get_db_connection

    with pytest.raises(pymysql.InterfaceError, match="事务中断"):
        with acquire() as borrowed:
            assert borrowed is conn
            raise pymysql.InterfaceError("事务中断")
    assert pool.connection.call_count == 2
    sleep.assert_called_once_with(0.5)
    conn.close.assert_called_once()


def test_no_sleep_after_last_attempt(monkeypatch):
    pool, sleep = Mock(), Mock()
    monkeypatch.setattr(database, "_db_pool", pool)
    monkeypatch.setattr(database.time, "sleep", sleep)
    pool.connection.side_effect = pymysql.OperationalError("连接失败")
    with pytest.raises(pymysql.OperationalError):
        with database.get_db_connection():
            pytest.fail("数据库不可用时不能进入事务")
    assert pool.connection.call_count == 3
    assert sleep.call_args_list == [call(0.5), call(1.0)]


def test_pool_replacement_closes_both_previous_pools(monkeypatch):
    main, repo, old_main, old_repo = Mock(), Mock(), Mock(), Mock()
    monkeypatch.setattr(database, "_db_pool", old_main)
    monkeypatch.setattr(database, "_repo_pool", old_repo)
    monkeypatch.setattr(database, "PooledDB", Mock(side_effect=[main, repo]))
    database.init_database(database.DatabaseConfig(**MYSQL_CONFIG))
    assert database._db_pool is main and database._repo_pool is repo
    old_main.close.assert_called_once()
    old_repo.close.assert_called_once()


def test_sql_helpers_commit_writes_only_and_preserve_arguments(monkeypatch):
    conn = MagicMock()
    pool = Mock()
    pool.connection.return_value = conn
    monkeypatch.setattr(database, "_db_pool", pool)
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (1,)
    cursor.fetchall.return_value = [(1,), (2,)]
    assert database.execute_query("SELECT 1", one=True) == (1,)
    assert database.execute_query("SELECT id FROM news") == [(1,), (2,)]
    conn.commit.assert_not_called()
    cursor.execute.return_value = 1
    cursor.executemany.return_value = 2
    statement = "UPDATE news SET title=%s WHERE id=%s"
    params = [("甲", 1), ("乙", 2)]
    assert database.execute_update(statement, params[0]) == 1
    cursor.execute.assert_called_with(statement, params[0])
    assert database.execute_batch(statement, params) == 2
    cursor.executemany.assert_called_once_with(statement, params)
    assert conn.commit.call_count == 2
    assert conn.close.call_count == 4
