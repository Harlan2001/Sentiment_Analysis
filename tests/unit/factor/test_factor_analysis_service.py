"""Queued P3 uses the existing business flow; all IO is explicit test doubles."""

import json
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.factor import service
from backend.factor.pipeline_contracts import Extraction, Review, snapshot_hash
from backend.repositories.base import ExecutionLeaseError
from backend.repositories.factor_analysis_task_repository import FactorAnalysisTaskRepository
from backend.repositories.factor_pipeline_repository import FactorPipelineRepository
from backend.task_execution.dispatcher import AITaskDispatcher
from backend.task_execution.queue import TaskHandle


def context():
    impacts = []
    for index, (scope, instrument) in enumerate([
        ("cgb", "ALL"), ("credit", "ALL"), ("futures", "T"),
        ("ust", "2Y"), ("ust", "5Y"), ("ust", "10Y"), ("ust", "30Y"),
    ]):
        impacts.append({
            "id": index + 10, "event_id": 2, "asset_scope": scope, "instrument_id": instrument,
            "target_metric": "futures_price" if scope == "futures" else
                             "credit_spread" if scope == "credit" else "yield",
            "target_direction": "up" if scope == "futures" else "down", "market_effect": "bullish",
            "horizon": "short", "analysis_state": "impact_identified", "strength": 0.6,
            "confidence": 0.7, "reason": "测试政策影响", "transmission_path": [],
            "decomposition": {}, "invalidations": [], "evidence_ids": [3], "task_run_id": 5,
            "model_name": "glm", "data_cutoff_at": "2026-12-20T00:00:00", "is_current": 1,
        })
    return {"news_id": 1, "pub_time": "2026-11-22T00:00:00", "p2_run_id": 5,
            "model_name": "glm", "owner_username": "internal-service",
            "event": {"id": 2, "canonical_title": "测试事件", "fact_state": "fact",
                      "available_at": "2026-11-22T00:00:00"},
            "evidence": [{"id": 3, "authorization_scope": "public", "source_table": "news",
                          "published_at": "2026-11-22T00:00:00", "available_at": "2026-11-22T00:00:00"}],
            "impacts": impacts}


def proposal(c, *, count=1):
    return {"factors": [{
        "key": f"F{n}", "raw_factor_label": f"宽松预期{n}", "category": "POLICY", "namespace": "public",
        "applications": [{k: impact[k] for k in (
            "asset_scope", "instrument_id", "target_metric", "horizon", "target_direction", "evidence_ids",
        )} | {"impact_id": impact["id"]} for impact in c["impacts"]],
    } for n in range(1, count + 1)]}


def review(extraction, outcome="approved"):
    return {"reviews": [{"candidate_key": f.key, "impact_id": app.impact_id,
                         "outcome": outcome, "reason": "核对测试证据", "evidence_ids": app.evidence_ids}
                        for f in extraction.factors for app in f.applications]}


class Connection:
    def __init__(self, cursor=None):
        self.query = cursor
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def cursor(self):
        return self.query


class BusinessRepo:
    marker = staticmethod(FactorPipelineRepository.marker)

    def __init__(self, c):
        self.context = c
        self.connection = Connection()
        self.proof = None
        self.publications = []

    @contextmanager
    def _connection(self):
        yield self.connection

    def load_event_context(self, *args, **kwargs):
        return deepcopy(self.context)

    def cached(self, *args):
        return self.proof

    def publish_event(self, c, e, r, p, handle, tasks):
        self.publications.append((e, r))
        result = self.proof or {"event_id": 2, "applications": sum(len(f.applications) for f in e.factors)}
        tasks.finish(None, handle, "completed", result)
        return result


class Tasks:
    def __init__(self):
        self.rows = {}
        self.raw = []
        self.finished = []

    def get_by_key(self, key, **kwargs):
        return self.rows.get(key)

    def ensure_task(self, conn, c, p, key, reason=None):
        if key in self.rows:
            return {**self.rows[key], "enqueued": False}
        row = {"id": len(self.rows) + 1, "news_id": c["news_id"], "event_id": c["event"]["id"],
               "p2_run_id": c["p2_run_id"], "requested_model": p.model_name,
               "reviewer_model": p.reviewer_model, "provider_model": p.provider_model,
               "reviewer_provider_model": p.reviewer_provider_model,
               "pipeline_version": p.pipeline_version, "prompt_sha256": p.prompt_sha256,
               "task_key": key, "context_sha256": snapshot_hash(c), "stage": None,
               "error_message": reason, "status": "skipped" if reason else "queued"}
        self.rows[key] = row
        return {**row, "enqueued": reason is None}

    def get_task(self, task_id):
        return next(row for row in self.rows.values() if row["id"] == task_id)

    def record_input(self, handle, c):
        self.input = c

    def record_stage(self, handle, stage, raw):
        self.raw.append((stage, raw))

    def finish(self, conn, handle, status, result, reason=None):
        self.get_task(int(handle.domain_id))["status"] = status
        self.finished.append((status, result))

    def skip(self, handle, reason):
        self.finish(None, handle, "skipped", {"reason": reason})


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr("backend.analysis.synthesis.enqueue_event_synthesis",
                        Mock(return_value={"enqueued": False, "would_enqueue": False}))
    settings = service.execution_settings("glm")
    settings = service.FactorExecutionSettings(
        settings.model_name, settings.reviewer_model, settings.provider_model,
        settings.reviewer_provider_model, as_of=datetime(2026, 12, 25, tzinfo=timezone.utc),
    )
    monkeypatch.setattr(service, "execution_settings", lambda *args: settings)
    monkeypatch.setattr("backend.task_execution.dispatcher.wake_dispatcher", lambda: None)
    return BusinessRepo(context()), Tasks(), settings


def enqueue(setup, **changes):
    repo, tasks, _ = setup
    return service.enqueue_event_factors(1, repository=repo, tasks=tasks, **changes)


def handle():
    return TaskHandle("factor_analysis", "1", "internal-service", "lease", 7, "glm")


def test_preview_transactional_handoff_and_duplicate_keys(setup):
    repo, tasks, _ = setup
    assert enqueue(setup, dry_run=True)["would_enqueue"]
    assert tasks.rows == {} and repo.connection.commits == 0
    assert enqueue(setup, connection=repo.connection)["enqueued"]
    assert repo.connection.commits == 0
    assert not enqueue(setup)["enqueued"]
    assert not enqueue(setup, dry_run=True)["would_enqueue"]
    repo.context["news_id"] = 2
    assert not enqueue(setup)["enqueued"]  # Snapshot identity is event-level, not a news ID.
    assert len(tasks.rows) == 1


def test_no_small_sample_event_limit_or_quota(setup):
    repo, tasks, _ = setup
    for n in range(20):
        repo.context["event"]["id"] = n + 100
        assert enqueue(setup)["enqueued"]
    assert len(tasks.rows) == 20


@pytest.mark.parametrize("reason", ["none", "no_direction", "future_evidence", "old_date"])
def test_ineligible_inputs_never_queue_models(setup, reason):
    repo, tasks, _ = setup
    if reason == "none":
        repo.context = None
    elif reason == "no_direction":
        repo.context["impacts"] = []
    elif reason == "old_date":
        repo.context["pub_time"] = "2026-11-21T23:59:59"
    else:
        repo.context["evidence"][0]["available_at"] = "2027-01-01"
    result = enqueue(setup)
    assert not result["enqueued"]
    assert not tasks.rows or next(iter(tasks.rows.values()))["status"] == "skipped"


def test_three_factors_and_twenty_one_applications_are_reviewed(setup):
    repo, tasks, _ = setup
    enqueue(setup)
    extraction = Extraction.model_validate(proposal(repo.context, count=3))
    replies = iter([extraction.model_dump_json(), json.dumps(review(extraction))])
    calls, stages = [], []

    def caller(messages, **kwargs):
        calls.append((messages, kwargs))
        return next(replies)

    result = service.run_factor_analysis(handle(), repository=repo, tasks=tasks, llm_caller=caller,
                                          stage_callback=lambda stage, _: stages.append(stage))
    assert result["applications"] == 21 and len(calls) == 2
    assert len(repo.publications[0][1].reviews) == 21
    assert "proposals" not in json.loads(calls[0][0][1]["content"])
    assert len(json.loads(calls[1][0][1]["content"])["proposals"]) == 3
    assert stages == ["factor_extract", "factor_review", "factor_publish"]
    assert tasks.finished[-1][0] == "completed"


def test_empty_extraction_skips_reviewer_and_cached_proof_skips_all_calls(setup):
    repo, tasks, _ = setup
    enqueue(setup)
    caller = Mock(return_value='{"factors":[]}')
    service.run_factor_analysis(handle(), repository=repo, tasks=tasks, llm_caller=caller)
    assert caller.call_count == 1
    repo.proof = {"event_id": 2, "applications": 0, "records": []}
    caller.reset_mock()
    service.run_factor_analysis(handle(), repository=repo, tasks=tasks, llm_caller=caller)
    assert caller.call_count == 0


@pytest.mark.parametrize("change", ["context", "prompt", "missing"])
def test_stale_or_missing_p2_is_terminal_without_calls(setup, change):
    repo, tasks, _ = setup
    enqueue(setup)
    if change == "context":
        repo.context["impacts"][0]["id"] = 999
    elif change == "prompt":
        next(iter(tasks.rows.values()))["prompt_sha256"] = "old"
    else:
        repo.context = None
    caller = Mock(side_effect=AssertionError("No model call"))
    service.run_factor_analysis(handle(), repository=repo, tasks=tasks, llm_caller=caller)
    assert tasks.finished[-1][0] == "skipped" and not caller.called


def test_model_failure_keeps_p2_and_other_events_processable(setup):
    repo, tasks, _ = setup
    enqueue(setup)
    with pytest.raises(ValueError):
        service.run_factor_analysis(handle(), repository=repo, tasks=tasks,
                                    llm_caller=Mock(return_value='{"factors":"invalid"}'))
    assert repo.context["p2_run_id"] == 5
    assert tasks.raw and not tasks.finished
    repo.context["event"]["id"] = 3
    assert enqueue(setup)["enqueued"]


def test_registry_and_dispatcher_use_existing_configuration(monkeypatch):
    with pytest.raises(ValueError, match="登记模型"):
        service.execution_settings("unknown")
    p = service.execution_settings("glm")
    assert p.model_name == p.reviewer_model == "glm"
    run = Mock()
    monkeypatch.setattr(service, "run_factor_analysis", run)
    dispatcher = AITaskDispatcher(queue=SimpleNamespace(update_stage=Mock()))
    dispatcher._execute_sync_work(handle())
    assert run.call_args.args == (handle(),)
    dispatcher._executor.shutdown()


class Cursor:
    def __init__(self):
        self.calls = []
        self.lastrowid = 1
        self.row = None
        self.rows = []
        self.state = "draft"
        self.source = None
        self.run = {"id": 5, "result_json": '{"failed_assets":["credit"]}'}
        self.lease = True
        self.proof = None
        self.definition_status = "active"
        self.application = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def execute(self, sql, params=()):
        sql = " ".join(sql.split())
        self.calls.append((sql, params))
        self.row, self.rows = None, []
        if sql.startswith("SELECT * FROM research_factor_analysis_task"):
            self.row = {"id": 1, "status": self.state}
        elif sql.startswith("SELECT id FROM research_factor_analysis_task"):
            self.row = {"id": 1} if self.lease else None
        elif sql.startswith("SELECT n.id AS news_id"):
            self.row = self.source
        elif "FROM task_runs WHERE task_name='factor_event_publication'" in sql:
            self.row = self.proof
        elif sql.startswith("SELECT id,result_json FROM task_runs"):
            self.row = self.run
        elif sql.startswith("SELECT result_json FROM task_runs"):
            self.row = self.proof
        elif sql.startswith("SELECT namespace,status,version"):
            self.row = {"namespace": "public", "status": self.definition_status, "version": 1}
        elif sql.startswith("SELECT application_status,research_eligible"):
            self.row = self.application
        elif sql.startswith("INSERT INTO research_factor_event"):
            self.lastrowid = params[1] + 100
        elif sql.startswith("INSERT INTO research_factor_review_run"):
            self.lastrowid += 1000
        elif sql.startswith("INSERT INTO research_factor_application"):
            self.lastrowid += 10000
        elif sql.startswith("SELECT DATABASE"):
            self.row = {"db": "unit_test"}
        elif sql.startswith("SELECT GET_LOCK"):
            self.row = {"acquired": 1}
        return 1

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class SQLRepo(FactorPipelineRepository):
    def __init__(self, connection):
        self.connection = connection

    @contextmanager
    def _connection(self):
        try:
            yield self.connection
        except BaseException:
            self.connection.rollback()
            raise


class SQLTasks(FactorAnalysisTaskRepository):
    def __init__(self, connection):
        self.connection = connection

    @contextmanager
    def _connection(self):
        yield self.connection


def test_domain_queue_reuses_transaction_and_original_logs(setup):
    _, _, settings = setup
    cursor = Cursor()
    conn = Connection(cursor)
    tasks = SQLTasks(conn)
    assert tasks.ensure_task(conn, context(), settings, "key")["enqueued"]
    assert conn.commits == 0
    cursor.state = "analyzing"
    assert not tasks.ensure_task(conn, context(), settings, "key")["enqueued"]
    tasks.record_input(handle(), context())
    tasks.record_stage(handle(), "factor_extract", '{"factors":[]}')
    tasks.finish(conn, handle(), "completed", {"applications": 0})
    tasks.skip(handle(), "superseded")
    assert any("UPDATE task_runs SET payload_json" in sql for sql, _ in cursor.calls)
    assert any("INSERT INTO task_events" in sql for sql, _ in cursor.calls)
    cursor.lease = False
    with pytest.raises(ExecutionLeaseError):
        tasks.require_lease(conn, handle())


def test_context_excludes_previous_round_and_failed_asset(monkeypatch):
    cursor = Cursor()
    cursor.source = {"news_id": 1, "p2_task_id": 9, "event_id": 2,
                     "pub_time": "2026-11-22", "requested_model": "glm", "owner_username": "admin"}
    repo = SQLRepo(Connection(cursor))
    c = context()
    c["impacts"][0]["task_run_id"] = 4
    c["evidence"].extend([
        {"id": 99, "authorization_scope": "private", "source_table": "report"},
        {"id": 98, "authorization_scope": "public", "source_table": "news", "published_at": "2026-11-21"},
    ])
    monkeypatch.setattr(repo, "_load_context", lambda *args, **kwargs: deepcopy(c))
    current = repo.load_event_context(1, p2_run_id=5)
    assert {i["asset_scope"] for i in current["impacts"]} == {"futures", "ust"}
    assert [e["id"] for e in current["evidence"]] == [3]
    assert cursor.calls[0][1][1] == datetime(2026, 11, 22)
    cursor.source = None
    assert repo.load_event_context(1) is None


@pytest.mark.parametrize("outcome,candidate", [("approved", False), ("rejected", False), ("approved", True)])
def test_shared_publication_writes_versioned_entities_and_proof(setup, monkeypatch, outcome, candidate):
    _, _, settings = setup
    cursor = Cursor()
    repo = SQLRepo(Connection(cursor))
    cursor.definition_status = "candidate" if candidate else "active"
    monkeypatch.setattr(repo, "catalog", lambda conn: [] if candidate else [{
        "id": 1, "stable_key": "test-policy", "standard_name": "宽松预期1",
        "namespace": "public", "status": "active", "aliases": [],
    }])
    c = context()
    extraction = Extraction.model_validate(proposal(c))
    verdict = Review.model_validate(review(extraction, outcome))
    result = repo._write_publication(repo.connection, c, extraction, verdict, settings, 7)
    assert len(result["records"]) == 7
    assert result["applications"] == (7 if outcome == "approved" else 0)
    events = [params for sql, params in cursor.calls if sql.startswith("INSERT INTO research_factor_event")]
    assert {params[1] for params in events} == set(range(10, 17))
    assert any("factor_event_publication" in sql for sql, _ in cursor.calls)
    if outcome == "approved":
        sql = next(sql for sql, _ in cursor.calls if sql.startswith("INSERT INTO research_factor_application"))
        assert "updated_by=VALUES(updated_by)" in sql
        assert "forecast_eligible=VALUES" not in sql


def test_publish_event_atomically_finishes_or_skips_stale_input(setup, monkeypatch):
    _, _, settings = setup
    cursor = Cursor()
    repo = SQLRepo(Connection(cursor))
    tasks = SQLTasks(repo.connection)
    c = context()
    monkeypatch.setattr(repo, "load_event_context", lambda *args, **kwargs: c)
    monkeypatch.setattr(repo, "_write_publication", Mock(return_value={"applications": 0}))
    repo.publish_event(c, Extraction(factors=[]), Review(reviews=[]), settings, handle(), tasks)
    assert repo.connection.commits == 2  # Publication, then release the connection-owned lock.
    monkeypatch.setattr(repo, "load_event_context", lambda *args, **kwargs: None)
    result = repo.publish_event(c, Extraction(factors=[]), Review(reviews=[]), settings, handle(), tasks)
    assert "reason" in result
    assert repo._write_publication.call_count == 1


def test_news_reads_only_current_proven_approved_relations(setup, monkeypatch):
    business, tasks, settings = setup
    task = tasks.ensure_task(None, business.context, settings, business.marker(business.context, settings))
    task.update(status="completed")

    class ReadCursor(Cursor):
        def execute(self, sql, params=()):
            result = super().execute(sql, params)
            if "SELECT t.event_id,t.requested_model" in sql:
                self.row = self.source
            elif "SELECT * FROM research_factor_analysis_task" in sql:
                self.rows = [task]
            elif "SELECT f.factor_id" in sql:
                self.row = {"factor_id": 1, "program_checks_json": '{"passed":true}',
                            "name": "宽松预期", "impact_id": 10, "application_id": 40,
                            "evidence_ids_json": '[3]'}
            return result

    cursor = ReadCursor()
    sql_tasks = SQLTasks(Connection(cursor))
    monkeypatch.setattr(FactorPipelineRepository, "from_environment", lambda: business)
    assert sql_tasks.news_result(1)["research_factors"] == []
    cursor.source = {"event_id": 2, "requested_model": "glm"}
    record = {"outcome": "approved", "checks": {"passed": True}, "application_id": 40,
              "extraction_id": 20, "review_id": 30}
    cursor.proof = {"result_json": json.dumps({"records": [record]})}
    result = sql_tasks.news_result(1)
    assert result["research_factors"][0]["factor_ref"] == "r-1"
    task["status"] = "analyzing"
    assert sql_tasks.news_result(1)["factor_analysis"]["status"] == "analyzing"
    task["status"] = "completed"
    cursor.proof = None
    assert sql_tasks.news_result(1)["factor_analysis"]["status"] == "outdated"
    business.context["impacts"][0]["id"] = 555
    assert sql_tasks.news_result(1)["factor_analysis"]["status"] == "outdated"


def test_existing_restricted_application_cannot_be_reactivated_by_model(setup, monkeypatch):
    _, _, settings = setup
    cursor = Cursor()
    cursor.application = {"application_status": "restricted", "research_eligible": 0}
    repo = SQLRepo(Connection(cursor))
    monkeypatch.setattr(repo, "catalog", lambda conn: [{
        "id": 1, "stable_key": "test-policy", "standard_name": "宽松预期1",
        "namespace": "public", "status": "active", "aliases": [],
    }])
    c = context()
    extraction = Extraction.model_validate(proposal(c))
    verdict = Review.model_validate(review(extraction))
    result = repo._write_publication(repo.connection, c, extraction, verdict, settings, 7)
    assert result["applications"] == 0
    assert all(not r["checks"]["passed"] for r in result["records"])
    assert not any(sql.startswith("INSERT INTO research_factor_application") for sql, _ in cursor.calls)


def test_task_center_date_and_owner_bindings_include_p3():
    from backend.repositories.ai_task_repository import AITaskRepository

    class CountCursor(Cursor):
        def execute(self, sql, params=()):
            assert sql.count("%s") == len(params)
            result = super().execute(sql, params)
            if sql.startswith("SELECT COUNT(*)"):
                self.row = {"total": 0}
            return result

    cursor = CountCursor()
    repo = AITaskRepository()

    @contextmanager
    def connection():
        yield Connection(cursor)

    repo._connection = connection
    result = repo.list_tasks("internal-service", task_type="factor_analysis",
                             selected_date=datetime(2026, 11, 22).date())
    assert result["total"] == 0
    for sql, params in cursor.calls:
        assert params.count("internal-service") == 8
        assert "AS task_date" in sql


def test_shared_context_reader_and_superseded_p2_round():
    c = context()

    class DataCursor(Cursor):
        def execute(self, sql, params=()):
            result = super().execute(sql, params)
            if sql.startswith("SELECT n.id AS news_id"):
                self.row = {"news_id": 1, "pub_time": c["pub_time"], "p2_task_id": 9,
                            "event_id": 2, "requested_model": "glm", "owner_username": "admin"}
                self.rows = [self.row]
            elif sql.startswith("SELECT id,canonical_title"):
                self.row = c["event"]
            elif sql.startswith("SELECT e.id"):
                self.rows = c["evidence"]
            elif sql.startswith("SELECT id,event_id"):
                self.rows = [{**i, **{field + "_json": json.dumps(i[field]) for field in (
                    "transmission_path", "decomposition", "invalidations", "evidence_ids",
                )}} for i in c["impacts"]]
            return result

    cursor = DataCursor()
    conn = Connection(cursor)
    repo = SQLRepo(conn)
    policy = SimpleNamespace(news_ids=[1], start_time="2026-11-22", end_time="2026-12-25")
    assert len(repo.contexts(policy, conn=conn)[0]["impacts"]) == 7
    assert len(repo.load_event_context(1)["impacts"]) == 6  # The P2 receipt excludes credit.
    cursor.run["id"] = 999
    assert repo.load_event_context(1) is None


def test_news_endpoint_keeps_legacy_fields_separate_from_p3(monkeypatch):
    from backend.repositories.event_synthesis_repository import EventSynthesisRepository
    from backend.repositories.news_research_repository import NewsResearchRepository
    from backend.routers import news as routes

    monkeypatch.setattr(EventSynthesisRepository, "from_environment", lambda: SimpleNamespace(
        news_result=lambda *args, **kwargs: {"multi_asset_synthesis": None,
                                            "synthesis_analysis": {"status": "queued"}},
    ))

    def query(sql, params, one=False):
        if "FROM news" in sql and "WHERE id" in sql:
            return (1, "测试新闻", "2026-11-22T00:00:00", "正文", "unit", "https://unit.invalid",
                    "unit-uid", None, None)
        return []

    monkeypatch.setattr(routes, "execute_query", query)
    monkeypatch.setattr(NewsResearchRepository, "from_environment", lambda: SimpleNamespace(
        project_news_many=lambda *args, **kwargs: {1: {
            "research_factors": [{"factor_ref": "r-1"}], "factor_analysis": {"status": "completed"},
        }},
    ))
    monkeypatch.setattr(routes.EventAnalysisRepository, "from_environment", lambda: SimpleNamespace(
        get_news_event_detail=lambda _: {"id": 2, "asset_impacts": []},
    ))
    monkeypatch.setattr(FactorAnalysisTaskRepository, "from_environment", lambda: SimpleNamespace(
        current_result=lambda _: {"fixture": "shared source"},
        news_result=lambda *args, **kwargs: {"research_factors": [{"factor_ref": "r-1"}],
                                           "factor_analysis": {"status": "completed"}},
    ))
    payload = routes.get_news_detail(1, model=None, include_all_models=False)["data"]
    assert payload["factors"] == []
    assert payload["research_factors"] == [{"factor_ref": "r-1"}]
    assert payload["factor_analysis"]["status"] == "completed"
