"""查询策略研究能力与回测资格，管理策略版本、执行尝试和结果。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend.common.api_response import ok
from backend.config.config import API_PREFIX, AUTH_ENABLED
from backend.repositories.strategy_execution_repository import StrategyExecutionRepository
from backend.repositories.strategy_research_repository import StrategyResearchRepository
from backend.research.platform_readiness import FeatureDisabledError
from backend.research.source_binding import (
    ResearchSourceRequest,
    SourceReadUnavailable,
    SourceResearchLoader,
    SourceVersionConflict,
)
from backend.strategy.p7_contracts import (
    BacktestEvidence,
    ExecutionClass,
    IntelligenceReference,
    StrategyInstrumentCapability,
    StrategyRequirement,
)
from backend.strategy.p7_sandbox import DevelopmentRunRequest, generate_threshold_strategy
from backend.strategy.p7_service import (
    assess_backtest,
    build_intelligence_package,
    content_hash,
    get_capability,
    list_capabilities,
    preflight,
    validate_capability_transition,
)
from backend.strategy.source_assessment import assess_backtest_from_source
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
    market_source: ResearchSourceRequest | None = None


class StrategyVersionRequest(BaseModel):
    intelligence_package_version: str
    code: str = ""
    confirmed: bool = False


class LocalGenerationRequest(BaseModel):
    intelligence_package_version: str
    upper_threshold: Decimal = Field(gt=0, le=1000000)
    lower_threshold: Decimal = Field(gt=0, le=1000000)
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
    try:
        return ok(_repository().create_requirement(_owner(request), body))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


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


# 根据持久化需求重建情报输入，核对目标标的和可见时点后保存。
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
    try:
        return ok(
            _repository().save_intelligence_package(
                owner, requirement_id, package.model_dump(mode="json")
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# 从所属需求和保存的情报生成策略版本，重新检查能力和代码状态。
@router.post("/requirements/{requirement_id}/versions")
def create_strategy_version(request: Request, requirement_id: int, body: StrategyVersionRequest):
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
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return ok(result)


# 绑定已保存的版本及执行环境，记录尝试与幂等键，后续结果需要独立执行证据。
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
    # 声明运行限制无法证明策略已执行，此入口未连接外部执行器。
    allowed = False
    decision["allowed"] = False
    decision["business_status"] = "blocked"
    decision["reasons"] = [*decision["reasons"], "registered_executor_required"]
    attempt = repository.create_attempt(
        owner,
        version_id,
        {
            **body.model_dump(mode="json"),
            "status": "queued" if allowed else "rejected",
            "failure_reason": None if allowed else "；".join(decision["reasons"]),
        },
    )
    return ok(
        {
            "attempt": attempt,
            "preflight": {
                **decision,
                "capability": decision["capability"].model_dump(mode="json"),
            },
        }
    )


@router.get("/versions/{version_id}/attempts")
def list_execution_attempts(request: Request, version_id: str):
    owner = _owner(request)
    repository = _repository()
    if not repository.get_version(owner, version_id):
        raise HTTPException(status_code=404, detail="Strategy version not found")
    return ok({"items": repository.list_attempts(owner, version_id)})


# 此入口只核对任务归属，拒绝将客户端提交的结果当作执行器凭据。
@router.post("/attempts/{attempt_id}/complete")
def complete_execution_attempt(request: Request, attempt_id: str, evidence: BacktestEvidence):
    owner = _owner(request)
    repository = _repository()
    attempt = repository.get_attempt(owner, attempt_id)
    if not attempt:
        raise HTTPException(status_code=404, detail="Execution attempt not found")
    raise HTTPException(
        status_code=409, detail="execution_evidence_must_be_recorded_by_registered_executor"
    )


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


# 绑定行情时同步核对来源版本，再检查回测的成交和结算依据。
@router.post("/backtest-results/assess")
def backtest_result_assessment(body: BacktestAssessmentRequest):
    if body.market_source is not None:
        try:
            data = SourceResearchLoader().load(body.market_source, require_pin=True)
            assessment = assess_backtest_from_source(
                get_capability(body.instrument_code), body.execution_class, body.evidence, data,
            )
            return ok({**assessment.model_dump(mode="json"), "source_binding": data.header()})
        except SourceVersionConflict as exc:
            raise HTTPException(409, "行情版本发生变化，请重新核验") from exc
        except (FeatureDisabledError, SourceReadUnavailable) as exc:
            raise HTTPException(503, "回测研究暂不可用") from exc
        except ValueError as exc:
            raise HTTPException(422, "回测标的、区间或行情证据不一致") from exc
    assessment = assess_backtest(
        get_capability(body.instrument_code), body.execution_class, body.evidence
    )
    return ok(assessment.model_dump(mode="json"))


# 明确返回当前可执行的受限信号语言、测试环境和禁止的操作。
@router.get("/sandbox-policy")
def sandbox_policy():
    return ok(
        {
            "policy_version": "p7-sandbox-v2",
            "available_executor": "p7-signal-dsl-v1",
            "arbitrary_python_execution": "blocked",
            "execution_scope": "development_test_on_test_database_only",
            "resource_enforcement": "bounded_AST_quotes_orders_steps_and_deadline; not_OS_process_isolation",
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


# 根据给定阈值生成受限信号表达式，校验通过后才返回可用代码。
@router.post("/requirements/{requirement_id}/generate-local")
def generate_local_strategy(request: Request, requirement_id: int, body: LocalGenerationRequest):
    try:
        code = generate_threshold_strategy(body.upper_threshold, body.lower_threshold)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return create_strategy_version(
        request,
        requirement_id,
        StrategyVersionRequest(
            intelligence_package_version=body.intelligence_package_version,
            code=code,
            confirmed=body.confirmed,
        ),
    )


@router.get("/versions/{version_id}")
def get_strategy_version(request: Request, version_id: str):
    version = _repository().get_version(_owner(request), version_id)
    if not version:
        raise HTTPException(status_code=404, detail="strategy version not found")
    return ok(version)


# 仅在测试数据范围内执行本地策略，保存可复查的输入与结果。
@router.post("/versions/{version_id}/development-runs")
def execute_development_strategy(request: Request, version_id: str, body: DevelopmentRunRequest):
    try:
        return ok(
            StrategyExecutionRepository.from_environment().run_development(
                _owner(request),
                version_id,
                body,
            )
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
