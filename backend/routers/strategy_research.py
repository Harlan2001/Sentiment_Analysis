"""P7 deterministic strategy capability and formal-backtest gates."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend.common.api_response import ok
from backend.config.config import API_PREFIX, AUTH_ENABLED
from backend.repositories.strategy_research_repository import StrategyResearchRepository
from backend.strategy.p7_contracts import (
    BacktestEvidence,
    ExecutionClass,
    IntelligenceReference,
    StrategyInstrumentCapability,
    StrategyRequirement,
)
from backend.strategy.p7_service import (
    assess_backtest,
    build_intelligence_package,
    content_hash,
    get_capability,
    list_capabilities,
    preflight,
    validate_capability_transition,
)
from backend.strategy.strategy_code_review import review_generated_code

router = APIRouter(prefix=f"{API_PREFIX}/research/strategies", tags=["strategy-research"])


class PreflightRequest(BaseModel):
    instrument_code: str
    execution_class: ExecutionClass = ExecutionClass.FORMAL


class IntelligencePackageRequest(BaseModel):
    requirement: StrategyRequirement
    references: list[IntelligenceReference] = Field(default_factory=list)
    data_cutoff: datetime
    token_budget: int = Field(default=6000, ge=500, le=30000)


class BacktestAssessmentRequest(BaseModel):
    instrument_code: str
    execution_class: ExecutionClass
    evidence: BacktestEvidence


class StrategyVersionRequest(BaseModel):
    intelligence_package_version: str
    code: str = ""
    confirmed: bool = False


class AttemptRequest(BaseModel):
    execution_class: ExecutionClass
    idempotency_key: str = Field(min_length=8, max_length=128)
    sandbox_profile: str = "p7-untrusted-python-v1"
    network_policy: str = Field(default="deny_all", pattern="^(deny_all|dream_only)$")
    timeout_seconds: int = Field(default=900, ge=1, le=3600)
    memory_limit_mb: int = Field(default=1024, ge=64, le=8192)


def _owner(request: Request) -> str:
    if AUTH_ENABLED:
        username = getattr(request.state, "username", None)
        if not username:
            raise HTTPException(status_code=401, detail="Sign in to access strategy research")
        return str(username)
    return "admin"


def _repository() -> StrategyResearchRepository:
    return StrategyResearchRepository.from_environment()


@router.get("/capabilities")
def capabilities():
    return ok({"items": [item.model_dump(mode="json") for item in list_capabilities()]})


@router.get("/capabilities/{instrument_code}")
def capability_detail(instrument_code: str):
    return ok(get_capability(instrument_code).model_dump(mode="json"))


@router.post("/capability-transitions/validate")
def validate_transition(candidate: StrategyInstrumentCapability):
    errors = validate_capability_transition(candidate)
    return ok({"valid": not errors, "errors": errors})


@router.post("/preflight")
def strategy_preflight(body: PreflightRequest):
    decision = preflight(body.instrument_code, body.execution_class)
    decision["capability"] = decision["capability"].model_dump(mode="json")
    return ok(decision)


@router.post("/intelligence-packages/preview")
def intelligence_package_preview(body: IntelligencePackageRequest):
    package = build_intelligence_package(
        body.requirement,
        body.references,
        data_cutoff=body.data_cutoff,
        token_budget=body.token_budget,
    )
    return ok(package.model_dump(mode="json"))


@router.post("/requirements")
def create_requirement(request: Request, body: StrategyRequirement):
    capability = get_capability(body.instrument_code)
    if capability.asset_scope != body.asset_scope:
        raise HTTPException(status_code=422, detail="策略需求的资产类型与标的能力登记不一致")
    return ok(_repository().create_requirement(_owner(request), body))


@router.get("/requirements/{requirement_id}")
def get_requirement(request: Request, requirement_id: int):
    record = _repository().get_requirement(_owner(request), requirement_id)
    if not record:
        raise HTTPException(status_code=404, detail="Strategy requirement not found")
    return ok(record)


@router.get("/requirements/{requirement_id}/versions")
def list_strategy_versions(request: Request, requirement_id: int):
    owner = _owner(request)
    repository = _repository()
    if not repository.get_requirement(owner, requirement_id):
        raise HTTPException(status_code=404, detail="Strategy requirement not found")
    return ok({"items": repository.list_versions(owner, requirement_id)})


@router.post("/requirements/{requirement_id}/intelligence-packages")
def save_intelligence_package(
    request: Request, requirement_id: int, body: IntelligencePackageRequest
):
    owner = _owner(request)
    record = _repository().get_requirement(owner, requirement_id)
    if not record:
        raise HTTPException(status_code=404, detail="Strategy requirement not found")
    if body.requirement.instrument_code != record["instrument_code"]:
        raise HTTPException(status_code=422, detail="情报包标的与已保存策略需求不一致")
    package = build_intelligence_package(
        body.requirement,
        body.references,
        data_cutoff=body.data_cutoff,
        token_budget=body.token_budget,
    )
    return ok(
        _repository().save_intelligence_package(
            owner, requirement_id, package.model_dump(mode="json")
        )
    )

@router.post("/requirements/{requirement_id}/versions")
def create_strategy_version(
    request: Request, requirement_id: int, body: StrategyVersionRequest
):
    owner = _owner(request)
    repository = _repository()
    record = repository.get_requirement(owner, requirement_id)
    if not record:
        raise HTTPException(status_code=404, detail="Strategy requirement not found")
    requirement = StrategyRequirement.model_validate(record["requirement_json"])
    if not repository.get_intelligence_package(
        owner, requirement_id, body.intelligence_package_version
    ):
        raise HTTPException(status_code=422, detail="研究情报包版本不存在或不属于当前策略需求")
    if body.confirmed and not body.code.strip():
        raise HTTPException(status_code=422, detail="候选策略代码尚不可审阅，不能确认业务策略版本")
    if body.code:
        review = review_generated_code(body.code)
        review_state = "passed" if review.ok else "rejected"
        review_details = [item for item in (review.reason, review.evidence) if item]
    else:
        review_state = "not_available_before_external_execution"
        review_details = ["当前外部链路在执行前不返回代码，不能虚构本地预执行审核"]
    if body.confirmed and review_state == "rejected":
        raise HTTPException(status_code=422, detail="代码审核未通过，不能确认策略版本")
    version_hash = content_hash(requirement, body.intelligence_package_version, body.code)
    try:
        result = repository.create_version(
            owner,
            requirement_id,
            package_version=body.intelligence_package_version,
            content_hash=version_hash,
            code=body.code,
            code_review_state=review_state,
            code_review_details=review_details,
            confirmed=body.confirmed,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ok(result)


@router.post("/versions/{version_id}/attempts")
def create_execution_attempt(request: Request, version_id: str, body: AttemptRequest):
    owner = _owner(request)
    repository = _repository()
    version = repository.get_version(owner, version_id)
    if not version:
        raise HTTPException(status_code=404, detail="Strategy version not found")
    if version["lifecycle_state"] != "confirmed":
        raise HTTPException(status_code=409, detail="策略业务版本尚未确认，不能执行")
    decision = preflight(version["instrument_code"], body.execution_class)
    allowed = bool(decision["allowed"])
    attempt = repository.create_attempt(
        owner,
        version_id,
        {
            **body.model_dump(mode="json"),
            "status": "queued" if allowed else "rejected",
            "failure_reason": None if allowed else "；".join(decision["reasons"]),
        },
    )
    return ok({"attempt": attempt, "preflight": {
        **decision,
        "capability": decision["capability"].model_dump(mode="json"),
    }})


@router.get("/versions/{version_id}/attempts")
def list_execution_attempts(request: Request, version_id: str):
    owner = _owner(request)
    repository = _repository()
    if not repository.get_version(owner, version_id):
        raise HTTPException(status_code=404, detail="Strategy version not found")
    return ok({"items": repository.list_attempts(owner, version_id)})


@router.post("/attempts/{attempt_id}/complete")
def complete_execution_attempt(request: Request, attempt_id: str, evidence: BacktestEvidence):
    owner = _owner(request)
    repository = _repository()
    attempt = repository.get_attempt(owner, attempt_id)
    if not attempt:
        raise HTTPException(status_code=404, detail="Execution attempt not found")
    if attempt["status"] == "rejected":
        raise HTTPException(status_code=409, detail="能力预检已拒绝该执行尝试")
    assessment = assess_backtest(
        get_capability(attempt["instrument_code"]),
        ExecutionClass(attempt["execution_class"]),
        evidence,
    )
    return ok(repository.complete_attempt(owner, attempt_id, evidence, assessment))


@router.get("/attempts/{attempt_id}/result")
def get_execution_result(request: Request, attempt_id: str):
    owner = _owner(request)
    repository = _repository()
    if not repository.get_attempt(owner, attempt_id):
        raise HTTPException(status_code=404, detail="Execution attempt not found")
    result = repository.get_result(owner, attempt_id)
    if not result:
        raise HTTPException(status_code=404, detail="Backtest result not found")
    return ok(result)


@router.post("/backtest-results/assess")
def backtest_result_assessment(body: BacktestAssessmentRequest):
    assessment = assess_backtest(
        get_capability(body.instrument_code), body.execution_class, body.evidence
    )
    return ok(assessment.model_dump(mode="json"))


@router.get("/sandbox-policy")
def sandbox_policy():
    return ok(
        {
            "policy_version": "p7-sandbox-v1",
            "generated_code_untrusted": True,
            "filesystem": "deny",
            "environment_variables": "deny",
            "secrets": "deny",
            "other_user_data": "deny",
            "network_default": "deny",
            "allowed_network_profiles": ["deny_all", "dream_only"],
            "external_execution_requires_confirmation": True,
            "formal_execution_requires_capability": "formal_research_backtest",
            "idempotency_guarantee": "at_least_once_with_deduplication; external exactly-once is not promised",
        }
    )
