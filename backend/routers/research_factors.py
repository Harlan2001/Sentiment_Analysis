"""P3 多资产因子研究与治理 API。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Body, HTTPException, Query, Request
from pydantic import BaseModel, Field

from backend.common.api_response import ok
from backend.config.config import API_PREFIX
from backend.factor.research_factor import (
    APPLICATION_STATUSES,
    FactorRuleError,
    build_review_input,
    match_standard_factor,
    validate_namespace,
    validate_review_decision,
    validate_transmission,
)
from backend.repositories.base import RepositoryError
from backend.repositories.research_factor_repository import (
    ResearchFactorConflict,
    ResearchFactorRepository,
)

router = APIRouter(prefix=f"{API_PREFIX}/research-factors", tags=["research-factors"])


def _repository() -> ResearchFactorRepository:
    return ResearchFactorRepository.from_environment()


def _research_id(value: str) -> int:
    raw = value[2:] if value.startswith("r-") else value
    if not raw.isdigit():
        raise HTTPException(status_code=400, detail="因子ID无效")
    return int(raw)


def _actor(request: Request) -> str:
    return str(getattr(request.state, "username", None) or "admin")


def _require_admin(request: Request) -> None:
    role = str(getattr(request.state, "role", "admin"))
    if role != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可以变更因子治理状态")


def _raise_domain(exc: Exception) -> None:
    if isinstance(exc, RepositoryError):
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if isinstance(exc, FactorRuleError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    raise exc


class ExtractionPayload(BaseModel):
    event_id: int
    impact_assessment_id: int | None = None
    raw_factor_label: str = Field(min_length=1, max_length=255)
    raw_category: str = Field(min_length=1, max_length=64)
    namespace: str
    factor_type: str = "conceptual"
    fact_state: str
    mapping_version: str = "p3-v1"
    asset_scope: Literal["cgb", "credit", "futures", "ust"]
    instrument_id: str = "ALL"
    target_metric: str
    target_direction: str | None = None
    market_effect: str | None = None
    horizon: str
    strength: float | None = Field(default=None, ge=0, le=1)
    confidence: float | None = Field(default=None, ge=0, le=1)
    driver: str | None = None
    model_name: str
    prompt_version: str
    evidence_ids: list[int] = Field(default_factory=list)
    event_time: str | None = None
    available_at: str


class ReviewPayload(BaseModel):
    extraction: dict[str, Any]
    decision: dict[str, Any]
    program_checks: dict[str, Any]
    reviewer_model: str
    prompt_version: str


class LifecyclePayload(BaseModel):
    target_status: str
    reason: str = Field(min_length=1)
    evidence_ids: list[int] = Field(default_factory=list)
    merged_into_factor_id: int | None = None


class ApplicationPayload(BaseModel):
    asset_scope: Literal["cgb", "credit", "futures", "ust"]
    instrument_id: str = "ALL"
    target_metric: str
    horizon: str
    application_status: str
    research_eligible: bool = True
    validation_eligible: bool = False
    forecast_eligible: bool = False
    strategy_eligible: bool = False
    limitations: list[str] = Field(default_factory=list)
    evidence_ids: list[int] = Field(default_factory=list)


class TransmissionPayload(BaseModel):
    event_id: int | None = None
    target_factor_id: int | None = None
    source_asset_scope: Literal["cgb", "credit", "futures", "ust"]
    source_metric: str
    target_asset_scope: Literal["cgb", "credit", "futures", "ust"]
    target_metric: str
    relation_type: str
    inference_type: str
    mechanism: str
    horizon: str
    conditions: list[str] = Field(default_factory=list)
    evidence_ids: list[int] = Field(default_factory=list)
    uncertainty: str | None = None
    validation_status: str = "hypothesis"


@router.get("")
def list_factors(
    asset_scope: str | None = Query(None, pattern="^(cgb|credit|futures|ust)$"),
    scope_type: str | None = Query(None, pattern="^(public|asset_specific)$"),
    category: str | None = Query(None, max_length=64),
    keyword: str | None = Query(None, max_length=100),
    status: str | None = Query(None, max_length=32),
):
    return ok(
        {
            "factors": _repository().list_factors(
                asset_scope=asset_scope,
                scope_type=scope_type,
                category=category,
                keyword=keyword,
                status=status,
            )
        }
    )


@router.get("/{factor_id}")
def get_factor(factor_id: str):
    factor = _repository().get_factor(_research_id(factor_id))
    if not factor:
        raise HTTPException(status_code=404, detail="因子不存在")
    return ok(factor)


@router.post("/extractions")
def save_extraction(request: Request, payload: ExtractionPayload = Body(...)):
    _require_admin(request)
    try:
        validate_namespace(payload.namespace, payload.asset_scope)
        repository = _repository()
        mapping = match_standard_factor(
            payload.raw_factor_label,
            fact_state=payload.fact_state,
            asset_scope=payload.asset_scope,
            definitions=repository.load_matchable_definitions(),
        )
        data = payload.model_dump()
        if mapping.state == "ambiguous":
            raise ResearchFactorConflict("正式定义或别名存在歧义，需补充证据，不创建新候选")
        data.update(
            factor_id=mapping.factor_id,
            mapping_state=mapping.state,
            mapping_basis=mapping.mapping_basis,
        )
        return ok(repository.create_candidate_from_event(data))
    except (RepositoryError, FactorRuleError) as exc:
        _raise_domain(exc)


@router.post("/{factor_id}/reviews")
def review_factor(request: Request, factor_id: str, payload: ReviewPayload):
    _require_admin(request)
    valid, errors = validate_review_decision(payload.decision)
    if not valid:
        raise HTTPException(status_code=422, detail=errors)
    checks = dict(payload.program_checks)
    checks["passed"] = False
    checks["errors"] = ["提交的审核仅作记录，需服务端独立流水线重新校验"]
    if errors:
        checks["errors"] = [*list(checks.get("errors") or []), *errors]
    isolated = build_review_input(payload.extraction)
    try:
        result = _repository().save_review(
            _research_id(factor_id),
            int(payload.extraction["id"]),
            isolated_input=isolated,
            decision=payload.decision,
            program_checks=checks,
            reviewer_model=payload.reviewer_model,
            prompt_version=payload.prompt_version,
        )
    except (RepositoryError, FactorRuleError) as exc:
        _raise_domain(exc)
    return ok(result)


@router.post("/{factor_id}/lifecycle")
def change_lifecycle(request: Request, factor_id: str, payload: LifecyclePayload):
    _require_admin(request)
    try:
        result = _repository().change_status(
            _research_id(factor_id),
            payload.target_status,
            reason=payload.reason,
            evidence_ids=payload.evidence_ids,
            actor=_actor(request),
            merged_into_factor_id=payload.merged_into_factor_id,
        )
    except (RepositoryError, FactorRuleError) as exc:
        _raise_domain(exc)
    return ok(result)


@router.put("/{factor_id}/applications")
def upsert_application(request: Request, factor_id: str, payload: ApplicationPayload):
    _require_admin(request)
    if payload.validation_eligible or payload.forecast_eligible or payload.strategy_eligible:
        raise HTTPException(status_code=422, detail="P3 初始仅允许研究资格，后续资格须通过正式评估")
    if payload.application_status not in APPLICATION_STATUSES:
        raise HTTPException(status_code=422, detail="应用状态无效")
    data = payload.model_dump()
    data["updated_by"] = _actor(request)
    try:
        validate_namespace("public", payload.asset_scope)
        result = _repository().upsert_application(_research_id(factor_id), data)
    except (RepositoryError, FactorRuleError) as exc:
        _raise_domain(exc)
    return ok(result)


@router.post("/{factor_id}/transmissions")
def add_transmission(request: Request, factor_id: str, payload: TransmissionPayload):
    _require_admin(request)
    data = payload.model_dump()
    try:
        validate_transmission(data)
        result = _repository().add_transmission(_research_id(factor_id), data)
    except (RepositoryError, FactorRuleError) as exc:
        _raise_domain(exc)
    return ok(result)
