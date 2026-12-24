"""P6 multi-asset portfolio validation, risk, and scenario APIs."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from backend.common.api_response import ok
from backend.config.config import API_PREFIX
from backend.portfolio.p6_contracts import (
    InputSource,
    PortfolioMode,
    PortfolioPositionsContract,
    ResearchPositionContract,
    RiskParameterSnapshot,
    ScenarioDefinition,
)
from backend.portfolio.p6_risk import calculate_portfolio_risk
from backend.portfolio.p6_scenario import run_scenario
from backend.portfolio.source_risk import calculate_risk_from_sources
from backend.repositories.portfolio_research_repository import PortfolioResearchRepository
from backend.research.platform_readiness import FeatureDisabledError
from backend.research.source_binding import (
    ResearchSourceRequest,
    SourceBindingError,
    SourceReadUnavailable,
    SourceResearchLoader,
    SourceVersionConflict,
)
from backend.routers.workbench_helpers import raise_repository_error

router = APIRouter(prefix=f"{API_PREFIX}/research/portfolios", tags=["portfolio-research"])


class RiskCalculationRequest(BaseModel):
    portfolio_contract: PortfolioPositionsContract
    valuation_as_of: datetime
    risk_parameters: list[RiskParameterSnapshot] = Field(max_length=5000)
    parameter_snapshot_id: str = Field(min_length=1, max_length=128)
    market_sources: dict[str, ResearchSourceRequest] | None = Field(default=None, min_length=1, max_length=32)


class ScenarioRunRequest(BaseModel):
    portfolio_version: int = Field(ge=1)
    valuation_as_of: datetime
    scenario: ScenarioDefinition
    risk_run_id: str = Field(min_length=1, max_length=36)
    risk_parameter_snapshot_id: str = Field(min_length=1, max_length=128)


class PortfolioProfileRequest(BaseModel):
    expected_version: int = Field(ge=1)
    mode: PortfolioMode
    base_currency: str = Field(min_length=3, max_length=3)
    hypothetical_capital: Decimal | None = Field(default=None, gt=0)
    input_source: InputSource = InputSource.MANUAL


class PositionSaveRequest(BaseModel):
    expected_version: int = Field(ge=1)
    position: ResearchPositionContract


def _repository() -> PortfolioResearchRepository:
    return PortfolioResearchRepository.from_environment()


@router.get("/{portfolio_id}")
def get_portfolio_contract(request: Request, portfolio_id: str):
    try:
        return ok(_repository().get_contract(request.state.username, portfolio_id))
    except Exception as exc:
        raise_repository_error(exc)


@router.put("/{portfolio_id}/profile")
def save_portfolio_profile(request: Request, portfolio_id: str, body: PortfolioProfileRequest):
    try:
        return ok(_repository().save_profile(
            request.state.username, portfolio_id, expected_version=body.expected_version,
            profile=body.model_dump(exclude={"expected_version"}, mode="json"),
        ))
    except Exception as exc:
        raise_repository_error(exc)


@router.post("/{portfolio_id}/positions", status_code=201)
def add_position(request: Request, portfolio_id: str, body: PositionSaveRequest):
    try:
        if body.position.id is not None:
            raise HTTPException(status_code=400, detail="new position id is assigned by the server")
        return ok(_repository().add_position(
            request.state.username, portfolio_id, expected_version=body.expected_version,
            position=body.position.model_dump(exclude={"id", "version"}, mode="json"),
        ))
    except HTTPException:
        raise
    except Exception as exc:
        raise_repository_error(exc)


@router.put("/{portfolio_id}/positions/{position_id}")
def update_position(request: Request, portfolio_id: str, position_id: str, body: PositionSaveRequest):
    try:
        if body.position.id is not None and str(body.position.id) != position_id:
            raise HTTPException(status_code=400, detail="position_id does not match body")
        return ok(_repository().update_position(
            request.state.username, portfolio_id, position_id,
            expected_version=body.expected_version,
            changes=body.position.model_dump(exclude={"id", "version"}, mode="json"),
        ))
    except HTTPException:
        raise
    except Exception as exc:
        raise_repository_error(exc)


@router.delete("/{portfolio_id}/positions/{position_id}")
def delete_position(request: Request, portfolio_id: str, position_id: str, expected_version: int = Query(ge=1)):
    try:
        return ok(_repository().delete_position(
            request.state.username, portfolio_id, position_id,
            expected_version=expected_version,
        ))
    except Exception as exc:
        raise_repository_error(exc)


@router.get("/{portfolio_id}/versions")
def list_portfolio_versions(request: Request, portfolio_id: str):
    try:
        return ok(_repository().list_versions(request.state.username, portfolio_id))
    except Exception as exc:
        raise_repository_error(exc)


@router.get("/{portfolio_id}/runs")
def list_portfolio_runs(request: Request, portfolio_id: str):
    try:
        return ok(_repository().list_run_history(request.state.username, portfolio_id))
    except Exception as exc:
        raise_repository_error(exc)


@router.post("/{portfolio_id}/risk-calculations")
def calculate_risk(request: Request, portfolio_id: str, body: RiskCalculationRequest):
    contract_id = body.portfolio_contract.portfolio.id
    if contract_id is not None and contract_id != portfolio_id:
        raise HTTPException(status_code=400, detail="portfolio_id does not match contract")
    body.portfolio_contract.portfolio.id = portfolio_id
    try:
        repository = _repository()
        stored = repository.get_contract(request.state.username, portfolio_id)
        if int(stored["portfolio"]["version"]) != body.portfolio_contract.portfolio.version:
            raise HTTPException(status_code=409, detail="portfolio version changed; refresh before calculation")
        canonical_contract = PortfolioPositionsContract.model_validate(stored)
        if body.market_sources is None:
            response = calculate_portfolio_risk(
                canonical_contract, body.risk_parameters, valuation_as_of=body.valuation_as_of,
            )
            binding_headers = None
        else:
            expected = {str(p.id) for p in canonical_contract.positions}
            if set(body.market_sources) != expected:
                raise HTTPException(422, "行情绑定必须覆盖当前持仓，且不得引用其他持仓")
            loader, cache, bindings = SourceResearchLoader(), {}, {}
            for position_id, source in body.market_sources.items():
                key = source.model_dump_json()
                if key not in cache:
                    cache[key] = loader.load(source, require_pin=True)
                bindings[position_id] = cache[key]
            response = calculate_risk_from_sources(
                canonical_contract, body.risk_parameters, bindings,
                valuation_as_of=body.valuation_as_of,
            )
            binding_headers = {key: data.header() for key, data in bindings.items()}
        run_id = repository.save_risk_run(
            request.state.username, portfolio_id, response, body.parameter_snapshot_id
        )
        payload = response.model_dump(mode="json")
        payload["run_id"] = run_id
        if binding_headers is not None:
            payload["source_bindings"] = binding_headers
        return ok(payload)
    except HTTPException:
        raise
    except SourceVersionConflict as exc:
        raise HTTPException(409, "行情版本发生变化，请重新核验") from exc
    except SourceBindingError as exc:
        raise HTTPException(422, "持仓或风险参数与行情版本不一致") from exc
    except (FeatureDisabledError, SourceReadUnavailable) as exc:
        raise HTTPException(503, "组合研究暂不可用") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise_repository_error(exc)


@router.post("/{portfolio_id}/scenario-runs")
def calculate_scenario(request: Request, portfolio_id: str, body: ScenarioRunRequest):
    try:
        repository = _repository()
        stored = repository.get_contract(request.state.username, portfolio_id)
        if int(stored["portfolio"]["version"]) != body.portfolio_version:
            raise HTTPException(status_code=409, detail="portfolio version changed; refresh before calculation")
        risk_run, risk_results = repository.load_risk_run_results(
            request.state.username,
            portfolio_id,
            body.risk_run_id,
        )
        if int(risk_run["portfolio_version"]) != body.portfolio_version:
            raise HTTPException(status_code=409, detail="risk run belongs to another portfolio version")
        response = run_scenario(
            portfolio_id=portfolio_id,
            portfolio_version=body.portfolio_version,
            valuation_as_of=body.valuation_as_of,
            scenario=body.scenario,
            risk_results=risk_results,
        )
        run_id = repository.save_scenario_run(
            request.state.username, portfolio_id, body.scenario, response,
            body.risk_parameter_snapshot_id,
        )
        payload = response.model_dump(mode="json")
        payload["run_id"] = run_id
        return ok(payload)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise_repository_error(exc)
