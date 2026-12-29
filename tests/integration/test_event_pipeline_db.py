"""P2 hourly submission against an explicitly selected *_test database, no external models."""

import json
import re
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.event_analysis.service import run_event_analysis, submit_news_analysis_pipeline
from backend.repositories.event_analysis_repository import EventAnalysisRepository
from backend.task_execution.queue import AITaskQueue, TaskConflictError

pytestmark = pytest.mark.integration


@pytest.fixture
def pipeline(mysql_conn, test_db_name, monkeypatch):
    assert test_db_name.endswith("_test")
    with mysql_conn.cursor() as cursor:
        cursor.execute("SELECT DATABASE()")
        assert cursor.fetchone()[0] == test_db_name
    prefix = "p2-hourly-" + uuid.uuid4().hex
    ids = []

    def forbidden(*args, **kwargs):
        raise AssertionError("integration tests must not call an external model")

    monkeypatch.setattr("backend.common.llm_call.get_llm_client", forbidden)
    monkeypatch.setattr("backend.common.llm_call.get_async_llm_client", forbidden)
    monkeypatch.setattr("backend.task_execution.dispatcher.wake_dispatcher", lambda: None)

    def add_news(published="2026-11-22 00:00:00"):
        uid = uuid.uuid4().hex
        with mysql_conn.cursor() as cursor:
            cursor.execute(
                """INSERT INTO news (source,title,content,pub_time,url,global_uid)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                (prefix, prefix + "政策测试", "明确标记的测试正文", published,
                 "https://unit.invalid/" + uid, uid),
            )
            ids.append(cursor.lastrowid)
        return ids[-1]

    def submit(key="main", **kwargs):
        return submit_news_analysis_pipeline(
            idempotency_key=prefix + key, owner_username="pipeline-tester",
            news_ids=list(ids), end_time="2026-12-25", **kwargs,
        )

    try:
        yield prefix, ids, add_news, submit, EventAnalysisRepository()
    finally:
        # Delete only this fixture's news, event, evidence and task records.
        with mysql_conn.cursor() as cursor:
            cursor.execute("SELECT id FROM research_public_event WHERE canonical_title LIKE %s",
                           (prefix + "%",))
            events = [row[0] for row in cursor.fetchall()]
            cursor.execute("SELECT id FROM research_event_analysis_task WHERE news_id IN ("
                           + ",".join(["%s"] * len(ids or [0])) + ")", ids or [0])
            tasks = [row[0] for row in cursor.fetchall()]
            cursor.execute("DELETE FROM research_event_synthesis_task WHERE news_id IN ("
                           + ",".join(["%s"] * len(ids or [0])) + ")", ids or [0])
            cursor.execute("DELETE FROM research_factor_analysis_task WHERE news_id IN ("
                           + ",".join(["%s"] * len(ids or [0])) + ")", ids or [0])
            run_ids = []
            for task_id in tasks:
                cursor.execute("SELECT id FROM task_runs WHERE task_name=%s",
                               (f"event_analysis:{task_id}",))
                run_ids.extend(row[0] for row in cursor.fetchall())
            cursor.execute("SELECT id FROM task_runs WHERE idempotency_key LIKE %s",
                           ("p2-trigger:" + prefix + "%",))
            run_ids.extend(row[0] for row in cursor.fetchall())
            for run_id in run_ids:
                cursor.execute("DELETE FROM task_events WHERE task_run_id=%s", (run_id,))
            for event in events:
                cursor.execute("DELETE FROM research_event_impact WHERE event_id=%s", (event,))
                cursor.execute("DELETE FROM research_event_evidence_link WHERE event_id=%s", (event,))
            for news_id in ids:
                cursor.execute("DELETE FROM research_event_analysis_task WHERE news_id=%s", (news_id,))
                cursor.execute("DELETE FROM research_evidence_item WHERE source_table='news' AND source_id=%s",
                               (str(news_id),))
                cursor.execute("DELETE FROM news WHERE id=%s", (news_id,))
            for event in events:
                cursor.execute("DELETE FROM research_public_event WHERE id=%s", (event,))
            cursor.execute("DELETE FROM research_event_family WHERE title=%s", (prefix,))
            for run_id in run_ids:
                cursor.execute("DELETE FROM task_runs WHERE id=%s", (run_id,))


def test_unlimited_submission_boundary_and_replay(pipeline, monkeypatch):
    monkeypatch.setenv("PIPELINE_REPLAY_TEST_API_KEY", "test")
    _, ids, add, submit, _ = pipeline
    old = add("2026-11-21 23:59:59")
    for _ in range(105):
        add()
    preview = submit(dry_run=True, batch_size=7)
    assert preview["selected_count"] == 105 and preview["writes"] == 0
    first = submit(batch_size=7)
    assert first["queued_count"] == 105
    assert submit()["replayed"] is True
    assert submit("next")["queued_count"] == 0
    assert old in ids


def test_resume_preserves_request_when_diagnostic_secret_matches(pipeline, monkeypatch):
    monkeypatch.setenv("PIPELINE_REPLAY_TEST_API_KEY", "test")
    _, _, add, submit, repo = pipeline
    add()
    add()
    save = repo.save_submission
    interrupted = False

    def checkpoint(conn, run_id, state, *, status="running"):
        nonlocal interrupted
        save(conn, run_id, state, status=status)
        if not interrupted and status == "running" and state["selected_count"] == 1:
            interrupted = True
            raise RuntimeError("explicit checkpoint interruption")

    monkeypatch.setattr(repo, "save_submission", checkpoint)
    with pytest.raises(RuntimeError, match="checkpoint interruption"):
        submit(repository=repo, batch_size=1)
    resumed = submit(repository=repo, batch_size=1, resume=True)
    assert resumed["selected_count"] == resumed["queued_count"] == 2
    replay = submit(repository=repo)
    assert replay["replayed"] is True and replay["run_id"] == resumed["run_id"]
    with pytest.raises(TaskConflictError, match="不同"):
        submit(repository=repo, mode="force_rerun")


def test_overlapping_triggers_share_one_task_per_news(pipeline, mysql_conn):
    _, ids, add, submit, _ = pipeline
    for _ in range(8):
        add()
    with ThreadPoolExecutor(2) as executor:
        results = list(executor.map(lambda key: submit(key, batch_size=2), ["a", "b"]))
    assert sum(result["queued_count"] for result in results) == 8
    with mysql_conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM research_event_analysis_task WHERE news_id IN ("
                       + ",".join(["%s"] * len(ids)) + ")", ids)
        assert cursor.fetchone()[0] == 8


def test_same_key_lock_and_parameter_conflict(pipeline):
    prefix, _, add, submit, repo = pipeline
    add()
    with repo.pipeline_submission(prefix + "main"):
        with pytest.raises(TaskConflictError):
            submit()
    submit()
    with pytest.raises(TaskConflictError):
        submit(mode="force_rerun")


def test_worker_saves_four_assets_and_failure_preserves_current(pipeline, mysql_conn):
    prefix, _, add, submit, repo = pipeline
    news_id = add()
    submit()
    with mysql_conn.cursor() as cursor:
        cursor.execute("SELECT id FROM research_event_analysis_task WHERE news_id=%s", (news_id,))
        task_id = cursor.fetchone()[0]
    queue = AITaskQueue()
    calls = []
    fail_cgb = False

    def caller(messages, **kwargs):
        stage = kwargs["call_source"]
        calls.append(stage)
        if stage == "event_normalization":
            return json.dumps({
                "canonical_title": prefix, "family_title": prefix, "event_type": "policy",
                "fact_state": "fact", "summary": "测试政策", "event_time": None,
                "event_time_precision": "unknown", "is_material_update": False,
            })
        asset = stage.removeprefix("event_impact_")
        if fail_cgb and asset == "cgb":
            raise ValueError("explicit mocked failure")
        evidence_id = re.search(r"证据：E(\d+)", messages[1]["content"])[1]
        return json.dumps({"impacts": [{
            "instrument_id": tenor,
            "target_metric": "futures_price" if asset == "futures" else
                             "credit_spread" if asset == "credit" else "yield",
            "target_direction": None, "market_effect": None,
            "analysis_state": "insufficient_evidence", "strength": None, "confidence": None,
            "reason": "测试证据不足", "transmission_path": [], "invalidations": [],
            "decomposition": {}, "evidence_refs": ["E" + evidence_id],
        } for tenor in (["2Y", "5Y", "10Y", "30Y"] if asset == "ust" else ["ALL"])]})

    def execute():
        handle = queue.claim("event_analysis", task_id, lease_seconds=600)
        assert handle is not None
        run_event_analysis(task_id, handle.owner_username, lease_token=handle.lease_token,
                           run_id=handle.run_id, llm_caller=caller, strict_coverage=True)

    execute()
    first = repo.list_impacts_by_news_ids([news_id])[news_id]
    assert len(calls) == 5 and len(first) == 7
    old_cgb = next(item["id"] for item in first if item["asset_scope"] == "cgb")
    repo.enqueue_news_task(news_id, "pipeline-tester", "glm", "event-impact-v7", force=True)
    assert len(repo.list_impacts_by_news_ids([news_id])[news_id]) == 7
    fail_cgb = True
    execute()
    current = repo.list_impacts_by_news_ids([news_id])[news_id]
    assert next(item["id"] for item in current if item["asset_scope"] == "cgb") == old_cgb
    assert all(item["analysis_state"] == "insufficient_evidence" for item in current)
