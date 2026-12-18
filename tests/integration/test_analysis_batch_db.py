"""T04: isolated test rows only; never truncate shared tables or call external models."""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from backend.analysis.analyzer_runner import NewsAnalyzerRunner
from backend.analysis.batch_policy import BatchPolicy
from backend.common.db_news import NewsQueries
from backend.repositories.analysis_batch_repository import AnalysisBatchRepository, BatchBusy
from backend.repositories.base import ExecutionLeaseError

pytestmark = pytest.mark.integration


@pytest.fixture
def batch_fixture(mysql_conn, test_db_name, monkeypatch):
    with mysql_conn.cursor() as cur:
        cur.execute("SELECT DATABASE()")
        assert cur.fetchone()[0] == test_db_name and test_db_name.endswith("_test")
    prefix = "t04-" + uuid.uuid4().hex
    ids, extra_runs, calls = [], [], []
    dates = ["2026-09-13 23:59:59", "2026-09-14 00:00:00", "2026-09-15 10:00:00",
             "2026-09-15 10:00:00", "2026-09-16 10:00:00"]
    with mysql_conn.cursor() as cur:
        for date in dates:
            cur.execute("INSERT INTO news (source,title,content,pub_time,url,global_uid) VALUES ('t04-integration','contract fixture','contract fixture',%s,%s,%s)",
                        (date, "https://unit.invalid/" + uuid.uuid4().hex, uuid.uuid4().hex))
            ids.append(cur.lastrowid)
        cur.execute("INSERT INTO analysis (news_id,model,reason) VALUES (%s,'glm','fixture'),(%s,'deepseek','fixture')", (ids[4], ids[3]))

    class Processor:
        def validate_analysis_result(self, result):
            return True
        def process_analysis_result(self, **kwargs):
            return True

    async def analyze(news_id, **kwargs):
        calls.append(news_id)
        await asyncio.sleep(.02)
        return {"direction": "neutral", "horizon": "fixture", "reason": "isolated contract fixture", "factors": []}

    monkeypatch.setattr("backend.analysis.analyzer_runner.analyze_bond_yield_async", analyze)
    monkeypatch.setattr("backend.analysis.analyzer_runner.score_news_ids", lambda _: None)

    def runner():
        instance = NewsAnalyzerRunner(model_name="deepseek")
        instance.result_processor = Processor()
        return instance

    def options(suffix="batch", **kwargs):
        return {"dry_run": False, "idempotency_key": prefix + suffix, "limit": 3,
                "end_time": "2026-09-17 00:00:00", "news_ids": ids,
                "max_cost_cny": "1", "input_cny_per_million": "1", "output_cny_per_million": "1", **kwargs}

    fixture = SimpleNamespace(ids=ids, calls=calls, prefix=prefix, extra_runs=extra_runs,
                              runner=runner, options=options, conn=mysql_conn)
    try:
        yield fixture
    finally:
        with mysql_conn.cursor() as cur:
            cur.execute("SELECT id FROM task_runs WHERE idempotency_key LIKE %s", ("analysis-batch:" + prefix + "%",))
            runs = [row[0] for row in cur.fetchall()] + extra_runs
            for run in runs:
                cur.execute("DELETE FROM task_events WHERE task_run_id=%s", (run,))
                cur.execute("DELETE FROM task_runs WHERE id=%s", (run,))
            for table in ["analysis", "news_importance_score"]:
                cur.execute(f"DELETE FROM {table} WHERE news_id IN ({','.join(['%s'] * len(ids))})", tuple(ids))
            cur.execute(f"DELETE FROM news WHERE id IN ({','.join(['%s'] * len(ids))})", tuple(ids))


def test_current_model_date_floor_and_tie_cursor(batch_fixture):
    f = batch_fixture
    rows = NewsQueries.get_pending_news_by_mode("model_missing", limit=10, start_time="2020-01-01",
        end_time="2026-09-17", news_ids=f.ids, model_name="deepseek")
    assert [r["news_id"] for r in rows] == [f.ids[4], f.ids[2], f.ids[1]]
    from backend.analysis.batch_policy import NewsCursor

    rows = NewsQueries.get_pending_news_by_mode("force_rerun", limit=10, news_ids=f.ids,
        model_name="deepseek", cursor=NewsCursor("2026-09-15 10:00:00", f.ids[3]))
    assert [r["news_id"] for r in rows] == [f.ids[2], f.ids[1]]


@pytest.mark.asyncio
async def test_dry_run_writes_nothing_and_never_calls_model(batch_fixture):
    f = batch_fixture
    def counts():
        with f.conn.cursor() as cur:
            return tuple(cur.execute("SELECT COUNT(*) FROM " + table) and cur.fetchone()[0]
                         for table in ["task_runs", "task_events", "llm_usage_log", "analysis"])
    before = counts()
    result = await f.runner().run(**f.options(dry_run=True, limit=2, batch_size=1))
    assert result["selected_count"] == 2 and result["writes"] == 0
    assert counts() == before and not f.calls


@pytest.mark.asyncio
async def test_concurrent_identical_keys_invoke_each_news_once(batch_fixture):
    f = batch_fixture
    first, second = await asyncio.gather(f.runner().run(**f.options()), f.runner().run(**f.options()))
    assert sorted(f.calls) == sorted([f.ids[4], f.ids[2], f.ids[1]])
    assert any(r.get("accepted") is False for r in [first, second])
    replay = await f.runner().run(**f.options())
    assert replay["replayed"] and len(f.calls) == 3
    with f.conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM task_runs WHERE idempotency_key=%s", ("analysis-batch:" + f.prefix + "batch",))
        assert cur.fetchone()[0] == 1


@pytest.mark.asyncio
async def test_overlapping_different_keys_do_not_duplicate_requests(batch_fixture):
    f = batch_fixture
    results = await asyncio.gather(f.runner().run(**f.options("a")), f.runner().run(**f.options("b")))
    assert len(f.calls) == 3 and len(set(f.calls)) == 3
    paused = next((suffix for suffix, r in zip(["a", "b"], results) if r.get("status") == "paused"), None)
    assert paused is not None
    result = await f.runner().run(**f.options(paused, resume=True))
    assert result["stop_reason"] == "exhausted" and len(f.calls) == 3


@pytest.mark.asyncio
async def test_force_rerun_really_replaces_existing_model_once(batch_fixture):
    f = batch_fixture
    result = await f.runner().run(**f.options(mode="force_rerun", limit=4, batch_size=1))
    assert f.calls == [f.ids[4], f.ids[3], f.ids[2], f.ids[1]]
    assert result["processed_news"] == 4


@pytest.mark.asyncio
async def test_manual_stop_and_restart_keep_counts_and_cursor(batch_fixture):
    f = batch_fixture
    first = f.runner()
    original = first._process_single_news
    async def stop_after_one(*args, **kwargs):
        result = await original(*args, **kwargs)
        first.repository.request_stop(f.prefix + "batch")
        return result
    first._process_single_news = stop_after_one
    partial = await first.run(**f.options(batch_size=10))
    assert partial["stop_reason"] == "manual_stop" and partial["processed_news"] == 1
    result = await f.runner().run(**f.options(batch_size=10, resume=True))
    assert result["processed_news"] == 3 and len(f.calls) == 3


def test_news_lock_is_connection_owned_and_released(batch_fixture):
    repository = AnalysisBatchRepository()
    ready, release = threading.Event(), threading.Event()
    resource = "news:deepseek:" + str(batch_fixture.ids[4])
    def owner():
        with repository.locked(resource):
            ready.set()
            assert release.wait(10)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(owner)
        assert ready.wait(10)
        try:
            with pytest.raises(BatchBusy), repository.locked(resource):
                pass
        finally:
            release.set()
        future.result(timeout=10)
    with repository.locked(resource):
        pass


def make_session(f, repository):
    kwargs = f.options()
    policy = BatchPolicy("deepseek", end_time=kwargs["end_time"], limit=3,
                         news_ids=tuple(f.ids), max_cost_cny="1",
                         input_cny_per_million="1", output_cny_per_million="1")
    return policy, f.prefix + "batch"


def test_recovery_requires_expired_lease_and_no_live_executor(batch_fixture):
    f = batch_fixture
    repository = AnalysisBatchRepository()
    policy, key = make_session(f, repository)
    with repository.locked("batch:" + key) as (conn, name):
        session = repository.open(conn, name, key, policy, resume=False, lease_seconds=120)
        assert not repository.recover(session.run_id)["eligible"]
        with f.conn.cursor() as cur:
            cur.execute("UPDATE task_runs SET payload_json=JSON_SET(payload_json,'$._batch_lease.expires_at',UNIX_TIMESTAMP()-1) WHERE id=%s", (session.run_id,))
        assert not repository.recover(session.run_id, dry_run=False)["eligible"]
    decision = repository.recover(session.run_id, dry_run=False)
    assert decision["recovered"]
    with f.conn.cursor() as cur:
        cur.execute("SELECT status,result_json FROM task_runs WHERE id=%s", (session.run_id,))
        status, checkpoint = cur.fetchone()
        assert status == "failed" and json.loads(checkpoint)["processed_news"] == 0


def test_old_executor_cannot_save_after_token_replacement(batch_fixture):
    f = batch_fixture
    repository = AnalysisBatchRepository()
    policy, key = make_session(f, repository)
    with repository.locked("batch:" + key) as (conn, name):
        session = repository.open(conn, name, key, policy, resume=False, lease_seconds=120)
        with f.conn.cursor() as cur:
            cur.execute("UPDATE task_runs SET payload_json=JSON_SET(payload_json,'$._batch_lease.token','replacement') WHERE id=%s", (session.run_id,))
        with pytest.raises(ExecutionLeaseError):
            repository.save(session, lease_seconds=120)


def test_legacy_running_needs_explicit_executor_evidence_not_just_age(batch_fixture):
    f = batch_fixture
    with f.conn.cursor() as cur:
        cur.execute("INSERT INTO task_runs (task_name,task_type,status,updated_at) VALUES ('analysis_trigger','model_missing','running','2026-07-10')")
        run_id = cur.lastrowid
        f.extra_runs.append(run_id)
    repository = AnalysisBatchRepository()
    assert not repository.recover(run_id, dry_run=False)["eligible"]
    assert repository.recover(run_id, dry_run=False,
                              inactive_evidence="integration fixture: executor intentionally not started")["recovered"]
    with f.conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM task_runs WHERE id=%s", (run_id,))
        assert cur.fetchone()[0] == 1


@pytest.mark.asyncio
async def test_expired_interrupted_checkpoint_does_not_repeat_uncertain_call(batch_fixture):
    f = batch_fixture
    repository = AnalysisBatchRepository()
    policy, key = make_session(f, repository)
    with repository.locked("batch:" + key) as (conn, name):
        session = repository.open(conn, name, key, policy, resume=False, lease_seconds=120)
        session.state.update(inflight={"news_id": f.ids[4], "pub_time": "2026-09-16 10:00:00"},
                             reserved_cost_cny="0.003", requests=1)
        repository.save(session, lease_seconds=120)
        with f.conn.cursor() as cur:
            cur.execute("UPDATE task_runs SET payload_json=JSON_SET(payload_json,'$._batch_lease.expires_at',UNIX_TIMESTAMP()-1) WHERE id=%s", (session.run_id,))
    result = await f.runner().run(**f.options(resume=True))
    assert result["failed_news"] == 1 and result["reserved_cost_cny"] == "0.003"
    assert not f.calls


@pytest.mark.asyncio
async def test_budget_reservation_survives_restart_without_another_request(batch_fixture, monkeypatch):
    from backend.common.llm_budget import current_budget
    from backend.config.config import get_analysis_model_info

    f = batch_fixture
    requests = []
    provider = get_analysis_model_info("deepseek")["provider_model"]

    async def analyze(news_id, **kwargs):
        current_budget.get().before_request({"model": provider, "messages": [], "max_tokens": 2000})
        requests.append(news_id)
        return {"direction": "neutral", "horizon": "fixture", "reason": "fixture", "factors": []}

    monkeypatch.setattr("backend.analysis.analyzer_runner.analyze_bond_yield_async", analyze)
    first = await f.runner().run(**f.options(max_cost_cny="0.004", batch_size=1))
    # A guard stop must remain paused, and no second network attempt was made.
    assert len(requests) == 1
    second = await f.runner().run(**f.options(max_cost_cny="0.004", batch_size=1, resume=True))
    assert first["stop_reason"] == second["stop_reason"] == "cost_limit"
    assert first["processed_news"] == second["processed_news"] == 1
    assert len(requests) == 1
    row = AnalysisBatchRepository().read_job(f.prefix + "batch")
    assert row["status"] == "paused"
    assert json.loads(row["result_json"])["requests"] == 1
