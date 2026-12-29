"""The local provider speaks the real pipeline contracts, including request-owned IDs."""

import json
from dataclasses import asdict

import pytest
from fastapi.testclient import TestClient

from backend.analysis.analysis_prompts import build_multi_asset_decision_prompt
from backend.analysis.analysis_schemas import MultiAssetDecision
from backend.event_analysis.contracts import ASSET_SCOPES, AssetImpact, NormalizedEvent
from backend.event_analysis.prompts import asset_messages, normalization_messages
from backend.factor.pipeline_contracts import Extraction, Review, program_checks, review_index
from backend.factor.pipeline_prompts import extraction_messages, reviewer_messages
from scripts.mock_llm_server import FIXED_DECISION, FIXED_FACTOR_LINKING, _analysis_payload, app


@pytest.fixture
def context():
    evidence = {"id": 873, "title": "stage5-fixture政策", "excerpt": "模拟政策证据",
                "authorization_scope": "public"}
    event = asdict(NormalizedEvent.from_payload(_analysis_payload(normalization_messages(
        {"title": evidence["title"], "pub_time": "2026-11-22", "content": "模拟证据"}, evidence["id"],
    ))))
    event["id"] = 42
    impacts = []
    for scope in ASSET_SCOPES:
        payload = _analysis_payload(asset_messages(scope, event, evidence, data_cutoff="2026-12-28"))
        for raw in payload["impacts"]:
            item = asdict(AssetImpact.from_payload(scope, raw))
            item.update(id=100 + len(impacts), evidence_ids=[evidence["id"]])
            impacts.append(item)
    return {"event": event, "evidence": [evidence], "impacts": impacts}


def test_all_assets_keep_financial_identity_and_seven_applications(context):
    rows = context["impacts"]
    assert len(rows) == 7
    assert {i["instrument_id"] for i in rows if i["asset_scope"] == "ust"} == {"2Y", "5Y", "10Y", "30Y"}
    assert all(i["evidence_refs"] == ["E873"] for i in rows)
    assert next(i for i in rows if i["asset_scope"] == "futures")["target_direction"] == "up"
    assert next(i for i in rows if i["asset_scope"] == "credit")["target_metric"] == "credit_spread"


def test_extractor_and_independent_reviewer_pass_real_program_checks(context):
    extraction = Extraction.model_validate(_analysis_payload(extraction_messages(context)))
    review = Review.model_validate(_analysis_payload(reviewer_messages(context, extraction)))
    index = review_index(extraction, review)
    assert len(extraction.factors) == 1 and len(index) == 7
    factor = extraction.factors[0]
    assert "stage5-fixture" in factor.raw_factor_label
    for application in factor.applications:
        assert program_checks(context, factor, application, index[(factor.key, application.impact_id)])["passed"]


def test_synthesis_uses_actual_impact_and_application_ids_without_predicting(context):
    applications = [{"impact_id": i["id"], "application_id": 3000 + n}
                    for n, i in enumerate(context["impacts"])]
    decision = MultiAssetDecision.model_validate(_analysis_payload(build_multi_asset_decision_prompt(
        {**context, "approved_applications": applications},
    )))
    assert len(decision.assessments) == 7
    for n, row in enumerate(decision.assessments):
        assert row.impact_id == context["impacts"][n]["id"]
        assert row.application_ids == [3000 + n] and row.evidence_ids == [873]
        assert "direction" not in row.model_dump()


def test_non_directional_impacts_do_not_get_factor_applications(context):
    for row in context["impacts"]:
        row.update(analysis_state="insufficient_evidence", target_direction=None)
    assert _analysis_payload(extraction_messages(context)) == {"factors": []}


def test_legacy_and_unknown_prompts_do_not_masquerade_as_new_results():
    def user(text):
        return [{"role": "user", "content": text}]

    assert _analysis_payload(user("【阶段2：因子匹配与传导】")) == FIXED_FACTOR_LINKING
    assert _analysis_payload(user("【阶段3：方向与冲突汇总】")) == FIXED_DECISION
    assert "impacts" not in _analysis_payload(user("unknown stage"))


def test_openai_envelope_and_chat_stream_remain_compatible():
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        response = client.post("/v1/chat/completions", json={"model": "local-test", "messages":
            normalization_messages({"title": "HTTP fixture", "content": "模拟"}, 999)})
        result = response.json()
        assert result["model"] == "local-test" and result["usage"]["total_tokens"] == 24
        assert json.loads(result["choices"][0]["message"]["content"])["canonical_title"] == "HTTP fixture"
        stream = client.post("/v1/chat/completions", json={"stream": True, "messages": []})
        assert "text/event-stream" in stream.headers["content-type"]
        assert "data: [DONE]" in stream.text
