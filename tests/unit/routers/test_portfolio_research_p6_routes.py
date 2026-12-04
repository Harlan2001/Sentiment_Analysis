from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from backend.portfolio.p6_contracts import (
    AssetScope,
    DataQuality,
    InputSource,
    ParameterSource,
    PortfolioMode,
    PortfolioPositionsContract,
    PositionDirection,
    ResearchPortfolioContract,
    ResearchPositionContract,
    ResearchRiskResult,
    ResultState,
    RiskFactor,
    RiskType,
    ScenarioDefinition,
    ScenarioShock,
    ScenarioType,
    ScenarioValidationState,
    ShockUnit,
)
from backend.routers import portfolio_research

NOW = datetime(2026, 12, 3, tzinfo=timezone.utc)


def _request():
    return SimpleNamespace(state=SimpleNamespace(username="alice"))


def _contract(instrument: str) -> PortfolioPositionsContract:
    return PortfolioPositionsContract(
        portfolio=ResearchPortfolioContract(
            id="p1",
            mode=PortfolioMode.SIMULATED_POSITION,
            name="P6",
            base_currency="CNY",
            as_of=NOW,
            input_source=InputSource.MANUAL,
            version=3,
        ),
        positions=[
            ResearchPositionContract(
                id="pos-1",
                asset_scope=AssetScope.CHINA_GOVERNMENT_BOND,
                instrument_id=instrument,
                position_direction=PositionDirection.LONG,
                original_currency="CNY",
                face_value=Decimal("1000000"),
                data_as_of=NOW,
            )
        ],
    )


def test_risk_route_uses_owner_scoped_persisted_contract(monkeypatch):
    stored = _contract("240004").model_dump(mode="json")

    class Repository:
        captured = None

        def get_contract(self, username, portfolio_id):
            assert (username, portfolio_id) == ("alice", "p1")
            return stored

        def save_risk_run(self, username, portfolio_id, response, snapshot_id):
            self.captured = response
            assert snapshot_id == "empty-qualified-set"
            return "run-1"

    repository = Repository()
    monkeypatch.setattr(portfolio_research, "_repository", lambda: repository)
    body = portfolio_research.RiskCalculationRequest(
        portfolio_contract=_contract("CLIENT-SUPPLIED"),
        valuation_as_of=NOW,
        risk_parameters=[],
        parameter_snapshot_id="empty-qualified-set",
    )

    response = portfolio_research.calculate_risk(_request(), "p1", body)

    assert response["data"]["run_id"] == "run-1"
    assert repository.captured.results[0].instrument_id == "240004"


def test_scenario_route_loads_immutable_risk_run(monkeypatch):
    risk = ResearchRiskResult(
        portfolio_id="p1",
        portfolio_version=3,
        position_id="pos-1",
        asset_scope=AssetScope.CHINA_GOVERNMENT_BOND,
        instrument_id="240004",
        risk_type=RiskType.INTEREST_RATE,
        risk_factor=RiskFactor.CNY_GOVERNMENT_YIELD,
        risk_direction="value_change_for_positive_factor_shock",
        value=Decimal("-500"),
        unit="CNY/bp",
        original_currency="CNY",
        market="CN_INTERBANK",
        data_as_of=NOW,
        parameter_source=ParameterSource.VENDOR,
        parameter_version="vendor-1",
        calculation_method="market_value_x_modified_duration_x_1bp",
        calculation_version="p6-risk-v1",
        result_state=ResultState.NORMAL,
        data_quality=DataQuality.VERIFIED,
    )

    class Repository:
        def get_contract(self, username, portfolio_id):
            return _contract("240004").model_dump(mode="json")

        def load_risk_run_results(self, username, portfolio_id, run_id):
            assert run_id == "risk-1"
            return {"portfolio_version": 3}, [risk]

        def save_scenario_run(self, username, portfolio_id, scenario, response, snapshot_id):
            assert response.totals_by_currency == {"CNY": Decimal("-5000")}
            return "scenario-run-1"

    monkeypatch.setattr(portfolio_research, "_repository", lambda: Repository())
    body = portfolio_research.ScenarioRunRequest(
        portfolio_version=3,
        valuation_as_of=NOW,
        risk_run_id="risk-1",
        risk_parameter_snapshot_id="vendor-snapshot-1",
        scenario=ScenarioDefinition(
            scenario_type=ScenarioType.USER_DEFINED,
            name="利率上行",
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
        ),
    )

    response = portfolio_research.calculate_scenario(_request(), "p1", body)

    assert response["data"]["run_id"] == "scenario-run-1"
    assert response["data"]["totals_by_currency"] == {"CNY": "-5000"}
