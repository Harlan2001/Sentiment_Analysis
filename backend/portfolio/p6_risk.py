"""Source-aware deterministic risk calculators for P6 research portfolios."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from backend.portfolio.p6_contracts import (
    AssetScope,
    CoverageResult,
    DataQuality,
    ParameterSource,
    PortfolioMode,
    PortfolioPositionsContract,
    PositionDirection,
    ResearchPositionContract,
    ResearchRiskResult,
    ResultState,
    RiskCalculationResponse,
    RiskFactor,
    RiskParameterSnapshot,
    RiskType,
)

CALCULATION_VERSION = "p6-risk-v1"
BP = Decimal("0.0001")
ZERO = Decimal("0")


def _direction(position: ResearchPositionContract) -> Decimal:
    return Decimal("-1") if position.position_direction == PositionDirection.SHORT else Decimal("1")


def _market(asset: AssetScope) -> str:
    if asset == AssetScope.US_TREASURY:
        return "US"
    if asset == AssetScope.CHINA_GOVERNMENT_BOND_FUTURES:
        return "CFFEX"
    return "CN_INTERBANK"


def _factor(asset: AssetScope) -> RiskFactor:
    return {
        AssetScope.CHINA_GOVERNMENT_BOND: RiskFactor.CNY_GOVERNMENT_YIELD,
        AssetScope.CREDIT_BOND: RiskFactor.CNY_CREDIT_BENCHMARK_YIELD,
        AssetScope.CHINA_GOVERNMENT_BOND_FUTURES: RiskFactor.CFFEX_FUTURES_YIELD,
        AssetScope.US_TREASURY: RiskFactor.USD_TREASURY_YIELD,
    }[asset]


def _state(parameter: RiskParameterSnapshot | None, missing: str | None) -> tuple[ResultState, DataQuality]:
    if missing or parameter is None:
        return ResultState.NOT_CALCULABLE, DataQuality.INSUFFICIENT
    if parameter.parameter_source == ParameterSource.USER_ASSUMPTION or parameter.data_quality in {DataQuality.ASSUMPTION, DataQuality.STALE}:
        return ResultState.DEGRADED, parameter.data_quality
    return ResultState.NORMAL, parameter.data_quality


def _result(
    contract: PortfolioPositionsContract,
    position: ResearchPositionContract,
    parameter: RiskParameterSnapshot | None,
    *, risk_type: RiskType, risk_factor: RiskFactor, value: Decimal | None,
    unit: str, method: str, missing: str | None = None,
    assumptions: list[str] | None = None,
) -> ResearchRiskResult:
    state, quality = _state(parameter, missing)
    return ResearchRiskResult(
        portfolio_id=contract.portfolio.id, portfolio_version=contract.portfolio.version,
        position_id=position.id, asset_scope=position.asset_scope,
        instrument_id=position.instrument_id, risk_type=risk_type,
        risk_factor=risk_factor, risk_direction="value_change_for_positive_factor_shock",
        value=value, unit=unit, original_currency=position.original_currency,
        market=_market(position.asset_scope),
        data_as_of=parameter.valuation_as_of if parameter else position.data_as_of,
        parameter_source=parameter.parameter_source if parameter else None,
        parameter_version=parameter.parameter_version if parameter else None,
        calculation_method=method, calculation_version=CALCULATION_VERSION,
        result_state=state, data_quality=quality, missing_reason=missing,
        assumptions=assumptions or [],
        limitations=["first_order_sensitivity"] if risk_type in {RiskType.INTEREST_RATE, RiskType.CREDIT_SPREAD} and value is not None else [],
    )


def _bond_results(contract: PortfolioPositionsContract, position: ResearchPositionContract, parameter: RiskParameterSnapshot | None) -> list[ResearchRiskResult]:
    market_value = parameter.market_value if parameter and parameter.market_value else position.market_value
    duration = parameter.modified_duration if parameter else None
    missing = [name for name, value in (("missing_market_value", market_value), ("missing_typed_modified_duration", duration)) if value is None]
    dv01 = -_direction(position) * market_value * duration * BP if not missing else None
    results = [_result(
        contract, position, parameter, risk_type=RiskType.INTEREST_RATE,
        risk_factor=_factor(position.asset_scope), value=dv01,
        unit=f"{position.original_currency}/bp",
        method="market_value_x_modified_duration_x_1bp",
        missing=",".join(missing) or None,
    )]
    if position.asset_scope == AssetScope.CREDIT_BOND:
        spread_duration = parameter.spread_duration if parameter else None
        missing = [name for name, value in (("missing_market_value", market_value), ("missing_spread_duration", spread_duration)) if value is None]
        cs01 = -_direction(position) * market_value * spread_duration * BP if not missing else None
        results.append(_result(
            contract, position, parameter, risk_type=RiskType.CREDIT_SPREAD,
            risk_factor=RiskFactor.CNY_CREDIT_SPREAD, value=cs01,
            unit=f"{position.original_currency}/bp",
            method="market_value_x_spread_duration_x_1bp",
            missing=",".join(missing) or None,
        ))
    return results


def _futures_results(contract: PortfolioPositionsContract, position: ResearchPositionContract, parameter: RiskParameterSnapshot | None) -> list[ResearchRiskResult]:
    count = Decimal(position.contract_count or 0)
    price = parameter.contract_price if parameter else None
    multiplier = parameter.contract_multiplier if parameter else None
    missing = [name for name, value in (("missing_contract_price", price), ("missing_contract_multiplier", multiplier)) if value is None]
    notional = _direction(position) * count * price * multiplier if not missing else None
    results = [_result(
        contract, position, parameter, risk_type=RiskType.FUTURES_EXPOSURE,
        risk_factor=RiskFactor.CFFEX_FUTURES_PRICE, value=notional,
        unit=position.original_currency,
        method="direction_x_contract_count_x_price_x_multiplier",
        missing=",".join(missing) or None,
    )]
    per_contract = parameter.per_contract_dv01 if parameter else None
    dv01 = -_direction(position) * count * per_contract if per_contract is not None else None
    results.append(_result(
        contract, position, parameter, risk_type=RiskType.INTEREST_RATE,
        risk_factor=RiskFactor.CFFEX_FUTURES_YIELD, value=dv01,
        unit=f"{position.original_currency}/bp",
        method="direction_x_contract_count_x_verified_per_contract_dv01",
        missing=None if dv01 is not None else "missing_per_contract_dv01",
    ))
    rate = parameter.margin_rate if parameter else None
    margin = abs(notional) * rate if notional is not None and rate is not None else None
    margin_missing = "missing_notional_inputs" if notional is None else ("missing_applicable_margin_rate" if rate is None else None)
    results.append(_result(
        contract, position, parameter, risk_type=RiskType.MARGIN,
        risk_factor=RiskFactor.CFFEX_FUTURES_PRICE, value=margin,
        unit=position.original_currency,
        method="absolute_notional_x_applicable_margin_rate", missing=margin_missing,
        assumptions=["margin_is_not_maximum_loss"] if margin is not None else [],
    ))
    return results


def _basis(result: ResearchRiskResult, position: ResearchPositionContract, parameter: RiskParameterSnapshot | None) -> tuple[Decimal | None, str]:
    if position.asset_scope == AssetScope.CHINA_GOVERNMENT_BOND_FUTURES:
        if result.risk_type == RiskType.INTEREST_RATE:
            return Decimal(position.contract_count or 0), "contract_count"
        if parameter and parameter.contract_price and parameter.contract_multiplier:
            return Decimal(position.contract_count or 0) * parameter.contract_price * parameter.contract_multiplier, "notional_exposure"
        return None, "notional_exposure"
    value = parameter.market_value if parameter and parameter.market_value else position.market_value
    return value, "risk_market_value"


def _summaries(contract: PortfolioPositionsContract, results: list[ResearchRiskResult], positions: dict[str, ResearchPositionContract], parameters: dict[str, RiskParameterSnapshot]) -> list[ResearchRiskResult]:
    groups = defaultdict(list)
    for item in results:
        groups[(item.asset_scope, item.risk_type, item.risk_factor, item.original_currency, item.unit)].append(item)
    summaries: list[ResearchRiskResult] = []
    for (asset, risk_type, factor, currency, unit), items in groups.items():
        numerator = denominator = ZERO
        denominator_known = True
        values: list[Decimal] = []
        missing: list[str] = []
        basis_name = "unknown"
        for item in items:
            position = positions[str(item.position_id)]
            basis, basis_name = _basis(item, position, parameters.get(str(item.position_id)))
            if basis is None:
                denominator_known = False
            else:
                denominator += abs(basis)
                if item.value is not None:
                    numerator += abs(basis)
            if item.value is not None:
                values.append(item.value)
            elif item.missing_reason:
                missing.append(f"{item.instrument_id}:{item.missing_reason}")
        if not values:
            state = ResultState.NOT_CALCULABLE
        elif len(values) != len(items):
            state = ResultState.PARTIAL
        elif any(item.result_state == ResultState.DEGRADED for item in items):
            state = ResultState.DEGRADED
        else:
            state = ResultState.NORMAL
        if any(item.data_quality == DataQuality.ASSUMPTION for item in items):
            summary_quality = DataQuality.ASSUMPTION
        elif any(item.data_quality == DataQuality.STALE for item in items):
            summary_quality = DataQuality.STALE
        elif state == ResultState.NORMAL:
            summary_quality = DataQuality.VERIFIED
        else:
            summary_quality = DataQuality.INSUFFICIENT
        coverage = CoverageResult(
            numerator=numerator if denominator_known else None,
            denominator=denominator if denominator_known else None, basis=basis_name,
            covered_instrument_count=len(values), total_instrument_count=len(items),
            missing_reasons=missing,
        )
        common = dict(
            portfolio_id=contract.portfolio.id, portfolio_version=contract.portfolio.version,
            position_id=None, asset_scope=asset, instrument_id=None,
            risk_type=risk_type, risk_factor=factor, original_currency=currency,
            market=_market(asset), data_as_of=max((x.data_as_of for x in items if x.data_as_of), default=None),
            parameter_source=None, parameter_version=None,
            calculation_version=CALCULATION_VERSION, result_state=state,
            data_quality=summary_quality,
            coverage=coverage, missing_reason=",".join(missing) or None,
            limitations=["aggregation_is_limited_to_same_asset_factor_currency"],
        )
        summaries.append(ResearchRiskResult(
            **common, risk_direction="net_exposure", value=sum(values, ZERO) if values else None,
            unit=unit, calculation_method="net_sum_same_asset_factor_currency",
        ))
        if risk_type in {RiskType.INTEREST_RATE, RiskType.CREDIT_SPREAD}:
            summaries.append(ResearchRiskResult(
                **common, risk_direction="gross_absolute_exposure",
                value=sum((abs(x) for x in values), ZERO) if values else None,
                unit=unit, calculation_method="gross_absolute_sum_same_asset_factor_currency",
            ))
    return summaries


def calculate_portfolio_risk(contract: PortfolioPositionsContract, parameters: list[RiskParameterSnapshot], *, valuation_as_of: datetime) -> RiskCalculationResponse:
    if contract.portfolio.mode == PortfolioMode.TARGET_ALLOCATION:
        return RiskCalculationResponse(
            portfolio_id=contract.portfolio.id, portfolio_version=contract.portfolio.version,
            valuation_as_of=valuation_as_of, calculation_version=CALCULATION_VERSION,
            results=[], summaries=[], limitations=["target_allocation_has_no_position_risk_amounts"],
        )
    if any(position.id is None for position in contract.positions):
        raise ValueError("risk calculation requires stable position ids")
    parameter_map = {str(item.position_id): item for item in parameters}
    if len(parameter_map) != len(parameters):
        raise ValueError("duplicate risk parameter snapshots for a position")
    position_map = {str(item.id): item for item in contract.positions}
    unknown_ids = set(parameter_map).difference(position_map)
    if unknown_ids:
        raise ValueError(f"risk parameters reference positions outside the portfolio: {sorted(unknown_ids)}")
    future_parameters = [str(item.position_id) for item in parameters if item.valuation_as_of > valuation_as_of]
    if future_parameters:
        raise ValueError(f"risk parameters are later than valuation_as_of: {future_parameters}")
    results: list[ResearchRiskResult] = []
    for position in contract.positions:
        parameter = parameter_map.get(str(position.id))
        results.extend(_futures_results(contract, position, parameter) if position.asset_scope == AssetScope.CHINA_GOVERNMENT_BOND_FUTURES else _bond_results(contract, position, parameter))
    return RiskCalculationResponse(
        portfolio_id=contract.portfolio.id, portfolio_version=contract.portfolio.version,
        valuation_as_of=valuation_as_of, calculation_version=CALCULATION_VERSION,
        results=results, summaries=_summaries(contract, results, position_map, parameter_map),
        limitations=["deterministic_first_order_sensitivities_only", "currencies_and_factors_are_not_combined"],
    )
