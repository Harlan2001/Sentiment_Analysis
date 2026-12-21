"""Owned development_test fixtures; never truncate shared regression evidence."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from uuid import uuid4

import pytest

from backend.common.database import get_repo_connection
from backend.common.task_logging import add_task_event, finish_task_run, start_task_run
from backend.repositories.base import ExecutionLeaseError
from backend.repositories.news_summary_repository import DailyNewsSummaryRepository
from backend.repositories.portfolio_research_repository import PortfolioResearchRepository
from backend.task_execution.dispatcher import AITaskDispatcher
from backend.task_execution.queue import AITaskQueue

pytestmark = pytest.mark.integration


def test_portfolio_contract_is_safe_in_readonly_transaction(mysql_conn, test_db_name, monkeypatch):
    assert test_db_name.endswith("_test")
    portfolio_id, owner = str(uuid4()), "development_test_p8_readonly"
    with mysql_conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO research_portfolios (id,owner_username,name,size_amount,as_of_date,status,version) VALUES (%s,%s,%s,0,%s,%s,1)",
            (portfolio_id, owner, "development_test readonly", "2026-12-11", "active"),
        )

    @contextmanager
    def readonly():
        with get_repo_connection() as conn:
            conn.rollback()
            with conn.cursor() as cursor:
                cursor.execute("SET SESSION TRANSACTION READ ONLY")
            try:
                yield conn
            finally:
                conn.rollback()
                with conn.cursor() as cursor:
                    cursor.execute("SET SESSION TRANSACTION READ WRITE")

    repository = PortfolioResearchRepository()
    monkeypatch.setattr(repository, "_connection", readonly)
    try:
        assert repository.get_contract(owner, portfolio_id)["portfolio"]["id"] == portfolio_id
    finally:
        with mysql_conn.cursor() as cursor:
            cursor.execute(
                "DELETE FROM research_portfolios WHERE id=%s AND owner_username=%s",
                (portfolio_id, owner),
            )
        mysql_conn.commit()


@pytest.fixture
def owned_tasks(mysql_conn, test_db_name):
    owner = "development_test_p8_" + uuid4().hex[:12]
    ids = []
    with mysql_conn.cursor() as cursor:
        cursor.execute("SELECT DATABASE()")
        assert cursor.fetchone()[0] == test_db_name and test_db_name.endswith("_test")
    try:
        for status in ["pending", "running", "pending", "pending"]:
            with mysql_conn.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO daily_news_summary_tasks "
                    "(owner_username,start_date,end_date,status) VALUES (%s,%s,%s,%s)",
                    (owner, "2026-12-11", "2026-12-11", status),
                )
                ids.append(cursor.lastrowid)
        yield owner, ids
    finally:
        with mysql_conn.cursor() as cursor:
            runs = []
            for task in ids:
                cursor.execute(
                    "SELECT id FROM task_runs WHERE task_type=%s AND task_name=%s",
                    ("ai_task", f"daily_news:{task}"),
                )
                runs.extend(r[0] for r in cursor.fetchall())
            for run in runs:
                cursor.execute("DELETE FROM task_events WHERE task_run_id=%s", (run,))
                cursor.execute("DELETE FROM task_runs WHERE id=%s", (run,))
            for task in ids:
                cursor.execute(
                    "DELETE FROM daily_news_summary_tasks WHERE id=%s AND owner_username=%s",
                    (task, owner),
                )
        mysql_conn.commit()


def test_expired_lease_recovery_concurrency_and_stale_completion(owned_tasks, mysql_conn):
    owner, ids = owned_tasks
    queue = AITaskQueue()
    with ThreadPoolExecutor(max_workers=4) as pool:
        handles = list(
            pool.map(lambda _: queue.claim("daily_news", ids[0], lease_seconds=120), range(4))
        )
    won = [h for h in handles if h]
    assert len(won) == 1
    live = queue.claim("daily_news", ids[2], lease_seconds=120)
    assert live and queue.heartbeat(live, lease_seconds=120)
    with mysql_conn.cursor() as cursor:
        cursor.execute(
            "UPDATE daily_news_summary_tasks SET lease_expires_at=DATE_SUB(NOW(6),INTERVAL 1 SECOND) WHERE id=%s",
            (ids[0],),
        )
    assert not queue.heartbeat(won[0], lease_seconds=120)
    assert not queue.fail(won[0], "late worker")
    with pytest.raises(ExecutionLeaseError):
        DailyNewsSummaryRepository().complete_task(
            owner,
            ids[0],
            status="completed",
            news_count=0,
            source_stats={},
            summary="development_test stale",
            references=[],
            lease_token=won[0].lease_token,
            run_id=won[0].run_id,
        )
    assert queue.recover_interrupted(only={"daily_news": ids}) == 1
    assert queue.recover_interrupted(only={"daily_news": ids}) == 0
    with mysql_conn.cursor() as cursor:
        cursor.execute(
            "SELECT status FROM daily_news_summary_tasks WHERE id IN (%s,%s,%s,%s) ORDER BY id", ids
        )
        assert [r[0] for r in cursor.fetchall()] == ["failed", "running", "running", "pending"]
    assert queue.fail(live, "development_test cleanup")


@pytest.mark.asyncio
async def test_dispatcher_start_recovers_only_scoped_expired_lease(owned_tasks, mysql_conn):
    _, ids = owned_tasks

    class OwnedRecoveryQueue(AITaskQueue):
        def recover_interrupted(self):
            return super().recover_interrupted(only={"daily_news": ids})

        def list_queued(self, **kwargs):
            # Never dispatch existing or synthetic business work in recovery validation.
            return []

    queue = OwnedRecoveryQueue()
    expired = queue.claim("daily_news", ids[0], lease_seconds=120)
    live = queue.claim("daily_news", ids[2], lease_seconds=120)
    assert expired and live
    with mysql_conn.cursor() as cursor:
        cursor.execute(
            "UPDATE daily_news_summary_tasks SET lease_expires_at=DATE_SUB(NOW(6),INTERVAL 1 SECOND) WHERE id=%s",
            (ids[0],),
        )
    dispatcher = AITaskDispatcher(queue=queue, max_workers=1, poll_seconds=60)
    try:
        await dispatcher.start()
        with mysql_conn.cursor() as cursor:
            cursor.execute(
                "SELECT status FROM daily_news_summary_tasks WHERE id IN (%s,%s,%s,%s) ORDER BY id",
                ids,
            )
            assert [r[0] for r in cursor.fetchall()] == ["failed", "running", "running", "pending"]
        assert dispatcher.active_count == 0
        assert queue.heartbeat(live, lease_seconds=120)
    finally:
        await dispatcher.stop()
        queue.fail(live, "development_test cleanup")


def test_task_diagnostics_redact_persisted_business_and_secrets(test_db_name):
    assert test_db_name.endswith("_test")
    run = None
    with get_repo_connection() as conn:
        try:
            run = start_task_run(
                conn,
                "development_test_p8_redaction",
                "development_test",
                payload={"prompt": "p8-canary", "count": 7},
            )
            add_task_event(
                conn,
                run,
                "failed",
                "token=p8-canary",
                payload={"positions": [{"client": "p8-canary"}]},
            )
            finish_task_run(
                conn,
                run,
                "failed",
                result={"body": "p8-canary", "tokens": 9},
                error_message="password=p8-canary",
            )
            conn.commit()
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT payload_json,result_json,error_message FROM task_runs WHERE id=%s",
                    (run,),
                )
                row = cursor.fetchone()
                assert "p8-canary" not in json.dumps(row)
                assert json.loads(row["payload_json"])["count"] == 7
                cursor.execute(
                    "SELECT message,payload_json FROM task_events WHERE task_run_id=%s", (run,)
                )
                assert "p8-canary" not in json.dumps(cursor.fetchall())
        finally:
            if run:
                with conn.cursor() as cursor:
                    cursor.execute("DELETE FROM task_events WHERE task_run_id=%s", (run,))
                    cursor.execute("DELETE FROM task_runs WHERE id=%s", (run,))
                conn.commit()
