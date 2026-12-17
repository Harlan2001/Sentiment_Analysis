from __future__ import annotations

import pytest
from fastapi import HTTPException

from backend.routers import research_factors


@pytest.mark.parametrize("flag", ["validation_eligible", "forecast_eligible", "strategy_eligible"])
def test_application_endpoint_cannot_grant_post_p3_eligibility(flag):
    request = type(
        "Request", (), {"state": type("State", (), {"role": "admin", "username": "admin"})()}
    )()
    payload = research_factors.ApplicationPayload.model_validate(
        {
            "asset_scope": "ust",
            "instrument_id": "5Y",
            "target_metric": "yield",
            "horizon": "short",
            "application_status": "eligible",
            flag: True,
        }
    )
    with pytest.raises(HTTPException) as error:
        research_factors.upsert_application(request, "r-1", payload)
    assert error.value.status_code == 422


class FakeRepository:
    def __init__(self):
        self.review = None

    def list_factors(self, **filters):
        return [{"id": "r-1", "name": "货币政策", "filters": filters}]

    def get_factor(self, factor_id):
        return (
            {"id": f"r-{factor_id}", "applications": [], "events": []} if factor_id == 1 else None
        )

    def save_review(self, factor_id, extraction_id, **kwargs):
        self.review = {"factor_id": factor_id, "extraction_id": extraction_id, **kwargs}
        return self.review

    def load_matchable_definitions(self):
        return [
            {
                "id": 8,
                "stable_key": "public.monetary_easing",
                "namespace": "public",
                "standard_name": "货币政策宽松",
                "status": "active",
                "aliases": [{"alias_text": "联储下调政策利率", "fact_state_scope": "fact"}],
            }
        ]

    def create_candidate_from_event(self, payload):
        return payload


def test_list_and_detail_contract(monkeypatch):
    repo = FakeRepository()
    monkeypatch.setattr(research_factors, "_repository", lambda: repo)
    response = research_factors.list_factors(asset_scope="ust", scope_type="public")
    assert response["data"]["factors"][0]["filters"]["asset_scope"] == "ust"
    assert research_factors.get_factor("r-1")["data"]["id"] == "r-1"


def test_review_contract_strips_extractor_conclusion_and_keeps_conflict_candidate(monkeypatch):
    repo = FakeRepository()
    monkeypatch.setattr(research_factors, "_repository", lambda: repo)
    request = type(
        "Request", (), {"state": type("State", (), {"role": "admin", "username": "admin"})()}
    )()
    payload = research_factors.ReviewPayload.model_validate(
        {
            "extraction": {
                "id": 12,
                "raw_factor_label": "政策转松",
                "raw_category": "POLICY",
                "fact_state": "fact",
                "asset_scope": "cgb",
                "instrument_id": "CGB_10Y",
                "target_metric": "yield",
                "horizon": "1D-1W",
                "driver": "政策利率下降",
                "evidence_ids": [8],
                "suggested_factor_id": 1,
                "extraction_reasoning": "应隔离",
            },
            "decision": {
                "outcome": "needs_evidence",
                "reason": "证据方向冲突",
                "evidence_ids": [8],
            },
            "program_checks": {"passed": True},
            "reviewer_model": "mock-reviewer",
            "prompt_version": "factor-review-v1",
        }
    )
    saved = research_factors.review_factor(request, "r-1", payload)["data"]
    assert saved["program_checks"]["passed"] is False
    assert "suggested_factor_id" not in saved["isolated_input"]
    assert "extraction_reasoning" not in saved["isolated_input"]


def test_extraction_endpoint_standardizes_with_approved_alias(monkeypatch):
    repo = FakeRepository()
    monkeypatch.setattr(research_factors, "_repository", lambda: repo)
    request = type(
        "Request", (), {"state": type("State", (), {"role": "admin", "username": "admin"})()}
    )()
    payload = research_factors.ExtractionPayload.model_validate(
        {
            "event_id": 5,
            "impact_assessment_id": 6,
            "raw_factor_label": "联储下调政策利率",
            "raw_category": "POLICY",
            "namespace": "public",
            "fact_state": "fact",
            "asset_scope": "ust",
            "instrument_id": "UST_10Y",
            "target_metric": "yield",
            "target_direction": "down",
            "market_effect": "bullish",
            "horizon": "1D-1W",
            "model_name": "mock-extractor",
            "prompt_version": "factor-extract-v1",
            "evidence_ids": [7],
            "available_at": "2024-09-18T14:00:00",
        }
    )
    saved = research_factors.save_extraction(request, payload)["data"]
    assert saved["factor_id"] == 8
    assert saved["mapping_state"] == "matched"
    assert saved["mapping_basis"] == "approved_alias"
