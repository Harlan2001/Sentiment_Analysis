from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from backend.monitoring.contracts import MonitoringObservation, MonitoringRuleSpec
from backend.monitoring.service import evaluate_rule
from backend.portfolio.p6_contracts import (
    DataQuality,
    ParameterSource,
    PortfolioPositionsContract,
    RiskFactor,
    RiskParameterSnapshot,
    ScenarioDefinition,
    ScenarioShock,
    ScenarioType,
    ScenarioValidationState,
    ShockUnit,
)
from backend.portfolio.p6_risk import calculate_portfolio_risk
from backend.portfolio.p6_scenario import run_scenario
from backend.repositories.monitoring_repository import MonitoringRepository
from backend.repositories.portfolio_research_repository import PortfolioResearchRepository
from backend.repositories.watchlist_repository import WatchlistRepository

NOW = datetime(2026, 12, 3, 8, tzinfo=timezone.utc)
pytestmark = pytest.mark.integration


def test_p6_portfolio_version_risk_and_scenario_roundtrip(mysql_conn, clean_tables):
    clean_tables(
        "research_scenario_results",
        "research_scenario_runs",
        "research_scenario_definitions",
        "research_risk_results",
        "research_risk_runs",
        "research_portfolio_versions",
        "research_positions",
        "research_portfolio_profiles",
        "research_portfolio_holdings",
        "research_portfolios",
    )
    with mysql_conn.cursor() as cursor:
        cursor.execute(
            """INSERT INTO research_portfolios
                 (id, owner_username, name, description, size_amount, as_of_date,
                  target_duration, status, version)
               VALUES ('p6-db', 'alice', '跨资产模拟组合', NULL, 1000000,
                       '2026-12-03', NULL, 'active', 1)"""
        )

    repository = PortfolioResearchRepository()
    repository.save_profile(
        "alice",
        "p6-db",
        expected_version=1,
        profile={
            "mode": "simulated_position",
            "base_currency": "CNY",
            "hypothetical_capital": "1000000",
            "input_source": "manual",
        },
    )
    contract_payload = repository.add_position(
        "alice",
        "p6-db",
        expected_version=2,
        position={
            "asset_scope": "china_government_bond",
            "instrument_id": "240004",
            "position_direction": "long",
            "original_currency": "CNY",
            "target_weight": None,
            "quantity": None,
            "face_value": Decimal("1000000"),
            "market_value": Decimal("980000"),
            "cost_basis": None,
            "contract_count": None,
            "notional_exposure": None,
            "margin_amount": None,
            "data_as_of": NOW,
            "input_source": "manual",
            "input_parameter_json": None,
            "data_quality": "verified",
        },
    )
    contract = PortfolioPositionsContract.model_validate(contract_payload)
    position_id = contract.positions[0].id
    assert contract.portfolio.version == 3

    risk = calculate_portfolio_risk(
        contract,
        [
            RiskParameterSnapshot(
                position_id=position_id,
                valuation_as_of=NOW,
                parameter_source=ParameterSource.VENDOR,
                parameter_version="vendor-20261203",
                data_quality=DataQuality.VERIFIED,
                market_value=Decimal("980000"),
                modified_duration=Decimal("5"),
            )
        ],
        valuation_as_of=NOW,
    )
    risk_run_id = repository.save_risk_run("alice", "p6-db", risk, "snapshot-1")
    run, persisted_results = repository.load_risk_run_results(
        "alice", "p6-db", risk_run_id
    )
    assert run["portfolio_version"] == 3
    # MV and duration alone no longer qualify as real, complete risk parameters.
    assert persisted_results[0].value is None
    assert persisted_results[0].result_state == "missing_data"

    scenario = ScenarioDefinition(
        scenario_type=ScenarioType.USER_DEFINED,
        name="利率上行 10bp",
        shocks=[
            ScenarioShock(
                risk_factor=RiskFactor.CNY_GOVERNMENT_YIELD,
                shock_value=10,
                shock_unit=ShockUnit.BASIS_POINT,
            )
        ],
        parameter_source=ParameterSource.USER_ASSUMPTION,
        validation_state=ScenarioValidationState.CONFIRMED,
        effective_from=date(2026, 12, 3),
    )
    scenario_result = run_scenario(
        portfolio_id="p6-db",
        portfolio_version=3,
        valuation_as_of=NOW,
        scenario=scenario,
        risk_results=persisted_results,
    )
    scenario_run_id = repository.save_scenario_run(
        "alice", "p6-db", scenario, scenario_result, "snapshot-1"
    )
    history = repository.list_run_history("alice", "p6-db")
    assert history["risk_runs"][0]["id"] == risk_run_id
    assert history["scenario_runs"][0]["id"] == scenario_run_id


def test_p6_monitoring_dedupe_and_alert_roundtrip(clean_tables):
    clean_tables(
        "workbench_research_alerts",
        "workbench_monitoring_evaluations",
        "workbench_monitoring_rule_versions",
        "workbench_monitoring_rules",
        "workbench_watchlist_items",
    )
    item = WatchlistRepository().add_item(
        "alice",
        object_type="instrument",
        object_id="UST_10Y",
        title="美债 10Y",
        source_url="/market/treasury-spread",
        metadata={},
        asset_type="us_treasury",
        instrument_id="UST_10Y",
    )
    spec = MonitoringRuleSpec(
        asset_type="us_treasury",
        instrument_id="UST_10Y",
        metric_key="yield",
        condition_type="threshold",
        operator="gte",
        threshold_value="4.5",
        threshold_unit="percent",
        data_source="us_treasury_daily",
        source_frequency_seconds=86400,
        check_frequency_seconds=86400,
        maximum_data_age_seconds=172800,
        user_timezone="Asia/Shanghai",
        cooldown_seconds=3600,
    )
    repository = MonitoringRepository()
    rule = repository.create_rule("alice", item["id"], spec)
    observation = MonitoringObservation(
        observed_value="4.6",
        data_at=NOW,
        acquired_at=NOW,
        evaluated_at=NOW,
        data_batch_id="ust-20261203",
    )
    decision = evaluate_rule(rule["id"], rule["current_version"], spec, observation)
    first = repository.record_evaluation("alice", rule, observation, decision)
    second = repository.record_evaluation("alice", rule, observation, decision)

    assert first["disposition"] == "matched"
    assert second["disposition"] == "duplicate_suppressed"
    alerts = repository.list_alerts("alice")
    assert len(alerts) == 1
    assert alerts[0]["rule_id"] == rule["id"]
