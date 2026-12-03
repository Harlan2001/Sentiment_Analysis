"""Versioned deterministic P6 scenario runner."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from backend.portfolio.p6_contracts import (
    ResearchRiskResult,
    ResultState,
    RiskFactor,
    ScenarioDefinition,
    ScenarioResult,
    ScenarioRunResponse,
    ScenarioType,
    ScenarioValidationState,
    ShockUnit,
)

CALCULATION_VERSION = "p6-scenario-v1"
ZERO = Decimal("0")


def run_scenario(
    *,
    portfolio_id: str | None,
    portfolio_version: int,
    valuation_as_of: datetime,
    scenario: ScenarioDefinition,
    risk_results: list[ResearchRiskResult],
) -> ScenarioRunResponse:
    """Apply confirmed shocks to deterministic sensitivities.

    A sensitivity value already expresses the value change for a positive 1 bp
    factor shock, so multiplying by the signed bp shock preserves the formal
    DV01/CS01 sign convention. Missing sensitivities remain missing, never zero.
    """
    if scenario.scenario_type == ScenarioType.AI_CANDIDATE:
        raise ValueError("ai_candidate scenarios cannot produce formal estimated PnL")
    if scenario.validation_state not in {
        ScenarioValidationState.CONFIRMED,
        ScenarioValidationState.RULE_VALIDATED,
    }:
        raise ValueError("scenario must be confirmed or rule_validated")

    sensitivity_map: dict[tuple[object, RiskFactor], ResearchRiskResult] = {}
    for item in risk_results:
        if item.position_id is None or item.calculation_method.startswith(("net_", "gross_")):
            continue
        key = (item.position_id, item.risk_factor)
        if key in sensitivity_map:
            raise ValueError("duplicate sensitivity for the same position and risk factor")
        sensitivity_map[key] = item

    results: list[ScenarioResult] = []
    for shock in scenario.shocks:
        applicable = [
            item for item in risk_results
            if item.position_id is not None
            and item.risk_factor == shock.risk_factor
            and (shock.asset_scope is None or item.asset_scope == shock.asset_scope)
            and not item.calculation_method.startswith(("net_", "gross_"))
        ]
        if not applicable:
            results.append(ScenarioResult(
                position_id=None,
                asset_scope=shock.asset_scope or _asset_for_factor(shock.risk_factor),
                risk_factor=shock.risk_factor, shock_value=shock.shock_value,
                shock_unit=shock.shock_unit, calculation_method="no_applicable_sensitivity",
                estimated_pnl=None, currency="N/A", result_state=ResultState.NOT_CALCULABLE,
                missing_reason="no_applicable_risk_result",
                limitations=["missing_risk_results_are_not_zero"],
            ))
            continue
        for risk in applicable:
            pnl: Decimal | None = None
            missing = risk.missing_reason
            if risk.value is not None:
                if shock.shock_unit == ShockUnit.BASIS_POINT:
                    pnl = risk.value * shock.shock_value
                elif risk.risk_factor == RiskFactor.CFFEX_FUTURES_PRICE:
                    pnl = risk.value * shock.shock_value / Decimal("100")
                else:
                    missing = "no_deterministic_mapping_for_percent_shock"
            results.append(ScenarioResult(
                position_id=risk.position_id, asset_scope=risk.asset_scope,
                risk_factor=shock.risk_factor, shock_value=shock.shock_value,
                shock_unit=shock.shock_unit,
                calculation_method=(
                    "sensitivity_approximation"
                    if shock.shock_unit == ShockUnit.BASIS_POINT
                    else "signed_notional_x_percent_shock"
                ),
                estimated_pnl=pnl, currency=risk.original_currency,
                result_state=(risk.result_state if pnl is not None else ResultState.NOT_CALCULABLE),
                coverage=risk.coverage, missing_reason=missing,
                limitations=["not_exact_revaluation", "not_forecast_or_actual_pnl"],
            ))

    totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    calculable = 0
    for result in results:
        if result.estimated_pnl is not None:
            totals[result.currency] += result.estimated_pnl
            calculable += 1
    if not calculable:
        status = ResultState.NOT_CALCULABLE
    elif calculable != len(results):
        status = ResultState.PARTIAL
    elif any(result.result_state == ResultState.DEGRADED for result in results):
        status = ResultState.DEGRADED
    else:
        status = ResultState.NORMAL
    return ScenarioRunResponse(
        portfolio_id=portfolio_id, portfolio_version=portfolio_version,
        scenario_id=scenario.id, scenario_version=scenario.version,
        valuation_as_of=valuation_as_of, calculation_version=CALCULATION_VERSION,
        status=status, results=results, totals_by_currency=dict(totals),
        limitations=[
            "totals_are_separate_by_currency",
            "partial_results_do_not_represent_full_portfolio_pnl",
        ],
    )


def _asset_for_factor(factor: RiskFactor):
    from backend.portfolio.p6_contracts import AssetScope

    if factor in {RiskFactor.USD_TREASURY_YIELD, RiskFactor.USDCNY_SPOT}:
        return AssetScope.US_TREASURY
    if factor in {RiskFactor.CFFEX_FUTURES_PRICE, RiskFactor.CFFEX_FUTURES_YIELD, RiskFactor.CFFEX_BASIS}:
        return AssetScope.CHINA_GOVERNMENT_BOND_FUTURES
    if factor in {RiskFactor.CNY_CREDIT_BENCHMARK_YIELD, RiskFactor.CNY_CREDIT_SPREAD}:
        return AssetScope.CREDIT_BOND
    return AssetScope.CHINA_GOVERNMENT_BOND
