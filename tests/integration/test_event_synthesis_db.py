"""P2 → P3 → synthesis on a verified *_test DB, always using mocked models."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest

from backend.analysis import synthesis
from backend.common.llm_budget import current_budget
from backend.event_analysis.service import submit_news_analysis_pipeline
from backend.factor.service import enqueue_event_factors
from backend.repositories.base import ExecutionLeaseError
from backend.repositories.event_synthesis_repository import EventSynthesisRepository
from backend.task_execution.queue import AITaskQueue
from tests.integration.test_p2_p3_pipeline_db import queued_case as queued_case

pytest_plugins = ["tests.integration.factor_pipeline_fixtures"]
pytestmark = pytest.mark.integration


@pytest.fixture
def synthesis_case(queued_case, monkeypatch, test_db_name):
    f = queued_case
    assert test_db_name.endswith("_test")
    with f.conn.cursor() as cur:
        cur.execute("SELECT DATABASE()")
        assert cur.fetchone()[0] == test_db_name
    original = synthesis.execution_settings
    monkeypatch.setattr(synthesis, "execution_settings", lambda model, **kwargs: original(
        model, as_of=kwargs.get("as_of", datetime(2026, 12, 25, tzinfo=timezone.utc)),
    ))
    f.synthesis_calls = []
    f.invalidate_during_synthesis = False

    def caller(messages, **kwargs):
        assert current_budget.get() is None
        f.synthesis_calls.append(kwargs["call_source"])
        data = json.loads(messages[1]["content"])
        if f.invalidate_during_synthesis:
            with f.conn.cursor() as cur:
                cur.execute("UPDATE research_event_impact SET reason='changed input' WHERE id=%s",
                            (f.impact_ids[0],))
            f.conn.commit()
        return json.dumps({
            "overall_summary": "测试事件的各资产影响按各自指标解释",
            "assessments": [{"impact_id": i["id"], "reason": "政策经流动性传导到该资产指标",
                             "dominant_logic": "政策传导机制", "information_gaps": [],
                             "evidence_ids": i["evidence_ids"],
                             "application_ids": [a["application_id"] for a in data["approved_applications"]
                                                 if a["impact_id"] == i["id"]]}
                            for i in data["impacts"]],
            "cross_asset_notes": [],
        })

    def published_p3():
        p3 = enqueue_event_factors(f.news_id)
        f.execute_p3(p3["id"])
        with f.conn.cursor() as cur:
            cur.execute("SELECT id FROM research_event_synthesis_task WHERE p3_task_id=%s", (p3["id"],))
            return p3["id"], cur.fetchone()[0]

    def execute(task):
        h = AITaskQueue().claim("event_synthesis", task, lease_seconds=600)
        assert h is not None
        return synthesis.run_event_synthesis(h, llm_caller=caller)

    f.publish_p3 = published_p3
    f.execute_synthesis = execute
    return f


def test_p3_handoff_publishes_synthesis_without_legacy_writes(synthesis_case):
    f = synthesis_case
    p3, task = f.publish_p3()
    before = list(f.p3_calls)
    result = f.execute_synthesis(task)
    assert result["p3_task_id"] == p3 and len(result["assessments"]) == 4
    assert f.synthesis_calls == ["event_synthesis"] and f.p3_calls == before
    assert EventSynthesisRepository().news_result(f.news_id)["synthesis_analysis"]["status"] == "completed"
    with f.conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM analysis WHERE news_id=%s", (f.news_id,))
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT COUNT(*) FROM news_factor WHERE news_id=%s", (f.news_id,))
        assert cur.fetchone()[0] == 0


def test_existing_p3_backfills_only_synthesis_and_dry_run_does_not_write(synthesis_case):
    f = synthesis_case
    p3, task = f.publish_p3()
    with f.conn.cursor() as cur:
        cur.execute("DELETE FROM research_event_synthesis_task WHERE id=%s", (task,))
    f.conn.commit()
    before = list(f.p3_calls)
    preview = submit_news_analysis_pipeline(idempotency_key=f.prefix + "-preview", owner_username="unit",
                                           news_ids=[f.news_id], end_time="2026-12-25", dry_run=True)
    assert preview["synthesis_eligible_count"] == 1
    with f.conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM research_event_synthesis_task WHERE p3_task_id=%s", (p3,))
        assert cur.fetchone()[0] == 0
    result = submit_news_analysis_pipeline(idempotency_key=f.prefix + "-backfill", owner_username="unit",
                                          news_ids=[f.news_id], end_time="2026-12-25")
    assert result["queued_count"] == result["p3_queued_count"] == 0
    assert result["synthesis_queued_count"] == 1 and f.p3_calls == before


def test_concurrent_trigger_deduplicates_synthesis(synthesis_case):
    f = synthesis_case
    p3, _ = f.publish_p3()
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: synthesis.enqueue_event_synthesis(p3), range(2)))
    assert sum(r["enqueued"] for r in results) == 0
    assert len({r["id"] for r in results}) == 1


def test_empty_approved_set_is_still_a_p2_based_synthesis(synthesis_case):
    f = synthesis_case
    f.p3_flags["outcome"] = "rejected"
    _, task = f.publish_p3()
    result = f.execute_synthesis(task)
    assert result["approved_factor_count"] == 0
    assert all(not i["application_ids"] for i in result["assessments"])


def test_no_direction_p3_initial_skip_hands_off_without_models(synthesis_case):
    f = synthesis_case
    with f.conn.cursor() as cur:
        cur.execute("""UPDATE research_event_impact SET analysis_state='no_significant_impact',
                       target_direction='flat',market_effect='neutral' WHERE event_id=%s""", (f.event_id,))
    f.conn.commit()
    p3 = enqueue_event_factors(f.news_id)
    assert p3["status"] == "skipped" and p3["synthesis"]["enqueued"]
    result = f.execute_synthesis(p3["synthesis"]["id"])
    assert not f.synthesis_calls and not f.p3_calls
    assert all(i["target_direction"] == "flat" for i in result["assessments"])


def test_qualification_revocation_invalidates_old_synthesis(synthesis_case):
    f = synthesis_case
    p3, task = f.publish_p3()
    f.execute_synthesis(task)
    with f.conn.cursor() as cur:
        cur.execute("UPDATE research_factor_application SET research_eligible=0 WHERE factor_id IN "
                    "(SELECT factor_id FROM research_factor_event WHERE event_id=%s)", (f.event_id,))
    f.conn.commit()
    read = EventSynthesisRepository().news_result(f.news_id)
    assert read["multi_asset_synthesis"] is None and read["synthesis_analysis"]["status"] == "outdated"
    new = synthesis.enqueue_event_synthesis(p3)
    assert new["enqueued"] and new["id"] != task
    assert f.execute_synthesis(new["id"])["approved_factor_count"] == 0


def test_changed_p2_during_model_call_skips_atomic_publication(synthesis_case):
    f = synthesis_case
    p3, task = f.publish_p3()
    f.invalidate_during_synthesis = True
    assert "reason" in f.execute_synthesis(task)
    with f.conn.cursor() as cur:
        cur.execute("SELECT status,result_json FROM research_event_synthesis_task WHERE id=%s", (task,))
        assert cur.fetchone() == ("skipped", None)
        cur.execute("SELECT status FROM research_factor_analysis_task WHERE id=%s", (p3,))
        assert cur.fetchone()[0] == "completed"


def test_expired_worker_does_not_call_model(synthesis_case):
    f = synthesis_case
    _, task = f.publish_p3()
    h = AITaskQueue().claim("event_synthesis", task, lease_seconds=600)
    with f.conn.cursor() as cur:
        cur.execute("UPDATE research_event_synthesis_task SET lease_expires_at=DATE_SUB(NOW(6),INTERVAL 1 SECOND) WHERE id=%s", (task,))
    f.conn.commit()
    with pytest.raises(ExecutionLeaseError):
        synthesis.run_event_synthesis(h, llm_caller=lambda *args, **kwargs: pytest.fail("No model"))


def test_handoff_failure_rolls_back_p3_publication(synthesis_case, monkeypatch):
    f = synthesis_case
    p3 = enqueue_event_factors(f.news_id)

    def fail(*args, **kwargs):
        raise RuntimeError("labelled handoff failure")

    monkeypatch.setattr(synthesis, "enqueue_event_synthesis", fail)
    with pytest.raises(RuntimeError, match="handoff failure"):
        f.execute_p3(p3["id"])
    with f.conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM research_factor_event WHERE event_id=%s", (f.event_id,))
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT COUNT(*) FROM task_runs WHERE task_name='factor_event_publication' AND idempotency_key=%s", (p3["task_key"],))
        assert cur.fetchone()[0] == 0
