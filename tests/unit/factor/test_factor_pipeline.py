"""P3 pure rules and actual HTTP-boundary mocks; no DB or real LLM."""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from openai import OpenAI

from backend.analysis.batch_policy import initial_checkpoint
from backend.common.llm_budget import BatchStopped
from backend.common.llm_call import llm_chat
from backend.factor.pipeline import FactorPipelinePolicy, FactorPipelineRunner
from backend.factor.pipeline_contracts import (
    Extraction,
    Review,
    duplicate_proposals,
    program_checks,
    review_index,
    review_input,
    snapshot_hash,
)
from backend.factor.research_factor import match_standard_factor
from backend.repositories.analysis_batch_repository import BatchBusy


def context(news_id=1):
    evidence_id = 201
    impacts = []
    for i, asset in enumerate(["cgb", "credit", "futures", "ust"]):
        impacts.append(
            {
                "id": 11 + i,
                "asset_scope": asset,
                "instrument_id": "5Y" if asset == "ust" else "ALL",
                "target_metric": "futures_price"
                if asset == "futures"
                else "credit_spread"
                if asset == "credit"
                else "yield",
                "target_direction": "up" if asset == "futures" else "down",
                "market_effect": "bullish",
                "analysis_state": "impact_identified",
                "horizon": "short",
                "strength": 0.6,
                "confidence": 0.7,
                "reason": "explicit unit fixture",
                "transmission_path": [],
                "decomposition": {},
                "invalidations": [],
                "evidence_ids": [evidence_id],
                "data_cutoff_at": "2026-12-15T01:53:38.751249",
                "is_current": 1,
            }
        )
    return {
        "news_id": news_id,
        "pub_time": "2026-12-11 09:00:00",
        "event": {
            "id": 101,
            "canonical_title": "unit reusable monetary driver",
            "event_type": "policy",
            "fact_state": "confirmed_arrangement",
            "event_time": None,
            "available_at": "2026-12-11T09:00:00",
        },
        "evidence": [
            {
                "id": evidence_id,
                "authorization_scope": "public",
                "available_at": "2026-12-11T09:00:00",
                "content_hash": "a" * 64,
                "excerpt": "explicit unit fixture",
            }
        ],
        "impacts": impacts,
    }


def extraction(c):
    return Extraction.model_validate(
        {
            "factors": [
                {
                    "key": "F1",
                    "raw_factor_label": "货币政策宽松安排",
                    "namespace": "public",
                    "category": "POLICY",
                    "applications": [
                        {
                            **{
                                key: i[key]
                                for key in [
                                    "asset_scope",
                                    "instrument_id",
                                    "target_metric",
                                    "horizon",
                                    "target_direction",
                                ]
                            },
                            "impact_id": i["id"],
                            "evidence_ids": i["evidence_ids"],
                        }
                        for i in c["impacts"]
                        if i["analysis_state"] == "impact_identified"
                    ],
                }
            ]
        }
    )


def review(e, outcome="approved"):
    return Review.model_validate(
        {
            "reviews": [
                {
                    "candidate_key": f.key,
                    "impact_id": a.impact_id,
                    "outcome": outcome,
                    "reason": "independently reviewed unit evidence",
                    "evidence_ids": a.evidence_ids,
                }
                for f in e.factors
                for a in f.applications
            ]
        }
    )


def policy(contexts, **changes):
    p = FactorPipelinePolicy(
        model_name="deepseek",
        end_time="2026-12-15 09:53:38.751249",
        validation_cutoff_at="2026-12-15T01:53:38.751249Z",
        news_ids=tuple(c["news_id"] for c in contexts),
        context_hashes=tuple((c["news_id"], snapshot_hash(c)) for c in contexts),
        limit=len(contexts),
        batch_size=1,
        expected_server_uuid="unit",
        approved_plan_sha256="a" * 64,
        max_requests=6,
        max_cost_cny="0.50",
        input_cny_per_million="2",
        output_cny_per_million="8",
        pricing_reference="explicit unit tariff",
    )
    return replace(p, **changes)


def test_review_input_is_a_fresh_unanchored_conversation():
    c = context()
    e = extraction(c)
    data = review_input(c, e)
    assert set(data) == {"event", "evidence", "current_impacts", "proposals"}
    assert not any(
        key in json.dumps(data)
        for key in [
            "extraction_reasoning",
            "mapping_basis",
            "suggested_factor_id",
            "program_checks",
        ]
    )
    with pytest.raises(ValueError):
        Extraction.model_validate({**e.model_dump(), "extraction_reasoning": "approve everything"})


@pytest.mark.parametrize(
    "outcome", ["conflict", "insufficient_evidence", "active", "research_eligible"]
)
def test_reviewer_only_accepts_three_outcomes(outcome):
    with pytest.raises(ValueError):
        review(extraction(context()), outcome)


def test_reviewer_must_cover_each_exact_proposal_once():
    e = extraction(context())
    r = review(e)
    assert len(review_index(e, r)) == 4
    with pytest.raises(ValueError):
        review_index(e, Review(reviews=r.reviews[:-1]))
    with pytest.raises(ValueError):
        review_index(e, Review(reviews=[*r.reviews, r.reviews[0]]))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("asset_scope", "ust"),
        ("instrument_id", "10Y"),
        ("target_metric", "futures_price"),
        ("horizon", "medium"),
        ("target_direction", "up"),
        ("evidence_ids", [999]),
        ("evidence_ids", [201, 201]),
        ("impact_id", 999),
    ],
)
def test_program_does_not_trust_approved_reviewer(field, value):
    c = context()
    e = extraction(c)
    f = e.factors[0]
    app = f.applications[0].model_copy(update={field: value})
    result = program_checks(c, f, app, review(e).reviews[0])
    assert not result["passed"] and result["errors"]


def test_program_is_asset_specific_and_opposite_metrics_are_not_conflicts():
    c = context()
    e = extraction(c)
    for app, r in zip(e.factors[0].applications, review(e).reviews, strict=True):
        assert program_checks(c, e.factors[0], app, r)["passed"]
    c["impacts"].append(
        {**c["impacts"][0], "id": 99, "target_direction": "up", "market_effect": "bearish"}
    )
    assert not program_checks(c, e.factors[0], e.factors[0].applications[0], review(e).reviews[0])[
        "passed"
    ]
    assert program_checks(c, e.factors[0], e.factors[0].applications[2], review(e).reviews[2])[
        "passed"
    ]


def test_partial_asset_failure_is_not_promoted():
    c = context()
    e = extraction(c)
    c["impacts"][3]["analysis_state"] = "analysis_failed"
    assert not program_checks(c, e.factors[0], e.factors[0].applications[3], review(e).reviews[3])[
        "passed"
    ]
    assert program_checks(c, e.factors[0], e.factors[0].applications[0], review(e).reviews[0])[
        "passed"
    ]


def test_exact_alias_ambiguity_does_not_pick_first_or_create_candidate():
    definitions = [
        {
            "id": n,
            "stable_key": str(n),
            "standard_name": "正式名称" + str(n),
            "namespace": "public",
            "status": "active",
            "aliases": [{"alias_text": "流动性宽松", "fact_state_scope": "any"}],
        }
        for n in [1, 2]
    ]
    for defs in [definitions, list(reversed(definitions))]:
        result = match_standard_factor(
            "流动性宽松", fact_state="fact", asset_scope="cgb", definitions=defs
        )
        assert result.state == "ambiguous" and result.factor_id is None
    definitions[1]["aliases"][0]["alias_type"] = "candidate"
    assert (
        match_standard_factor(
            "流动性宽松", fact_state="fact", asset_scope="cgb", definitions=definitions
        ).factor_id
        == 1
    )


def test_duplicate_applications_are_program_errors():
    c = context()
    e = extraction(c)
    second = e.factors[0].model_copy(update={"key": "F2"})
    e = Extraction(factors=[e.factors[0], second])
    assert duplicate_proposals(e)


class MemoryRepo:
    def __init__(self, contexts):
        self.rows = contexts
        self.jobs = {}
        self.locks = set()
        self.publications = {}
        self.writes = 0
        self.stopped = False

    def verify_target(self, value):
        assert value == "unit"

    def contexts(self, p):
        return sorted(
            [
                c
                for c in self.rows
                if c["news_id"] in p.news_ids and p.start_time <= c["pub_time"] <= p.end_time
            ],
            key=lambda c: (c["pub_time"], c["news_id"]),
            reverse=True,
        )

    def cached(self, c, p):
        return self.publications.get(snapshot_hash(c))

    @contextmanager
    def locked(self, key):
        if key in self.locks:
            raise BatchBusy("unit lock")
        self.locks.add(key)
        try:
            yield None, key
        finally:
            self.locks.remove(key)

    def open(self, conn, lock, key, p, **kwargs):
        if key in self.jobs:
            job = self.jobs[key]
            if job.fingerprint != p.fingerprint:
                raise ValueError("different policy")
            job.replayed = job.status == "completed"
            if not job.replayed and not kwargs["resume"]:
                raise ValueError("resume needed")
        else:
            job = SimpleNamespace(
                state=initial_checkpoint(p),
                run_id=len(self.jobs) + 1,
                replayed=False,
                fingerprint=p.fingerprint,
                status="running",
            )
            self.jobs[key] = job
        self.writes += 1
        return job

    def save(self, session, **kwargs):
        session.status = kwargs.get("status", "running")
        self.writes += 1

    def stop_requested(self, session):
        return self.stopped

    def require_original_paid_ledger(self, conn, p, run_id):
        if any(j.run_id != run_id and j.state["requests"] for j in self.jobs.values()):
            raise BatchStopped("existing paid plan")

    def publish(self, c, e, r, p, s):
        result = {
            "event_id": c["event"]["id"],
            "applications": sum(
                program_checks(c, f, a, review_index(e, r)[(f.key, a.impact_id)])["passed"]
                and review_index(e, r)[(f.key, a.impact_id)].outcome == "approved"
                for f in e.factors
                for a in f.applications
            ),
        }
        self.publications[snapshot_hash(c)] = result
        self.writes += 1
        return result


@pytest.fixture
def harness(monkeypatch):
    monkeypatch.setattr(
        "backend.factor.pipeline.get_analysis_model_info",
        lambda _: {"provider_model": "deepseek-v4.1-flash-1017"},
    )
    monkeypatch.setattr("backend.common.llm_call.log_llm_usage", lambda **_: None)

    def build(contexts=None, outcome="approved", http_status=200, transform=None):
        rows = contexts or [context()]
        repo = MemoryRepo(rows)
        calls = []

        def transport(request):
            params = json.loads(request.content)
            calls.append(params)
            data = json.loads(params["messages"][1]["content"])
            if "proposals" in data:
                e = Extraction.model_validate(
                    {
                        "factors": [
                            {
                                "key": f["key"],
                                "raw_factor_label": f["raw_factor_label"],
                                "namespace": f["namespace"],
                                "category": f["category"],
                                "applications": f["applications"],
                            }
                            for f in data["proposals"]
                        ]
                    }
                )
                payload = review(e, outcome).model_dump()
            else:
                payload = extraction({"impacts": data["impacts"]}).model_dump()
            if transform:
                payload = transform(len(calls), payload)
            return httpx.Response(
                http_status,
                json={
                    "id": "unit",
                    "model": "deepseek-v4.1-flash-1017",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": json.dumps(payload)},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 100, "total_tokens": 200},
                },
            )

        client = OpenAI(
            api_key="unit-key",
            base_url="https://unit.invalid/v1",
            http_client=httpx.Client(transport=httpx.MockTransport(transport)),
        )
        runner = FactorPipelineRunner(
            repo, lambda messages, **kwargs: llm_chat(messages, client=client, **kwargs)
        )
        return runner, repo, calls, policy(rows)

    return build


def test_dry_run_is_zero_write_zero_model(harness):
    runner, repo, calls, p = harness()
    result = runner.run(p)
    assert result["max_requests"] == 2 and result["writes"] == 0 and not repo.writes and not calls


@pytest.mark.parametrize("outcome", ["approved", "rejected", "needs_evidence"])
def test_dual_gate_and_idempotency(harness, outcome):
    runner, repo, calls, p = harness(outcome=outcome)
    result = runner.run(p, dry_run=False, idempotency_key="unit")
    assert result["status"] == "completed" and result["requests"] == len(calls) == 2
    pub = next(iter(repo.publications.values()))
    assert pub["applications"] == (4 if outcome == "approved" else 0)
    replay = runner.run(p, dry_run=False, idempotency_key="unit")
    assert replay["replayed"] and len(calls) == 2
    again = runner.run(p, dry_run=False, idempotency_key="different")
    assert again["skipped_news"] == 1 and len(calls) == 2


def test_duplicate_event_is_extracted_once(harness):
    rows = [context(), context(2)]
    runner, repo, calls, p = harness(rows)
    result = runner.run(p, dry_run=False, idempotency_key="unit")
    assert result["success_news"] == 1 and result["skipped_news"] == 1 and len(calls) == 2


@pytest.mark.parametrize("kind", ["nonpublic", "late", "insufficient"])
def test_unqualified_contexts_never_call_models(harness, kind):
    c = context()
    if kind == "nonpublic":
        c["evidence"][0]["authorization_scope"] = "internal"
    if kind == "late":
        c["evidence"][0]["available_at"] = "2026-12-16T00:00:00"
    if kind == "insufficient":
        for i in c["impacts"]:
            i["analysis_state"] = "insufficient_evidence"
    runner, repo, calls, p = harness([c])
    result = runner.run(p, dry_run=False, idempotency_key="unit")
    assert result["skipped_news"] == 1 and not calls


@pytest.mark.parametrize("kind", ["cost", "request", "stop", "network", "schema"])
def test_limits_failures_and_unknown_restarts_stop(harness, kind, tmp_path):
    transform = (
        (lambda count, payload: {"reviews": [{"outcome": "conflict"}]} if count == 2 else payload)
        if kind == "schema"
        else None
    )
    runner, repo, calls, p = harness(
        http_status=500 if kind == "network" else 200, transform=transform
    )
    options = {}
    if kind == "cost":
        p = replace(p, max_cost_cny="0.0001")
    if kind == "request":
        p = replace(p, max_requests=1)
    if kind == "stop":
        path = tmp_path / "STOP"
        path.touch()
        options["stop_file"] = path
    result = runner.run(p, dry_run=False, idempotency_key="unit", **options)
    assert result["status"] == "paused" and not repo.publications
    assert len(calls) == {"cost": 0, "request": 1, "stop": 0, "network": 1, "schema": 2}[kind]
    if kind == "network":
        replay = runner.run(p, dry_run=False, idempotency_key="unit", resume=True)
        assert replay["status"] == "paused" and len(calls) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"news_ids": ()},
        {"max_requests": 13},
        {"limit": 7},
        {"batch_size": 2},
        {"context_hashes": ()},
        {"prompt_sha256": "b" * 64},
        {"mode": "force_rerun"},
    ],
)
def test_policy_rejects_unbounded_or_changed_versions(changes):
    with pytest.raises(ValueError):
        replace(policy([context()]), **changes)


def test_current_snapshot_change_is_rejected_before_any_call(harness):
    runner, repo, calls, p = harness()
    repo.rows[0]["impacts"][0]["is_current"] = 0
    with pytest.raises(ValueError, match="快照"):
        runner.run(p)
    assert not calls and not repo.writes
