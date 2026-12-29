"""P2 handoff and independent P3 tasks on a verified *_test DB; models are mocked."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from backend.common.llm_budget import current_budget
from backend.event_analysis.service import submit_news_analysis_pipeline
from backend.factor import service
from backend.repositories.event_analysis_repository import EventAnalysisRepository
from backend.repositories.factor_analysis_task_repository import FactorAnalysisTaskRepository
from backend.repositories.factor_pipeline_repository import FactorPipelineRepository
from backend.task_execution.queue import AITaskQueue

pytest_plugins = ["tests.integration.factor_pipeline_fixtures"]
pytestmark = pytest.mark.integration


@pytest.fixture
def queued_case(p3_case, monkeypatch, test_db_name):
    f = p3_case
    assert test_db_name.endswith("_test")
    with f.conn.cursor() as cur:
        cur.execute("SELECT DATABASE()")
        assert cur.fetchone()[0] == test_db_name
        cur.execute("SELECT id FROM research_event_analysis_task WHERE news_id=%s", (f.news_id,))
        p2_task = cur.fetchone()[0]
        cur.execute(
            """INSERT INTO task_runs(task_name,task_type,idempotency_key,status,result_json)
               VALUES(%s,'ai_task',%s,'succeeded',%s)""",
            (f"event_analysis:{p2_task}", f.prefix + "-p2", json.dumps({"failed_assets": []})),
        )
        p2_run = cur.lastrowid
        cur.execute("UPDATE research_event_impact SET task_run_id=%s WHERE event_id=%s",
                    (p2_run, f.event_id))
    f.conn.commit()
    original_settings = service.execution_settings
    monkeypatch.setattr(service, "execution_settings", lambda *args: replace(
        original_settings(*args), as_of=datetime(2026, 12, 25, tzinfo=timezone.utc),
    ))
    monkeypatch.setattr("backend.task_execution.dispatcher.wake_dispatcher", lambda: None)
    calls = []
    flags = {"outcome": "approved", "invalidate": False}

    def caller(messages, **kwargs):
        assert current_budget.get() is None
        calls.append(kwargs["call_source"])
        data = json.loads(messages[1]["content"])
        if kwargs["call_source"] == "factor_extract":
            return json.dumps({"factors": [{
                "key": "F1", "raw_factor_label": f.prefix + "政策驱动", "namespace": "public",
                "category": "POLICY", "applications": [{
                    "impact_id": i["id"], "asset_scope": i["asset_scope"],
                    "instrument_id": i["instrument_id"], "target_metric": i["target_metric"],
                    "horizon": i["horizon"], "target_direction": i["target_direction"],
                    "evidence_ids": i["evidence_ids"],
                } for i in data["impacts"] if i["analysis_state"] == "impact_identified"],
            }]})
        if flags["invalidate"]:
            with f.conn.cursor() as cur:
                cur.execute("UPDATE research_event_impact SET reason=%s WHERE id=%s",
                            ("modified fixture", f.impact_ids[0]))
            f.conn.commit()
        return json.dumps({"reviews": [{
            "candidate_key": factor["key"], "impact_id": app["impact_id"],
            "outcome": flags["outcome"], "reason": "独立核对测试证据", "evidence_ids": app["evidence_ids"],
        } for factor in data["proposals"] for app in factor["applications"]]})

    def execute(task_id):
        h = AITaskQueue().claim("factor_analysis", task_id, lease_seconds=600)
        assert h is not None
        return service.run_factor_analysis(h, llm_caller=caller)

    def new_p2_round():
        AITaskQueue().enqueue("event_analysis", p2_task, allowed_statuses=("completed",))
        h = AITaskQueue().claim("event_analysis", p2_task, lease_seconds=600)
        assert h is not None
        # Source is currently analyzing; read the old impacts directly for this labelled fixture.
        with f.conn.cursor() as cur:
            cur.execute("SELECT requested_model FROM research_event_analysis_task WHERE id=%s", (p2_task,))
            model = cur.fetchone()[0]
        with FactorPipelineRepository()._connection() as conn:
            c = FactorPipelineRepository()._load_context(conn, {
                "news_id": f.news_id, "pub_time": "2026-12-10 10:00:00",
                "event_id": f.event_id, "requested_model": model,
            })
        EventAnalysisRepository().complete_task(
            p2_task, event_id=f.event_id, impacts=c["impacts"], model_name=model,
            provider_model="unit-provider", data_cutoff_at=datetime(2026, 12, 21),
            lease_token=h.lease_token, run_id=h.run_id,
        )
        with f.conn.cursor() as cur:
            cur.execute("SELECT id FROM research_factor_analysis_task WHERE p2_run_id=%s", (h.run_id,))
            return cur.fetchone()[0]

    f.execute_p3 = execute
    f.p3_calls, f.p3_flags = calls, flags
    f.new_p2_round, f.p2_task_id = new_p2_round, p2_task
    try:
        yield f
    finally:
        with f.conn.cursor() as cur:
            cur.execute("SELECT id FROM research_factor_analysis_task WHERE news_id=%s", (f.news_id,))
            ids = [r[0] for r in cur.fetchall()]
            runs = []
            cur.execute("SELECT id FROM research_event_synthesis_task WHERE news_id=%s", (f.news_id,))
            synth_ids = [r[0] for r in cur.fetchall()]
            for name in ([f"factor_analysis:{task}" for task in ids] + [f"event_analysis:{p2_task}"]
                         + [f"event_synthesis:{task}" for task in synth_ids]):
                cur.execute("SELECT id FROM task_runs WHERE task_name=%s", (name,))
                runs.extend(r[0] for r in cur.fetchall())
            cur.execute("SELECT id FROM task_runs WHERE idempotency_key LIKE %s",
                        ("p2-trigger:" + f.prefix + "%",))
            runs.extend(r[0] for r in cur.fetchall())
            cur.execute("DELETE FROM research_event_synthesis_task WHERE news_id=%s", (f.news_id,))
            cur.execute("DELETE FROM research_factor_analysis_task WHERE news_id=%s", (f.news_id,))
            for run in runs:
                cur.execute("DELETE FROM task_events WHERE task_run_id=%s", (run,))
                cur.execute("DELETE FROM task_runs WHERE id=%s", (run,))
        f.conn.commit()


def test_hourly_backfills_p3_without_rerunning_p2(queued_case):
    f = queued_case
    result = submit_news_analysis_pipeline(
        idempotency_key=f.prefix, owner_username="unit", news_ids=[f.news_id], end_time="2026-12-25",
    )
    assert result["queued_count"] == 0 and result["p3_queued_count"] == 1
    assert f.p3_calls == []
    with f.conn.cursor() as cur:
        cur.execute("SELECT id FROM research_factor_analysis_task WHERE news_id=%s", (f.news_id,))
        task = cur.fetchone()[0]
    result = f.execute_p3(task)
    assert result["applications"] == 4 and f.p3_calls == ["factor_extract", "factor_review"]
    current = FactorAnalysisTaskRepository().news_result(f.news_id)
    assert current["factor_analysis"]["status"] == "completed"
    assert len(current["research_factors"]) == 4
    assert not service.enqueue_event_factors(f.news_id)["enqueued"]


def test_p2_commit_hands_off_and_new_impact_version_has_new_extractions(queued_case):
    f = queued_case
    first = service.enqueue_event_factors(f.news_id)
    old = f.execute_p3(first["id"])
    new_task = f.new_p2_round()
    new = f.execute_p3(new_task)
    assert {r["extraction_id"] for r in old["records"]}.isdisjoint(
        r["extraction_id"] for r in new["records"]
    )
    assert {r["application_id"] for r in old["records"]} == {
        r["application_id"] for r in new["records"]
    }
    with f.conn.cursor() as cur:
        cur.execute("SELECT status FROM research_event_analysis_task WHERE id=%s", (f.p2_task_id,))
        assert cur.fetchone()[0] == "completed"
        cur.execute("SELECT COUNT(*) FROM research_factor_event WHERE event_id=%s", (f.event_id,))
        assert cur.fetchone()[0] == 8


def test_concurrent_input_enqueues_only_one_task(queued_case):
    f = queued_case
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: service.enqueue_event_factors(f.news_id), range(2)))
    assert sum(r["enqueued"] for r in results) == 1
    assert len({r["id"] for r in results}) == 1


@pytest.mark.parametrize("outcome", ["rejected", "needs_evidence"])
def test_review_results_finish_without_publishing_applications(queued_case, outcome):
    f = queued_case
    f.p3_flags["outcome"] = outcome
    task = service.enqueue_event_factors(f.news_id)
    assert f.execute_p3(task["id"])["applications"] == 0
    result = FactorAnalysisTaskRepository().news_result(f.news_id)
    assert result["factor_analysis"]["status"] == "completed" and not result["research_factors"]


def test_midflight_p2_change_skips_publication(queued_case):
    f = queued_case
    task = service.enqueue_event_factors(f.news_id)
    f.p3_flags["invalidate"] = True
    assert "reason" in f.execute_p3(task["id"])
    with f.conn.cursor() as cur:
        cur.execute("SELECT status FROM research_factor_analysis_task WHERE id=%s", (task["id"],))
        assert cur.fetchone()[0] == "skipped"
        cur.execute("SELECT COUNT(*) FROM research_factor_event WHERE event_id=%s", (f.event_id,))
        assert cur.fetchone()[0] == 0


def test_seven_asset_and_tenor_applications_are_not_truncated(queued_case):
    f = queued_case
    with f.conn.cursor() as cur:
        for tenor in ("2Y", "10Y", "30Y"):
            cur.execute(
                """INSERT INTO research_event_impact
                   (event_id,asset_scope,instrument_id,target_metric,target_direction,market_effect,
                    analysis_state,horizon,strength,confidence,reason,transmission_path_json,
                    decomposition_json,invalidations_json,evidence_ids_json,model_name,
                    provider_model,prompt_version,task_run_id,data_cutoff_at,is_current)
                   SELECT event_id,asset_scope,%s,target_metric,target_direction,market_effect,
                    analysis_state,horizon,strength,confidence,reason,transmission_path_json,
                    decomposition_json,invalidations_json,evidence_ids_json,model_name,
                    provider_model,prompt_version,task_run_id,data_cutoff_at,is_current
                   FROM research_event_impact WHERE id=%s""", (tenor, f.impact_ids[-1]),
            )
    f.conn.commit()
    task = service.enqueue_event_factors(f.news_id)
    assert f.execute_p3(task["id"])["applications"] == 7
    assert len(FactorAnalysisTaskRepository().news_result(f.news_id)["research_factors"]) == 7
