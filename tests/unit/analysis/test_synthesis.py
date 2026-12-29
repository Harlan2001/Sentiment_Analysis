"""Synthesis preserves P2 identity and reviewed P3 provenance; all IO/models are doubles."""

import json
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.analysis import synthesis
from backend.analysis.analysis_schemas import MultiAssetDecision
from backend.common.llm_budget import current_budget
from backend.factor.pipeline_contracts import snapshot_hash
from backend.factor.service import execution_settings as factor_settings
from backend.repositories.base import ExecutionLeaseError
from backend.repositories.event_synthesis_repository import EventSynthesisRepository
from backend.repositories.factor_analysis_task_repository import FactorAnalysisTaskRepository
from backend.repositories.factor_pipeline_repository import FactorPipelineRepository
from backend.task_execution.dispatcher import AITaskDispatcher
from backend.task_execution.queue import TaskHandle
from tests.unit.factor.test_factor_analysis_service import Connection, Cursor, SQLTasks, context


def test_mysql_decimal_scores_are_json_numbers_in_published_synthesis():
    src = source()
    for i in src["context"]["impacts"]:
        i.update(strength=Decimal("0.6000"), confidence=Decimal("0.7000"))
    settings = synthesis.execution_settings("glm")
    result = synthesis.assemble_result(src, settings,
                                      MultiAssetDecision.model_validate(explanation(src)))
    saved = json.loads(json.dumps(result))
    assert all(i["strength"] == 0.6 and i["confidence"] == 0.7 for i in saved["assessments"])


def source():
    c = context()
    c["failed_assets"] = []
    return {
        "context": c,
        "task": {"id": 8, "task_key": "p3-event:key", "status": "completed", "news_id": 1,
                 "requested_model": "glm", "owner_username": "internal-service"},
        "factor_analysis": {"status": "completed"},
        "publication": {"id": 90, "result_json": {"records": []}},
        "research_factors": [{"factor_id": 4, "factor_ref": "r-4", "name": "测试政策机制",
                              "impact_id": i["id"], "application_id": i["id"] + 100,
                              "extraction_id": i["id"] + 200, "review_id": i["id"] + 300,
                              "evidence_ids": [3], "definition_version": 2}
                             for i in c["impacts"]],
    }


def explanation(s):
    return {
        "overall_summary": "政策通过各资产对应指标传导，美债期限分别保留。",
        "assessments": [{"impact_id": i["id"], "reason": "测试政策经流动性传导到该市场指标",
                         "dominant_logic": "测试政策机制", "information_gaps": [],
                         "application_ids": [f["application_id"] for f in s["research_factors"]
                                             if f["impact_id"] == i["id"]],
                         "evidence_ids": i["evidence_ids"]}
                        for i in s["context"]["impacts"]],
        "cross_asset_notes": [{"note": "资金面同时影响国债及期货价格，指标口径不同",
                               "impact_ids": [10, 12], "evidence_ids": [3]}],
    }


def handle():
    return TaskHandle("event_synthesis", "1", "internal-service", "lease", 100, "glm")


class MemoryRepository:
    def __init__(self):
        self.source = source()
        self.connection = Connection()
        self.rows = {}
        self.responses = []
        self.finished = []

    @contextmanager
    def _connection(self):
        yield self.connection

    def load_source(self, *args, **kwargs):
        return deepcopy(self.source)

    def get_by_key(self, key, **kwargs):
        return self.rows.get(key)

    def get_task(self, task_id):
        return next(row for row in self.rows.values() if row["id"] == task_id)

    def ensure_task(self, conn, s, settings, key):
        if key in self.rows:
            return {**self.rows[key], "enqueued": False}
        row = {"id": len(self.rows) + 1, "p3_task_id": s["task"]["id"], "task_key": key,
               "context_sha256": synthesis.input_digest(s), "requested_model": settings.model_name,
               "status": "queued", "data_cutoff_at": settings.as_of.replace(tzinfo=None).isoformat()}
        self.rows[key] = row
        return {**row, "enqueued": True}

    def record_input(self, h, c):
        self.input = c

    def record_response(self, h, raw):
        self.responses.append(raw)

    def complete_task(self, h, s, settings, result):
        self.get_task(int(h.domain_id)).update(status="completed", result_json=result)
        self.finished.append(("completed", result))
        return result

    def skip(self, h, reason):
        self.finished.append(("skipped", reason))


@pytest.fixture
def case(monkeypatch):
    monkeypatch.setattr("backend.recommend.scoring.score_completed_synthesis", Mock())
    original = synthesis.execution_settings
    cutoff = datetime(2026, 12, 25, tzinfo=timezone.utc)
    monkeypatch.setattr(synthesis, "execution_settings", lambda name, **kwargs:
                        original(name, as_of=kwargs.get("as_of", cutoff)))
    monkeypatch.setattr("backend.task_execution.dispatcher.wake_dispatcher", Mock())
    return MemoryRepository(), original("glm", as_of=cutoff)


def enqueue(repo, **kwargs):
    return synthesis.enqueue_event_synthesis(8, repository=repo, **kwargs)


def test_preview_shared_transaction_idempotence_and_reprints(case):
    repo, settings = case
    assert enqueue(repo, dry_run=True)["would_enqueue"] and not repo.rows
    assert enqueue(repo, connection=repo.connection)["enqueued"]
    assert repo.connection.commits == 0
    assert not enqueue(repo)["enqueued"]
    repo.source["context"]["news_id"] = 999
    assert not enqueue(repo)["enqueued"]
    assert not enqueue(repo, dry_run=True)["would_enqueue"]
    repo.source["research_factors"][0]["definition_version"] += 1
    assert enqueue(repo)["enqueued"]  # Relevant governance identity changed.
    assert len(repo.rows) == 2 and settings.provider_model


def test_no_total_limit_and_clock_does_not_create_new_version(case):
    repo, settings = case
    for n in range(25):
        repo.source["context"]["event"]["id"] = n + 50
        assert enqueue(repo)["enqueued"]
    original = synthesis.task_key(repo.source, settings)
    later = synthesis.SynthesisSettings(settings.model_name, settings.provider_model,
                                        as_of=datetime(2026, 12, 26, tzinfo=timezone.utc))
    assert synthesis.task_key(repo.source, later) == original and len(repo.rows) == 25


@pytest.mark.parametrize("status", ["draft", "queued", "analyzing", "failed"])
def test_incomplete_p3_never_calls_model_or_creates_task(case, status):
    repo, settings = case
    repo.source["task"]["status"] = status
    assert synthesis.source_reason(repo.source, settings)
    assert not enqueue(repo)["enqueued"] and not repo.rows


@pytest.mark.parametrize("change", ["missing", "old_date", "future", "proof", "skipped", "private"])
def test_unusable_inputs_are_not_queued(case, change):
    repo, _ = case
    if change == "missing":
        repo.source["task"] = None
    elif change == "old_date":
        repo.source["context"]["pub_time"] = "2026-11-21T23:59:59"
    elif change == "future":
        repo.source["context"]["evidence"][0]["available_at"] = "2027-01-01"
    elif change == "proof":
        repo.source["publication"] = None
    elif change == "skipped":
        repo.source["task"]["status"] = "skipped"
    else:
        repo.source["context"]["evidence"][0]["authorization_scope"] = "private"
    assert not enqueue(repo)["enqueued"] and not repo.rows


def test_single_model_call_keeps_seven_impacts_and_twenty_one_applications(case):
    repo, _ = case
    original = deepcopy(repo.source["research_factors"])
    for n in (1, 2):
        repo.source["research_factors"].extend(
            {**f, "factor_id": 4 + n, "application_id": f["application_id"] + n * 1000}
            for f in original
        )
    enqueue(repo)
    stages = []

    def caller(messages, **kwargs):
        assert current_budget.get() is None
        assert kwargs["call_source"] == "event_synthesis"
        data = json.loads(messages[1]["content"])
        assert len(data["approved_applications"]) == 21
        return json.dumps(explanation(repo.source))

    model = Mock(side_effect=caller)
    result = synthesis.run_event_synthesis(handle(), repository=repo, llm_caller=model,
                                           stage_callback=lambda stage, _: stages.append(stage))
    assert model.call_count == 1 and len(result["assessments"]) == 7
    assert sum(len(i["application_ids"]) for i in result["assessments"]) == 21
    assert result["approved_factor_count"] == 3
    for impact, assessment in zip(repo.source["context"]["impacts"], result["assessments"]):
        assert assessment["target_direction"] == impact["target_direction"]
        assert assessment["target_metric"] == impact["target_metric"]
    assert stages == ["synthesizing", "saving"]


def test_no_approved_factors_still_uses_p2_without_invention(case):
    repo, _ = case
    repo.source["research_factors"] = []
    enqueue(repo)
    result = synthesis.run_event_synthesis(handle(), repository=repo,
                                           llm_caller=Mock(return_value=json.dumps(explanation(repo.source))))
    assert result["approved_factor_count"] == 0
    assert all(not i["application_ids"] for i in result["assessments"])


def test_no_direction_skip_is_deterministic_and_failure_is_not_neutral(case):
    repo, _ = case
    repo.source["task"]["status"] = "skipped"
    repo.source["research_factors"] = []
    repo.source["context"]["failed_assets"] = ["credit"]
    repo.source["context"]["impacts"] = [i for i in repo.source["context"]["impacts"]
                                          if i["asset_scope"] != "credit"]
    for i in repo.source["context"]["impacts"]:
        i.update(analysis_state="no_significant_impact", target_direction="flat", market_effect="neutral")
    repo.source["context"]["impacts"][0].update(analysis_state="insufficient_evidence",
                                               target_direction=None, market_effect=None)
    assert enqueue(repo)["enqueued"]
    model = Mock(side_effect=AssertionError("No model for non-directional P2"))
    result = synthesis.run_event_synthesis(handle(), repository=repo, llm_caller=model)
    assert not model.called and result["assessments"][0]["target_direction"] is None
    assert not any(i["asset_scope"] == "credit" for i in result["assessments"])
    assert next(i for i in result["coverage"] if i["asset_scope"] == "credit")["status"] == "analysis_failed"


@pytest.mark.parametrize("bad", ["missing", "duplicate", "extra", "application", "evidence", "no_evidence", "note"])
def test_incomplete_or_cross_source_references_fail_publication(case, bad):
    repo, settings = case
    raw = explanation(repo.source)
    if bad == "missing":
        raw["assessments"].pop()
    elif bad == "duplicate":
        raw["assessments"].append(raw["assessments"][0])
    elif bad == "extra":
        raw["assessments"][0]["target_direction"] = "down"
    elif bad == "application":
        raw["assessments"][0]["application_ids"] = [111]  # Another impact's application.
    elif bad == "evidence":
        raw["assessments"][0]["evidence_ids"] = [999]
    elif bad == "no_evidence":
        raw["assessments"][0]["evidence_ids"] = []
    else:
        raw["cross_asset_notes"][0]["impact_ids"] = [10, 999]
    with pytest.raises(ValueError):
        synthesis.assemble_result(repo.source, settings, MultiAssetDecision.model_validate(raw))


def test_different_tenors_are_not_conflicts_but_same_identity_is(case):
    repo, settings = case
    ust = repo.source["context"]["impacts"][-1]
    ust.update(target_direction="up", market_effect="bearish")
    result = synthesis.assemble_result(repo.source, settings, MultiAssetDecision.model_validate(explanation(repo.source)))
    assert not result["conflicts"]
    other = {**ust, "id": 999, "target_direction": "down", "market_effect": "bullish"}
    repo.source["context"]["impacts"].append(other)
    result = synthesis.assemble_result(repo.source, settings, MultiAssetDecision.model_validate(explanation(repo.source)))
    assert result["conflicts"] == [{"impact_ids": [ust["id"], 999]}]
    assert all(i["synthesis_state"] == "conflicted" for i in result["assessments"][-2:])


@pytest.mark.parametrize("change", ["p2", "governance", "version", "upstream"])
def test_queued_input_change_skips_without_models(case, change):
    repo, _ = case
    enqueue(repo)
    if change == "p2":
        repo.source["context"]["impacts"][0]["reason"] = "changed"
    elif change == "governance":
        repo.source["research_factors"].pop()
    elif change == "version":
        repo.get_task(1)["task_key"] = "outdated"
    else:
        repo.source["task"]["status"] = "failed"
    caller = Mock(side_effect=AssertionError("No stale synthesis"))
    synthesis.run_event_synthesis(handle(), repository=repo, llm_caller=caller)
    assert not caller.called and repo.finished[-1][0] == "skipped"


def test_failed_json_is_logged_does_not_change_upstream_and_other_event_can_queue(case):
    repo, _ = case
    enqueue(repo)
    with pytest.raises(ValueError):
        synthesis.run_event_synthesis(handle(), repository=repo, llm_caller=Mock(return_value='{"bad":1}'))
    assert repo.responses == ['{"bad":1}'] and not repo.finished
    assert repo.source["task"]["status"] == "completed"
    repo.source["context"]["event"]["id"] = 123
    assert enqueue(repo)["enqueued"]


def test_p3_terminal_handoff_uses_same_connection_without_commit(monkeypatch):
    call = Mock(return_value={"enqueued": True})
    monkeypatch.setattr(synthesis, "enqueue_event_synthesis", call)
    cursor = Cursor()
    conn = Connection(cursor)
    tasks = SQLTasks(conn)
    tasks.finish(conn, TaskHandle("factor_analysis", "8", "internal-service", "lease", 5),
                 "completed", {"applications": 0})
    assert call.call_args.args == (8,) and call.call_args.kwargs["connection"] is conn
    assert conn.commits == 0


def test_registry_dispatcher_and_current_source_share_existing_components(monkeypatch):
    with pytest.raises(ValueError, match="登记模型"):
        synthesis.execution_settings("unregistered")
    execute = Mock()
    monkeypatch.setattr(synthesis, "run_event_synthesis", execute)
    dispatcher = AITaskDispatcher(queue=SimpleNamespace(update_stage=Mock()))
    dispatcher._execute_sync_work(handle())
    assert execute.call_args.args == (handle(),)
    dispatcher._executor.shutdown()
    reader = Mock(return_value=source())
    monkeypatch.setattr(FactorAnalysisTaskRepository, "current_result", reader)
    conn = object()
    EventSynthesisRepository().load_source(8, connection=conn, lock=True)
    assert reader.call_args.kwargs == {"task_id": 8, "connection": conn, "lock": True}


class SynthesisCursor(Cursor):
    def __init__(self):
        super().__init__()
        self.task = None

    def execute(self, sql, params=()):
        sql = " ".join(sql.split())
        result = super().execute(sql, params)
        assert sql.count("%s") == len(params)
        if sql.startswith("INSERT INTO research_event_synthesis_task"):
            fields = ("task_key", "news_id", "event_id", "p2_run_id", "p3_task_id", "owner_username",
                      "context_sha256", "requested_model", "provider_model", "pipeline_version",
                      "prompt_sha256", "data_cutoff_at")
            self.task = self.task or {**dict(zip(fields, params)), "id": 1, "status": "draft",
                                      "stage": "draft", "error_message": None, "result_json": None}
        elif sql.startswith("SELECT * FROM research_event_synthesis_task"):
            self.row = self.task
        elif sql.startswith("SELECT id FROM research_event_synthesis_task"):
            self.row = {"id": 1} if self.lease else None
        elif sql.startswith("UPDATE research_event_synthesis_task SET status ="):
            self.task["status"] = params[0]
        elif sql.startswith("UPDATE research_event_synthesis_task SET status="):
            self.task.update(status=params[0], stage=params[1], error_message=params[2],
                             result_json=json.loads(params[3]) if params[3] else None)
        return result


class SQLRepository(EventSynthesisRepository):
    def __init__(self, s):
        self.source = s
        self.cursor = SynthesisCursor()
        self.connection = Connection(self.cursor)

    @contextmanager
    def _connection(self):
        try:
            yield self.connection
        except BaseException:
            self.connection.rollback()
            raise

    def load_source(self, *args, **kwargs):
        return deepcopy(self.source)


def test_real_repository_atomic_result_lease_and_current_news_read(case):
    memory, settings = case
    repo = SQLRepository(memory.source)
    task = enqueue(repo)
    assert task["enqueued"] and not enqueue(repo)["enqueued"]
    assert repo.news_result(1)["synthesis_analysis"]["status"] == "queued"
    assert repo.news_result(1, model="other")["multi_asset_synthesis"] is None
    repo.record_input(handle(), {"fixture": True})
    repo.record_response(handle(), "{}")
    result = synthesis.assemble_result(repo.source, settings, MultiAssetDecision.model_validate(explanation(repo.source)))
    repo.complete_task(handle(), repo.source, settings, result)
    read = repo.news_result(1)
    assert read["synthesis_analysis"]["status"] == "completed"
    assert read["multi_asset_synthesis"]["p3_task_id"] == 8
    repo.cursor.lease = False
    with pytest.raises(ExecutionLeaseError):
        repo.complete_task(handle(), repo.source, settings, result)
    assert repo.connection.rollbacks == 1


def test_real_repository_rechecks_governance_before_saving_and_hides_stale_result(case):
    memory, settings = case
    repo = SQLRepository(memory.source)
    enqueue(repo)
    original = deepcopy(repo.source)
    result = synthesis.assemble_result(original, settings, MultiAssetDecision.model_validate(explanation(original)))
    repo.source["research_factors"] = []
    assert "reason" in repo.complete_task(handle(), original, settings, result)
    assert repo.cursor.task["status"] == "skipped" and repo.cursor.task["result_json"] is None
    repo.source["task"]["status"] = "failed"
    assert repo.news_result(1)["synthesis_analysis"]["status"] == "upstream_failed"
    repo.source["task"]["status"] = "queued"
    assert repo.news_result(1)["synthesis_analysis"]["status"] == "waiting_p3"
    repo.skip(handle(), "superseded")
    assert any("UPDATE task_runs" in sql for sql, _ in repo.cursor.calls)


def test_p3_current_source_reads_uncommitted_proof_using_supplied_connection(case, monkeypatch):
    memory, _ = case
    s = memory.source
    settings = factor_settings("glm")
    task = {**s["task"], "pipeline_version": settings.pipeline_version,
            "prompt_sha256": settings.prompt_sha256, "context_sha256": snapshot_hash(s["context"]),
            "p2_run_id": 5, "stage": "completed", "error_message": None}

    class SharedCursor(Cursor):
        def execute(self, sql, params=()):
            result = super().execute(sql, params)
            if sql.startswith("SELECT * FROM research_factor_analysis_task"):
                self.rows = [task]
            elif "FROM task_runs WHERE task_name='factor_event_publication'" in sql:
                self.row = {"id": 90, "result_json": json.dumps({"records": [{
                    "outcome": "approved", "checks": {"passed": True}, "application_id": 110,
                    "extraction_id": 210, "review_id": 310,
                }]})}
            elif "SELECT f.factor_id" in sql:
                self.row = {**s["research_factors"][0], "evidence_ids_json": '[3]',
                            "program_checks_json": '{"passed":true}'}
            return result

    reader = SimpleNamespace(load_event_context=Mock(return_value=s["context"]))
    monkeypatch.setattr(FactorPipelineRepository, "from_environment", lambda: reader)
    conn = Connection(SharedCursor())
    tasks = FactorAnalysisTaskRepository()
    result = tasks.current_result(task_id=8, connection=conn, lock=True)
    assert result["publication"]["id"] == 90
    assert result["research_factors"][0]["evidence_ids"] == [3]
    assert reader.load_event_context.call_args.kwargs["connection"] is conn
    assert reader.load_event_context.call_args.kwargs["lock"] is True and conn.commits == 0
    visible = tasks.news_result(1, source=result)
    assert visible["research_factors"][0]["factor_ref"] == "r-4"
    assert "evidence_ids" not in visible["research_factors"][0]
    assert all(sql.endswith("FOR UPDATE") for sql, _ in conn.query.calls if sql.startswith("SELECT"))
