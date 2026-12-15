"""Event-level extraction and independent review; model fields cannot grant eligibility."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.event_analysis.contracts import AssetImpact
from backend.factor.research_factor import (
    find_direct_conflicts,
    normalize_label,
    validate_namespace,
)

PIPELINE_VERSION = "p3-factor-pipeline-v1"
EXTRACT_VERSION = "factor-extract-v2"
REVIEW_VERSION = "factor-review-v2"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ProposedApplication(StrictModel):
    impact_id: int = Field(gt=0)
    asset_scope: Literal["cgb", "credit", "futures", "ust"]
    instrument_id: str = Field(min_length=1, max_length=64)
    target_metric: str = Field(min_length=1, max_length=64)
    horizon: str = Field(min_length=1, max_length=32)
    target_direction: Literal["up", "down"]
    evidence_ids: list[int] = Field(min_length=1, max_length=8)


class ProposedFactor(StrictModel):
    key: str = Field(pattern=r"^F[1-2]$")
    raw_factor_label: str = Field(min_length=2, max_length=100)
    namespace: str = Field(min_length=1, max_length=64)
    category: str = Field(min_length=1, max_length=64)
    applications: list[ProposedApplication] = Field(min_length=1, max_length=4)

    @field_validator("namespace")
    @classmethod
    def namespace_valid(cls, value):
        validate_namespace(value)
        return value


class Extraction(StrictModel):
    factors: list[ProposedFactor] = Field(max_length=2)

    @model_validator(mode="after")
    def unique_keys(self):
        if len({f.key for f in self.factors}) != len(self.factors):
            raise ValueError("候选 key 必须唯一")
        return self


class ReviewedApplication(StrictModel):
    candidate_key: str
    impact_id: int = Field(gt=0)
    outcome: Literal["approved", "rejected", "needs_evidence"]
    reason: str = Field(min_length=1, max_length=500)
    evidence_ids: list[int] = Field(max_length=8)


class Review(StrictModel):
    reviews: list[ReviewedApplication] = Field(max_length=8)


def snapshot_hash(context: dict) -> str:
    # A news reprint is not another event. Bind the current event/evidence/impact versions.
    return hashlib.sha256(
        json.dumps(
            {k: context[k] for k in ["event", "evidence", "impacts"]},
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        ).encode()
    ).hexdigest()


def review_input(context: dict, extraction: Extraction) -> dict:
    return {
        "event": context["event"],
        "evidence": context["evidence"],
        "current_impacts": context["impacts"],
        "proposals": [
            {
                "key": f.key,
                "raw_factor_label": f.raw_factor_label,
                "category": f.category,
                "namespace": f.namespace,
                "applications": [a.model_dump() for a in f.applications],
            }
            for f in extraction.factors
        ],
    }


def review_index(extraction: Extraction, review: Review) -> dict:
    expected = [(f.key, a.impact_id) for f in extraction.factors for a in f.applications]
    actual = [(r.candidate_key, r.impact_id) for r in review.reviews]
    if (
        len(expected) != len(set(expected))
        or len(actual) != len(set(actual))
        or set(actual) != set(expected)
    ):
        raise ValueError("reviewer 必须独立覆盖每个候选应用，不允许遗漏、重复或新增")
    return {(r.candidate_key, r.impact_id): r for r in review.reviews}


def program_checks(
    context: dict,
    factor: ProposedFactor,
    app: ProposedApplication,
    reviewer: ReviewedApplication,
    *,
    duplicate=False,
) -> dict:
    errors = []
    if len(set(app.evidence_ids)) != len(app.evidence_ids) or len(
        set(reviewer.evidence_ids)
    ) != len(reviewer.evidence_ids):
        errors.append("证据ID重复")
    try:
        validate_namespace(factor.namespace, app.asset_scope)
    except ValueError as exc:
        errors.append(str(exc))
    source = next((i for i in context["impacts"] if int(i["id"]) == app.impact_id), None)
    evidence = {
        int(e["id"]) for e in context["evidence"] if e.get("authorization_scope") == "public"
    }
    if source is None:
        errors.append("impact 不属于当前事件版本")
    else:
        for field in [
            "asset_scope",
            "instrument_id",
            "target_metric",
            "horizon",
            "target_direction",
        ]:
            if getattr(app, field) != source.get(field):
                errors.append(field + " 与 current P2 不一致")
        if source.get("analysis_state") != "impact_identified" or source.get(
            "target_direction"
        ) not in {"up", "down"}:
            errors.append("当前资产没有有方向的合格影响")
        allowed = set(source.get("evidence_ids") or []) & evidence
        if not set(app.evidence_ids) <= allowed or not app.evidence_ids:
            errors.append("提取引用未获授权或无效的证据")
        if reviewer.outcome == "approved" and (
            not reviewer.evidence_ids or not set(reviewer.evidence_ids) <= set(app.evidence_ids)
        ):
            errors.append("reviewer 未引用本应用证据")
        try:
            AssetImpact.from_payload(
                app.asset_scope,
                {**source, "evidence_refs": ["E" + str(e) for e in source.get("evidence_ids", [])]},
            )
        except ValueError:
            errors.append("P2 金融契约不合格")
        expected = {
            "cgb": "yield",
            "credit": "credit_spread",
            "futures": "futures_price",
            "ust": "yield",
        }
        if app.target_metric != expected[app.asset_scope]:
            errors.append("指标口径不合格")
        conflicts = find_direct_conflicts(context["impacts"])
        if any(app.impact_id in pair for pair in conflicts):
            errors.append("同资产标的指标周期存在相反方向")
    if duplicate:
        errors.append("重复因子应用")
    return {
        "passed": not errors,
        "errors": errors,
        "pipeline_version": PIPELINE_VERSION,
        "context_sha256": snapshot_hash(context),
        "reviewer_approved": reviewer.outcome == "approved",
    }


def duplicate_proposals(extraction: Extraction) -> set:
    counts = Counter(
        (normalize_label(f.raw_factor_label), a.impact_id)
        for f in extraction.factors
        for a in f.applications
    )
    return {key for key, value in counts.items() if value > 1}
