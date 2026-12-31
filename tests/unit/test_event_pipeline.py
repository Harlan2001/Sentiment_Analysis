"""Automatic P2 submission: real orchestration, mocked persistence and model boundary."""

import json
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from starlette.requests import Request

from backend.common.datetime_util import local_datetime
from backend.event_analysis import service
from backend.event_analysis.policy import NEWS_START, news_eligible
from backend.repositories.base import ExecutionLeaseError
from backend.repositories.event_analysis_repository import EventAnalysisRepository
from backend.task_execution.dispatcher import AITaskDispatcher
from backend.task_execution.queue import TaskConflictError, TaskHandle


def news(news_id=1, published="2026-11-22T00:00:00", **changes):
    return {"id": news_id, "news_id": news_id, "pub_time": published,
            "title": "央行政策", "content": "测试新闻正文", **changes}


class MemoryRepository:
    def __init__(self, rows):
        self.rows = {row["id"]: row for row in rows}
        self.tasks = {}
        self.jobs = {}
        self.markers = set()
        self.active = set()
        self.writes = 0
        self.crash_at = None

    def pipeline_news(self, policy, cursor, size):
        def eligible(row):
            return (
                policy["start_time"] <= row["pub_time"] <= policy["end_time"]
                and (policy["news_ids"] is None or row["id"] in policy["news_ids"])
                and (cursor is None or (row["pub_time"], row["id"]) <
                     (cursor["pub_time"], cursor["news_id"]))
            )
        rows = sorted(filter(eligible, self.rows.values()),
                      key=lambda row: (row["pub_time"], row["id"]), reverse=True)
        return [{**row, "status": self.tasks.get(row["id"], {}).get("status")}
                for row in rows[:size]]

    def get_news(self, news_id):
        return self.rows.get(news_id)

    def submit_factors_for_news(self, news_id, *, dry_run=False):
        return {"enqueued": False, "would_enqueue": False}

    def enqueue_news_task(self, news_id, owner, model, prompt, *, force=False,
                          submission_run_id=None):
        if self.crash_at == news_id:
            self.crash_at = None
            raise RuntimeError("simulated database interruption")
        task = self.tasks.get(news_id)
        marker = (submission_run_id, news_id)
        if marker in self.markers or (task and (not force or task["status"] == "analyzing")):
            return {**task, "enqueued": False}
        task = {"id": news_id, "status": "queued", "owner_username": owner,
                "requested_model": model, "prompt_version": prompt}
        self.tasks[news_id] = task
        self.markers.add(marker)
        self.writes += 1
        return {**task, "enqueued": True}

    @contextmanager
    def pipeline_submission(self, key):
        if key in self.active:
            raise TaskConflictError("active submitter")
        self.active.add(key)
        try:
            yield None, self.jobs.get(key)
        finally:
            self.active.remove(key)

    def start_submission(self, conn, key, policy):
        run_id = len(self.jobs) + 1
        self.jobs[key] = {"id": run_id, "payload_json": deepcopy(policy),
                          "result_json": None, "status": "running"}
        self.writes += 1
        return run_id

    def save_submission(self, conn, run_id, state, *, status="running"):
        job = next(job for job in self.jobs.values() if job["id"] == run_id)
        job.update(result_json=deepcopy(state), status=status)
        self.writes += 1


@pytest.fixture(autouse=True)
def no_external_calls(monkeypatch):
    monkeypatch.setattr("backend.task_execution.dispatcher.wake_dispatcher", lambda: None)
    monkeypatch.setattr(service, "local_now", lambda: datetime(2026, 12, 25))


def submit(repo, **changes):
    return service.submit_news_analysis_pipeline(
        repository=repo, idempotency_key="spider", owner_username="internal-service", **changes,
    )


def test_hourly_completed_synthesis_backfills_only_scores_on_every_page(monkeypatch):
    from backend.recommend import scoring

    repo = MemoryRepository([news(i) for i in range(1, 104)])
    repo.tasks = {i: {"id": i, "status": "completed"} for i in repo.rows}
    repo.submit_factors_for_news = Mock(side_effect=lambda nid, **kwargs: {
        "enqueued": False, "synthesis": {"id": nid, "status": "completed", "enqueued": False},
    })
    score = Mock(return_value={"written": 0, "unchanged": 0, "pending": 0, "failed": 0, "eligible": 1})
    monkeypatch.setattr(scoring, "score_completed_synthesis", score)
    result = submit(repo, dry_run=True, batch_size=13)
    assert result["score_eligible"] == 103 and result["queued_count"] == result["p3_queued_count"] == 0
    assert score.call_count == 103 and all(c.kwargs["dry_run"] for c in score.call_args_list)
    score.reset_mock()
    result = submit(repo, batch_size=17)
    assert result["score_eligible"] == 103 and score.call_count == 103
    assert not any(c.kwargs["dry_run"] for c in score.call_args_list)
    submit(repo)
    assert score.call_count == 103  # Identical trigger replay does not write scores again.


def test_no_total_limit_and_all_equal_time_rows_are_paged():
    repo = MemoryRepository([news(i) for i in range(1, 10038)])
    result = submit(repo, batch_size=73)
    assert result["queued_count"] == result["selected_count"] == 10037
    assert len(repo.tasks) == 10037
    writes = repo.writes
    assert submit(repo)["replayed"] is True
    assert repo.writes == writes


def test_existing_p2_backfills_all_p3_pages_without_new_p2_calls():
    repo = MemoryRepository([news(i) for i in range(1, 202)])
    repo.tasks = {i: {"status": "completed"} for i in repo.rows}
    repo.submit_factors_for_news = Mock(side_effect=lambda news_id, dry_run=False: {
        "enqueued": not dry_run, "would_enqueue": dry_run,
    })
    preview = submit(repo, dry_run=True, batch_size=13)
    assert preview["p3_eligible_count"] == 201 and repo.writes == 0
    result = submit(repo, batch_size=17)
    assert result["queued_count"] == 0 and result["p3_queued_count"] == 201
    assert all(task["status"] == "completed" for task in repo.tasks.values())


def test_synthesis_backfill_counts_all_pages_and_force_waits_for_new_p2():
    repo = MemoryRepository([news(i) for i in range(1, 102)])
    repo.tasks = {i: {"id": i, "status": "completed"} for i in repo.rows}
    repo.submit_factors_for_news = Mock(side_effect=lambda news_id, dry_run=False: {
        "enqueued": False, "synthesis": {"enqueued": not dry_run, "would_enqueue": dry_run},
    })
    preview = submit(repo, dry_run=True, batch_size=11)
    assert preview["synthesis_eligible_count"] == 101 and repo.writes == 0
    result = submit(repo, batch_size=13)
    assert result["synthesis_queued_count"] == 101
    assert result["queued_count"] == result["p3_queued_count"] == 0
    repo.submit_factors_for_news.reset_mock()
    forced = service.submit_news_analysis_pipeline(
        repository=repo, idempotency_key="force", owner_username="internal-service", mode="force_rerun",
    )
    assert forced["queued_count"] == 101 and forced["synthesis_queued_count"] == 0
    repo.submit_factors_for_news.assert_not_called()


def test_preview_is_read_only_and_only_marks_missing_tasks():
    repo = MemoryRepository([news(1), news(2), news(3, content=" ")])
    repo.tasks[2] = {"status": "completed"}
    result = submit(repo, dry_run=True, batch_size=1)
    assert result["selected_count"] == 3
    assert result["eligible_count"] == 1
    assert repo.writes == 0 and not repo.jobs


def test_cutoff_ids_late_arrivals_and_empty_list():
    repo = MemoryRepository([news(1, "2026-11-21T23:59:59"), news(2)])
    assert submit(repo, news_ids=[])["selected_count"] == 0
    repo.jobs.clear()
    assert submit(repo, start_time="2020-01-01", news_ids=[1, 2])["queued_count"] == 1
    repo.rows[3] = news(3, "2026-11-23T00:00:00")
    result = service.submit_news_analysis_pipeline(
        repository=repo, idempotency_key="next-trigger", owner_username="internal-service",
    )
    assert result["queued_count"] == 1 and 3 in repo.tasks
    assert 1 not in repo.tasks


def test_resume_freezes_window_and_does_not_repeat_submitted_news():
    repo = MemoryRepository([news(i) for i in range(1, 5)])
    repo.crash_at = 2
    with pytest.raises(RuntimeError, match="interruption"):
        submit(repo, batch_size=1)
    assert set(repo.tasks) == {3, 4}
    with pytest.raises(TaskConflictError, match="resume"):
        submit(repo)
    result = submit(repo, resume=True)
    assert result["queued_count"] == 4
    assert repo.jobs["spider"]["payload_json"]["end_time"] == "2026-12-25T00:00:00"


def test_key_mismatch_busy_and_missing_resume():
    repo = MemoryRepository([news()])
    submit(repo)
    with pytest.raises(TaskConflictError, match="不同"):
        submit(repo, mode="force_rerun")
    repo.jobs.clear()
    with pytest.raises(ValueError, match="不存在"):
        submit(repo, resume=True)
    repo.active.add("spider")
    with pytest.raises(TaskConflictError):
        submit(repo)


@pytest.mark.parametrize("options", [
    {"mode": "bad"}, {"batch_size": 0}, {"model_name": "unknown"},
    {"end_time": "2026-11-21"},
])
def test_invalid_request_has_no_writes(options):
    repo = MemoryRepository([news()])
    with pytest.raises(ValueError):
        submit(repo, **options)
    assert repo.writes == 0


@pytest.mark.parametrize("status", ["queued", "analyzing", "completed", "failed", "skipped"])
def test_normal_trigger_skips_all_existing_terminal_and_active_tasks(status):
    repo = MemoryRepository([news()])
    repo.tasks[1] = {"id": 1, "status": status, "requested_model": "glm"}
    assert submit(repo)["queued_count"] == 0
    assert repo.tasks[1]["status"] == status


def test_force_resume_marker_prevents_reanalysis_after_missing_checkpoint():
    repo = MemoryRepository([news()])
    submit(repo, mode="force_rerun")
    repo.tasks[1]["status"] = "completed"
    repo.jobs["spider"].update(status="paused", result_json=None)
    assert submit(repo, mode="force_rerun", resume=True)["queued_count"] == 0
    assert repo.tasks[1]["status"] == "completed"


def test_date_normalization_and_single_news_rejection():
    assert local_datetime("2026-11-21T16:00:00Z") == NEWS_START
    assert news_eligible(news())
    repo = MemoryRepository([news(1, "2026-11-21T23:59:59")])
    assert service.enqueue_news_analysis(1, "admin", repository=repo)["status"] == "skipped"
    with pytest.raises(LookupError):
        service.enqueue_news_analysis(2, "admin", repository=repo)
    assert repo.writes == 0


def test_enqueue_requires_registered_model_and_nonempty_body():
    repo = MemoryRepository([news()])
    with pytest.raises(ValueError, match="登记模型"):
        service.enqueue_news_analysis(1, "admin", model_name="missing", repository=repo)
    repo.rows[1]["content"] = " "
    assert service.enqueue_news_analysis(1, "admin", repository=repo)["status"] == "skipped"


def test_queued_old_news_never_calls_the_model():
    repo = SimpleNamespace(
        get_task=lambda _: {"news_id": 1, "owner_username": "admin"},
        get_news=lambda _: news(1, "2026-11-21T23:59:59"), skip_task=Mock(),
    )
    caller = Mock(side_effect=AssertionError("model must not run"))
    service.run_event_analysis(1, "admin", lease_token="lease", run_id=3,
                               repository=repo, llm_caller=caller)
    assert caller.call_count == 0
    repo.skip_task.assert_called_once()


def test_dispatcher_uses_strict_p2_coverage(monkeypatch):
    run = Mock()
    monkeypatch.setattr(service, "run_event_analysis", run)
    dispatcher = AITaskDispatcher(queue=SimpleNamespace(update_stage=Mock()))
    dispatcher._execute_sync_work(TaskHandle("event_analysis", "1", "admin", "lease", 4))
    assert run.call_args.kwargs["strict_coverage"] is True
    dispatcher._executor.shutdown()


class Cursor:
    def __init__(self, *, task_status="draft", valid_assets=(), update_count=1, acquired=True):
        self.calls = []
        self.task_status = task_status
        self.valid_assets = valid_assets
        self.update_count = update_count
        self.acquired = acquired
        self.lastrowid = 19
        self.result = None
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def execute(self, sql, params=()):
        sql = " ".join(sql.split())
        self.calls.append((sql, params))
        self.result, self.rows = None, []
        if sql.startswith("SELECT * FROM research_event_analysis_task"):
            self.result = {"id": 1, "status": self.task_status,
                           "owner_username": "original", "requested_model": "glm"}
        elif sql.startswith("SELECT DISTINCT asset_scope"):
            self.rows = [{"asset_scope": asset} for asset in self.valid_assets]
        elif sql.startswith("SELECT DATABASE"):
            self.result = {"db": "unit_test"}
        elif sql.startswith("SELECT GET_LOCK"):
            self.result = {"acquired": int(self.acquired)}
        if sql.startswith("UPDATE research_event_analysis_task") and "lease_token=%s" in sql:
            return self.update_count
        return 1

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.rows


class Connection:
    def __init__(self, cursor):
        self.query = cursor
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return self.query

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class SQLRepository(EventAnalysisRepository):
    def __init__(self, cursor):
        self.connection = Connection(cursor)

    @contextmanager
    def _connection(self):
        try:
            yield self.connection
        except BaseException:
            self.connection.rollback()
            raise


def test_transactional_enqueue_reuses_queue_and_keeps_active_parameters():
    active = SQLRepository(Cursor(task_status="analyzing"))
    task = active.enqueue_news_task(1, "new-owner", "deepseek", "new-prompt")
    assert task["requested_model"] == "glm" and not task["enqueued"]
    assert not any(sql.startswith("UPDATE") for sql, _ in active.connection.query.calls)
    fresh = SQLRepository(Cursor())
    assert fresh.enqueue_news_task(1, "owner", "glm", "p2", submission_run_id=8)["enqueued"]
    assert fresh.connection.commits == 1
    assert any("p2_submitted" in str(params) for _, params in fresh.connection.query.calls)


def test_candidate_sql_has_date_boundary_id_cursor_and_no_old_analysis_dependency():
    repo = SQLRepository(Cursor())
    policy = {"news_ids": [2, 3], "start_time": "2020-01-01", "end_time": "2026-12-25"}
    repo.pipeline_news(policy, {"pub_time": "2026-12-01", "news_id": 9}, 20)
    sql, params = repo.connection.query.calls[-1]
    assert params[0] == NEWS_START and params[-1] == 20
    assert "n.id<%s" in sql and "n.id IN (%s,%s)" in sql
    assert "FROM analysis" not in sql
    policy["news_ids"] = []
    before = len(repo.connection.query.calls)
    assert repo.pipeline_news(policy, None, 20) == []
    assert len(repo.connection.query.calls) == before


def impact(asset, state):
    return {"asset_scope": asset, "instrument_id": "ALL", "target_metric": "yield",
            "analysis_state": state, "prompt_version": "v1"}


def complete(repo, impacts):
    repo.complete_task(1, event_id=2, impacts=impacts, model_name="glm", provider_model="unit",
                       data_cutoff_at=datetime(2026, 12, 25), lease_token="lease", run_id=3)


def test_failed_asset_keeps_current_and_logs_failure():
    cursor = Cursor(valid_assets=["cgb"])
    repo = SQLRepository(cursor)
    complete(repo, [impact("cgb", "analysis_failed"), impact("ust", "insufficient_evidence")])
    impact_updates = [(sql, params) for sql, params in cursor.calls
                      if sql.startswith("UPDATE research_event_impact")]
    assert len(impact_updates) == 1 and impact_updates[0][1][1] == "ust"
    inserts = [params for sql, params in cursor.calls if sql.startswith("INSERT INTO research_event_impact")]
    assert len(inserts) == 1 and inserts[0][1] == "ust"
    assert any("asset_failures" in str(params) for _, params in cursor.calls)


def test_failure_same_version_never_overwrites_valid_fields_and_stale_lease_rolls_back():
    repo = SQLRepository(Cursor())
    complete(repo, [impact("cgb", "analysis_failed")])
    sql = next(sql for sql, _ in repo.connection.query.calls
               if sql.startswith("INSERT INTO research_event_impact"))
    assert "ON DUPLICATE KEY UPDATE is_current=IF" in sql
    assert "target_direction=VALUES" not in sql
    stale = SQLRepository(Cursor(update_count=0))
    with pytest.raises(ExecutionLeaseError):
        complete(stale, [impact("cgb", "impact_identified")])
    assert stale.connection.commits == 0 and stale.connection.rollbacks


def test_submission_repository_lock_progress_and_skip_lease():
    repo = SQLRepository(Cursor())
    with repo.pipeline_submission("spider") as (conn, previous):
        assert previous is None
        run_id = repo.start_submission(conn, "spider", {"mode": "model_missing"})
        repo.save_submission(conn, run_id, {"selected_count": 2}, status="completed")
    assert any("RELEASE_LOCK" in sql for sql, _ in repo.connection.query.calls)
    with pytest.raises(TaskConflictError):
        with SQLRepository(Cursor(acquired=False)).pipeline_submission("busy"):
            pytest.fail("busy lock entered")
    repo.skip_task(1, "lease", 3, "before cutoff")
    with pytest.raises(ExecutionLeaseError):
        SQLRepository(Cursor(update_count=0)).skip_task(1, "lease", 3, "old")


@pytest.mark.parametrize("log_secret", ["test", "model_missing", "2026-11-22"])
def test_submission_keeps_exact_replay_policy_when_a_log_secret_matches(log_secret, monkeypatch):
    from backend.common.redaction import redact_for_log

    monkeypatch.setenv("PIPELINE_REPLAY_TEST_API_KEY", log_secret)
    requested = {
        "owner_username": "pipeline-tester", "model_name": "glm", "mode": "model_missing",
        "news_ids": list(range(1, 107)), "start_time": "2026-11-22T00:00:00", "end_time": None,
    }
    policy = {**requested, "end_time": "2026-12-25T00:00:00", "request": requested}
    assert redact_for_log(policy) != policy  # Diagnostic output should still redact matches.
    repo = SQLRepository(Cursor())
    run_id = repo.start_submission(repo.connection, "spider", policy)
    payload = next(params[-1] for sql, params in repo.connection.query.calls
                   if sql.startswith("INSERT INTO task_runs"))
    assert json.loads(payload) == policy
    assert run_id == 19 and repo.connection.commits == 1


def test_read_current_results_during_retry():
    repo = SQLRepository(Cursor())
    assert repo.list_impacts_by_news_ids([]) == {}
    assert repo.list_impacts_by_news_ids([1]) == {}
    sql = repo.connection.query.calls[-1][0]
    assert "t.status='completed'" not in sql
    assert "i.model_name=t.requested_model" in sql


def test_old_poller_and_its_controls_are_disabled():
    """停用提示仍需管理员权限，暂停和恢复都不能操作新队列。"""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.routers.news_auto import admin_check, router

    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get(f"{router.prefix}/status").status_code == 403
        for action in ("pause", "resume"):
            assert client.post(f"{router.prefix}/{action}").status_code == 403

        app.dependency_overrides[admin_check] = lambda: True
        status = client.get(f"{router.prefix}/status").json()
        assert status["enabled"] is False
        assert "此处不控制" in status["next_step"]
        for action in ("pause", "resume"):
            assert client.post(f"{router.prefix}/{action}").status_code == 409


@pytest.mark.asyncio
async def test_mcp_new_news_uses_p2_queue(monkeypatch):
    from backend.business_mcp import service as mcp

    monkeypatch.setattr(mcp, "get_news_detail", lambda *a, **kw: {"data": {
        "publish_time": "2026-11-22T00:00:00", "reason": "待分析", "asset_impacts": [],
    }})
    enqueue = Mock(return_value={"id": 1, "status": "queued", "enqueued": True})
    monkeypatch.setattr(service, "enqueue_news_analysis", enqueue)
    result = await mcp.analyze_bond_sentiment(1, owner_username="internal-service")
    assert result["status"] == "queued" and result["direction"] is None
    assert result["refreshed"] is False
    assert enqueue.call_args.args == (1, "internal-service")
    monkeypatch.setattr(mcp, "get_news_detail", lambda *a, **kw: {"data": {
        "publish_time": "2026-11-22T00:00:00", "model": "old-model",
        "asset_impacts": [{"asset_scope": "cgb", "market_effect": "bullish",
                           "model_name": "p2-model", "reason": "四资产结论"}],
    }})
    current = await mcp.analyze_bond_sentiment(1)
    assert current["model"] == "p2-model" and current["direction"] == "利多"
    assert enqueue.call_count == 1


def test_spider_ignores_legacy_options_without_exposing_them_in_schema():
    from backend.routers.pipeline import AnalysisTriggerRequest

    legacy = {
        "limit": 1, "vector_batch_size": 1, "vector_limit": 1,
        "max_cost_cny": 1, "input_cny_per_million": 1, "output_cny_per_million": 1,
        "max_failure_rate": 0.01, "min_attempts": 1,
    }
    payload = AnalysisTriggerRequest(idempotency_key="legacy", **legacy)
    assert not legacy.keys() & AnalysisTriggerRequest.model_json_schema()["properties"].keys()
    assert payload == AnalysisTriggerRequest(idempotency_key="legacy")
    assert payload.dry_run is False


def test_spider_http_protocol_reuses_existing_auth(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.auth import dependencies
    from backend.routers.pipeline import router

    monkeypatch.setattr(dependencies, "AUTH_ENABLED", True)
    monkeypatch.setattr(dependencies, "INTERNAL_TOKEN", "unit-internal-token")
    submission = Mock(return_value={"status": "submitted", "queued_count": 2})
    monkeypatch.setattr(service, "submit_news_analysis_pipeline", submission)
    app = FastAPI()
    app.middleware("http")(dependencies.auth_middleware)
    app.include_router(router)
    client = TestClient(app)
    body = {"idempotency_key": "spider-20261228-143000", "mode": "model_missing"}
    endpoint = "/sapi/internal/pipeline/trigger"
    assert client.post(endpoint, json=body).status_code == 401
    assert client.post(endpoint, json=body,
                       headers={"Authorization": "Bearer invalid"}).status_code == 401
    response = client.post(endpoint, json=body,
                           headers={"Authorization": "Bearer unit-internal-token"})
    assert response.status_code == 200 and response.json()["queued_count"] == 2
    assert submission.call_args.kwargs["owner_username"] == "internal-service"
    assert submission.call_args.kwargs["dry_run"] is False
    blocked = client.post(
        endpoint, json={**body, "run_vector_index": True},
        headers={"Authorization": "Bearer unit-internal-token"},
    )
    assert blocked.status_code == 422
    assert submission.call_count == 1
    submission.side_effect = TaskConflictError("same key active")
    assert client.post(endpoint, json=body,
                       headers={"Authorization": "Bearer unit-internal-token"}).status_code == 409


@pytest.mark.asyncio
async def test_legacy_cli_submits_p2_without_limit_or_budget(monkeypatch, capsys):
    from backend.analysis import batch_runner

    monkeypatch.setattr("sys.argv", ["analyzer", "--execute", "--idempotency-key", "cli",
                                     "--limit", "1", "--news-ids", "1,2"])
    initialize = Mock()
    monkeypatch.setattr("backend.common.database.init_database", initialize)
    submitter = Mock(return_value={"status": "submitted", "queued_count": 2})
    monkeypatch.setattr(service, "submit_news_analysis_pipeline", submitter)
    await batch_runner.main()
    assert submitter.call_args.kwargs["dry_run"] is False
    assert submitter.call_args.kwargs["idempotency_key"] == "cli"
    assert submitter.call_args.kwargs["news_ids"] == [1, 2]
    assert submitter.call_args.kwargs["start_time"] == "2026-11-22 00:00:00"
    assert "limit" not in submitter.call_args.kwargs
    assert "max_cost_cny" not in submitter.call_args.kwargs
    assert '"queued_count": 2' in capsys.readouterr().out


def test_manual_force_uses_same_p2_enqueue_and_skipped_tasks_are_terminal(monkeypatch):
    from backend.repositories.ai_task_repository import _normalize
    from backend.routers.research_events import analyze_news

    request = Request({"type": "http", "headers": []})
    request.state.username = "alice"
    enqueue = Mock(return_value={"status": "queued"})
    monkeypatch.setattr("backend.routers.research_events.enqueue_news_analysis", enqueue)
    assert analyze_news(request, 1, model="glm", force=True)["data"]["status"] == "queued"
    assert enqueue.call_args.kwargs["force"] is True
    row = {"task_type": "event_analysis", "domain_id": "1", "status": "succeeded",
           "domain_status": "skipped", "stage": "skipped", "module": "事件研究",
           "title": "旧新闻", "source": "新闻"}
    task = _normalize(row)
    assert task["stage_label"] == "已跳过" and task["result"] == "已跳过"
    assert task["result_url"] is None and not task["needs_action"]


@pytest.mark.asyncio
async def test_cli_submits_by_default_and_requires_original_key_to_resume(monkeypatch, capsys):
    from backend.analysis import batch_runner

    monkeypatch.setattr("backend.common.database.init_database", Mock())
    submitter = Mock(return_value={})
    monkeypatch.setattr(service, "submit_news_analysis_pipeline", submitter)
    monkeypatch.setattr("sys.argv", ["analyzer"])
    await batch_runner.main()
    key = submitter.call_args.kwargs["idempotency_key"]
    assert key.startswith("cli-") and key in capsys.readouterr().err
    assert submitter.call_args.kwargs["dry_run"] is False

    monkeypatch.setattr("sys.argv", ["analyzer", "--dry-run"])
    await batch_runner.main()
    assert submitter.call_args.kwargs["dry_run"] is True

    monkeypatch.setattr("sys.argv", ["analyzer", "--resume"])
    with pytest.raises(ValueError, match="--idempotency-key"):
        await batch_runner.main()
    assert submitter.call_count == 2
