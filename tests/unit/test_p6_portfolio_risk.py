from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from backend.portfolio.p6_contracts import (
    AssetScope,
    CashFlow,
    DataQuality,
    InputSource,
    ParameterSource,
    PortfolioMode,
    PortfolioPositionsContract,
    PositionDirection,
    ResearchPortfolioContract,
    ResearchPositionContract,
    ResultState,
    RiskFactor,
    RiskParameterSnapshot,
    RiskProvenance,
    ScenarioDefinition,
    ScenarioShock,
    ScenarioType,
    ScenarioValidationState,
    ShockUnit,
)
from backend.portfolio.p6_risk import calculate_portfolio_risk as _calculate
from backend.portfolio.p6_scenario import run_scenario

NOW = datetime(2026, 12, 3, tzinfo=timezone.utc)


def calculate_portfolio_risk(*args, **kwargs):
    """Explicit arithmetic controls only, never genuine financial observations."""
    return _calculate(*args, **kwargs, allow_test_parameters=True)


def _portfolio(mode=PortfolioMode.SIMULATED_POSITION):
    return ResearchPortfolioContract(
        id="portfolio-1",
        mode=mode,
        name="P6 research",
        base_currency="CNY",
        as_of=NOW,
        input_source=InputSource.MANUAL,
        version=3,
    )


def _bond(
    position_id: str,
    *,
    asset=AssetScope.CHINA_GOVERNMENT_BOND,
    currency="CNY",
    direction=PositionDirection.LONG,
):
    return ResearchPositionContract(
        id=position_id,
        asset_scope=asset,
        instrument_id=f"BOND-{position_id}",
        position_direction=direction,
        original_currency=currency,
        face_value=Decimal("1000000"),
        market_value=Decimal("1000000"),
        data_as_of=NOW,
        data_quality=DataQuality.VERIFIED,
    )


def _parameter(position_id: str, **changes):
    values = dict(
        position_id=position_id,
        portfolio_version=3,
        valuation_as_of=NOW,
        parameter_source=ParameterSource.VENDOR,
        parameter_version="vendor-1",
        data_quality=DataQuality.VERIFIED,
        market_value=Decimal("1000000"),
        modified_duration=Decimal("5"),
        convexity=Decimal("30"),
        cashflows_complete=True,
        cashflows=[CashFlow(payment_at=NOW + timedelta(days=365), amount=1000000, currency="CNY")],
        provenance=RiskProvenance(
            instrument_id=f"BOND-{position_id}".upper(),
            currency="CNY",
            source="unit_fixture",
            source_version="arithmetic-v1",
            evidence_id="not-real-data",
            observed_at=NOW,
            available_at=NOW,
            retrieved_at=NOW,
            valid_until=NOW,
            is_test_fixture=True,
        ),
    )
    values.update(changes)
    if position_id == "usd":
        values["cashflows"][0].currency = "USD"
        values["provenance"].currency = "USD"
    return RiskParameterSnapshot(**values)


def test_target_allocation_and_futures_inputs_are_semantically_separate():
    target = ResearchPositionContract(
        asset_scope=AssetScope.US_TREASURY,
        instrument_id="UST_10Y_BUCKET",
        position_direction=PositionDirection.NEUTRAL_OR_NOT_APPLICABLE,
        original_currency="USD",
        target_weight=Decimal("40"),
    )
    PortfolioPositionsContract(
        portfolio=_portfolio(PortfolioMode.TARGET_ALLOCATION), positions=[target]
    )

    invalid_future = ResearchPositionContract(
        asset_scope=AssetScope.CHINA_GOVERNMENT_BOND_FUTURES,
        instrument_id="T_MAIN",
        position_direction=PositionDirection.LONG,
        original_currency="CNY",
        contract_count=2,
    )
    with pytest.raises(ValidationError, match="concrete"):
        PortfolioPositionsContract(portfolio=_portfolio(), positions=[invalid_future])


def test_dv01_sign_net_and_gross_are_separate_and_missing_is_not_zero():
    positions = [_bond("long"), _bond("short", direction=PositionDirection.SHORT), _bond("missing")]
    contract = PortfolioPositionsContract(portfolio=_portfolio(), positions=positions)
    response = calculate_portfolio_risk(
        contract,
        [_parameter("long"), _parameter("short", modified_duration=Decimal("3"))],
        valuation_as_of=NOW,
    )
    values = {str(item.position_id): item.value for item in response.results}
    assert values == {"long": Decimal("-500"), "short": Decimal("300"), "missing": None}
    missing = next(item for item in response.results if item.position_id == "missing")
    assert missing.result_state.value == "missing_data"
    assert "missing_parameter_snapshot" in missing.missing_reason

    summaries = {item.calculation_method: item for item in response.summaries}
    assert summaries["net_sum_same_asset_factor_currency"].value == Decimal("-200")
    assert summaries["gross_absolute_sum_same_asset_factor_currency"].value == Decimal("800")
    coverage = summaries["net_sum_same_asset_factor_currency"].coverage
    assert coverage.denominator == Decimal("3000000")
    assert coverage.numerator == Decimal("2000000")
    assert coverage.covered_instrument_count == 2


def test_credit_dv01_and_cs01_use_distinct_factors_and_parameters():
    position = _bond("credit", asset=AssetScope.CREDIT_BOND)
    contract = PortfolioPositionsContract(portfolio=_portfolio(), positions=[position])
    response = calculate_portfolio_risk(
        contract,
        [_parameter("credit", modified_duration=Decimal("4"), spread_duration=Decimal("2"))],
        valuation_as_of=NOW,
    )
    results = {item.risk_factor: item for item in response.results}
    assert results[RiskFactor.CNY_CREDIT_BENCHMARK_YIELD].value == Decimal("-400")
    assert results[RiskFactor.CNY_CREDIT_SPREAD].value == Decimal("-200")


def test_futures_require_complete_ctd_and_margin_parameters():
    future = ResearchPositionContract(
        id="future",
        asset_scope=AssetScope.CHINA_GOVERNMENT_BOND_FUTURES,
        instrument_id="T2703",
        position_direction=PositionDirection.SHORT,
        original_currency="CNY",
        contract_count=2,
        data_as_of=NOW,
    )
    contract = PortfolioPositionsContract(portfolio=_portfolio(), positions=[future])
    parameter = _parameter(
        "future",
        market_value=None,
        modified_duration=None,
        contract_price=Decimal("102.5"),
        contract_multiplier=Decimal("10000"),
        per_contract_dv01=Decimal("75"),
        margin_rate=None,
    )
    response = calculate_portfolio_risk(contract, [parameter], valuation_as_of=NOW)
    results = {item.risk_type.value: item for item in response.results}
    assert all(item.value is None for item in results.values())
    assert "missing_applicable_margin_rate" in results["margin"].missing_reason
    parameter.provenance.instrument_id = "T2703"
    parameter.modified_duration = Decimal("5")
    parameter.contract_face_value = Decimal("1000000")
    parameter.ctd_face_value = Decimal("1000000")
    parameter.ctd_market_value = Decimal("120000")
    parameter.ctd_instrument_id = "CTD-TEST"
    parameter.conversion_factor = Decimal("0.8")
    parameter.margin_rate = Decimal("0.02")
    response = calculate_portfolio_risk(contract, [parameter], valuation_as_of=NOW)
    results = {item.risk_type.value: item for item in response.results}
    assert results["futures_exposure"].value == Decimal("-2050000.0")
    assert results["interest_rate"].value == Decimal("150")
    assert results["margin"].value == Decimal("41000")
    assert all(item.test_only and not item.formal_eligible for item in results.values())


def test_scenario_is_signed_partial_and_never_combines_currencies():
    positions = [_bond("cny"), _bond("usd", asset=AssetScope.US_TREASURY, currency="USD")]
    contract = PortfolioPositionsContract(portfolio=_portfolio(), positions=positions)
    risk = calculate_portfolio_risk(
        contract, [_parameter("cny"), _parameter("usd")], valuation_as_of=NOW
    )
    scenario = ScenarioDefinition(
        id="scenario-1",
        scenario_type=ScenarioType.USER_DEFINED,
        name="Rates up",
        shocks=[
            ScenarioShock(
                risk_factor=RiskFactor.CNY_GOVERNMENT_YIELD,
                shock_value=Decimal("10"),
                shock_unit=ShockUnit.BASIS_POINT,
            ),
            ScenarioShock(
                risk_factor=RiskFactor.USD_TREASURY_YIELD,
                shock_value=Decimal("5"),
                shock_unit=ShockUnit.BASIS_POINT,
            ),
        ],
        parameter_source=ParameterSource.USER_ASSUMPTION,
        validation_state=ScenarioValidationState.CONFIRMED,
        effective_from=date(2026, 12, 3),
    )
    result = run_scenario(
        portfolio_id="portfolio-1",
        portfolio_version=3,
        valuation_as_of=NOW,
        scenario=scenario,
        risk_results=risk.results,
    )
    assert result.totals_by_currency == {"CNY": Decimal("-5000"), "USD": Decimal("-2500")}
    assert all("not_forecast_or_actual_pnl" in item.limitations for item in result.results)


def test_ai_candidate_and_ambiguous_futures_scenario_are_rejected():
    ai = ScenarioDefinition(
        scenario_type=ScenarioType.AI_CANDIDATE,
        name="AI idea",
        shocks=[
            ScenarioShock(
                risk_factor=RiskFactor.CNY_GOVERNMENT_YIELD,
                shock_value=1,
                shock_unit=ShockUnit.BASIS_POINT,
            )
        ],
        parameter_source=ParameterSource.USER_ASSUMPTION,
        validation_state=ScenarioValidationState.CANDIDATE,
        effective_from=date(2026, 12, 3),
    )
    with pytest.raises(ValueError, match="ai_candidate"):
        run_scenario(
            portfolio_id="p",
            portfolio_version=1,
            valuation_as_of=NOW,
            scenario=ai,
            risk_results=[],
        )

    with pytest.raises(ValidationError, match="cannot be combined"):
        ScenarioDefinition(
            scenario_type=ScenarioType.USER_DEFINED,
            name="Double count",
            shocks=[
                ScenarioShock(
                    risk_factor=RiskFactor.CFFEX_FUTURES_PRICE,
                    shock_value=1,
                    shock_unit=ShockUnit.PERCENT,
                ),
                ScenarioShock(
                    risk_factor=RiskFactor.CFFEX_FUTURES_YIELD,
                    shock_value=1,
                    shock_unit=ShockUnit.BASIS_POINT,
                ),
            ],
            parameter_source=ParameterSource.USER_ASSUMPTION,
            validation_state=ScenarioValidationState.CONFIRMED,
            effective_from=date(2026, 12, 3),
        )


def test_assumption_based_scenario_stays_degraded():
    position = _bond("assumed")
    contract = PortfolioPositionsContract(portfolio=_portfolio(), positions=[position])
    risk = calculate_portfolio_risk(
        contract,
        [
            _parameter(
                "assumed",
                parameter_source=ParameterSource.USER_ASSUMPTION,
                data_quality=DataQuality.ASSUMPTION,
            )
        ],
        valuation_as_of=NOW,
    )
    scenario = ScenarioDefinition(
        scenario_type=ScenarioType.USER_DEFINED,
        name="Assumption",
        shocks=[
            ScenarioShock(
                risk_factor=RiskFactor.CNY_GOVERNMENT_YIELD,
                shock_value=1,
                shock_unit=ShockUnit.BASIS_POINT,
            )
        ],
        parameter_source=ParameterSource.USER_ASSUMPTION,
        validation_state=ScenarioValidationState.CONFIRMED,
        effective_from=date(2026, 12, 3),
    )

    result = run_scenario(
        portfolio_id="portfolio-1",
        portfolio_version=3,
        valuation_as_of=NOW,
        scenario=scenario,
        risk_results=risk.results,
    )

    assert result.status == ResultState.NOT_CALCULABLE
    assert result.totals_by_currency == {}


def test_assumption_quality_propagates_to_summary_and_future_parameters_are_rejected():
    contract = PortfolioPositionsContract(portfolio=_portfolio(), positions=[_bond("a")])
    assumed = _parameter(
        "a",
        parameter_source=ParameterSource.USER_ASSUMPTION,
        data_quality=DataQuality.ASSUMPTION,
    )
    response = calculate_portfolio_risk(contract, [assumed], valuation_as_of=NOW)
    net = next(item for item in response.summaries if item.calculation_method.startswith("net_"))
    assert net.result_state.value == "missing_data"
    assert net.data_quality.value == "insufficient"

    future = _parameter("a", valuation_as_of=datetime(2026, 12, 4, tzinfo=timezone.utc))
    with pytest.raises(ValueError, match="later than valuation_as_of"):
        calculate_portfolio_risk(contract, [future], valuation_as_of=NOW)

    outside = _parameter("outside")
    with pytest.raises(ValueError, match="outside the portfolio"):
        calculate_portfolio_risk(contract, [outside], valuation_as_of=NOW)
