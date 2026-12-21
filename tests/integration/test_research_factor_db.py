"""Manual submissions cannot grant eligibility; isolated legacy storage regression."""

import pytest

from backend.factor.research_factor import build_review_input
from backend.repositories.research_factor_repository import (
    ResearchFactorConflict,
    ResearchFactorRepository,
)

pytest_plugins = ["tests.integration.factor_pipeline_fixtures"]
pytestmark = pytest.mark.integration


def test_submitted_review_and_client_checks_cannot_publish(p3_case):
    f = p3_case
    repo = ResearchFactorRepository()
    payload = {
        "event_id": f.event_id,
        "impact_assessment_id": f.impact_ids[-1],
        "raw_factor_label": f.prefix + "manual",
        "raw_category": "POLICY",
        "namespace": "public",
        "factor_type": "conceptual",
        "fact_state": "fact",
        "mapping_basis": "untrusted client",
        "asset_scope": "ust",
        "instrument_id": "5Y",
        "target_metric": "yield",
        "target_direction": "down",
        "market_effect": "bullish",
        "horizon": "short",
        "evidence_ids": [f.evidence_id],
        "model_name": "unit-extractor",
        "prompt_version": "unit-extract",
    }
    extraction = repo.create_candidate_from_event(payload)
    factor_id = extraction["factor_id"]
    decision = {
        "outcome": "approved",
        "reason": "explicitly submitted opinion, not server execution",
        "namespace": "public",
        "standard_name": payload["raw_factor_label"],
        "category": "POLICY",
        "asset_scope": "ust",
        "evidence_ids": [f.evidence_id],
    }
    result = repo.save_review(
        factor_id,
        extraction["id"],
        isolated_input=build_review_input(payload),
        decision=decision,
        program_checks={"passed": True, "pipeline_version": "p3-factor-pipeline-v1"},
        reviewer_model="untrusted-client-model-name",
        prompt_version="unit-review",
    )
    assert result["program_checks_json"]["passed"] is False
    assert repo.get_factor(factor_id)["status"] == "candidate"
    app = {
        "asset_scope": "ust",
        "instrument_id": "5Y",
        "target_metric": "yield",
        "horizon": "short",
        "application_status": "eligible",
        "research_eligible": True,
        "updated_by": "unit",
    }
    with pytest.raises(ResearchFactorConflict):
        repo.upsert_application(factor_id, app)
    for flag in ["validation_eligible", "forecast_eligible", "strategy_eligible"]:
        with pytest.raises(ResearchFactorConflict):
            repo.upsert_application(factor_id, {**app, flag: True})
    with f.conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM research_factor_application WHERE factor_id=%s", (factor_id,)
        )
        assert cur.fetchone()[0] == 0


def test_p4_storage_contract_retains_research_only_gate(p3_case):
    """Existing storage API regression, not a real market study or qualification."""
    f = p3_case
    result = f.runner().run(f.policy(), dry_run=False, idempotency_key=f.prefix)
    assert result["status"] == "completed"
    factor_id = result["items"][str(f.news_id)]["publication"]["records"][0]["factor_id"]
    repo = ResearchFactorRepository()
    detail = repo.get_factor(factor_id)
    assert detail["status"] == "active" and len(detail["applications"]) == 4
    assert all(
        a["research_eligible"] and not a["forecast_eligible"] and not a["strategy_eligible"]
        for a in detail["applications"]
    )
    payload = {
        "result_type": "event_study",
        "asset_scope": "ust",
        "instrument_id": "5Y",
        "target_metric": "yield",
        "horizon": "short",
        "sample_start": "2026-09-14 00:00:00",
        "sample_end": "2026-12-11 00:00:00",
        "sample_count": 3,
        "average_move": -4.25,
        "median_move": -3.75,
        "hit_rate": 2 / 3,
        "hit_rate_denominator": 3,
        "exclusion_reasons": {"duplicate_event_family": 1},
        "sample_ids": ["unit-1", "unit-2", "unit-3"],
        "data_snapshot_ids": ["unit-snapshot"],
        "eligibility_state": "exploratory",
        "calculation_version": "unit-storage",
        "limitations": ["isolated deterministic storage fixture; not a financial conclusion"],
        "metadata": {"contains_unverified_model_output": False, "source": "unit-contract-fixture"},
    }
    first = repo.upsert_signal_evaluation(factor_id, payload)
    second = repo.upsert_signal_evaluation(factor_id, payload)
    assert first["id"] == second["id"] and second["metadata_json"]["median_move"] == -3.75
    with pytest.raises(ResearchFactorConflict):
        repo.upsert_signal_evaluation(
            factor_id, {**payload, "eligibility_state": "formal_validation"}
        )
