"""T11 controls use visibly synthetic arithmetic fixtures, never market evidence."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from backend.portfolio.p6_contracts import (
    PortfolioPositionsContract,
    ResearchRiskResult,
    RiskParameterSnapshot,
)
from backend.portfolio.p6_risk import calculate_portfolio_risk, parameter_digest
from backend.repositories.portfolio_repository import PortfolioValidationError
from backend.repositories.portfolio_research_repository import PortfolioResearchRepository

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)


def sample(asset="china_government_bond", currency="CNY"):
    future = asset == "china_government_bond_futures"
    instrument = "T2703" if future else "T11-ARITHMETIC-ONLY"
    contract = PortfolioPositionsContract.model_validate(
        {
            "portfolio": {
                "id": "t11-unit",
                "name": "T11 TEST FIXTURE; NOT REAL HOLDINGS",
                "mode": "simulated_position",
                "as_of": NOW,
                "version": 3,
            },
            "positions": [
                {
                    "id": "t11-position",
                    "asset_scope": asset,
                    "instrument_id": instrument,
                    "position_direction": "long",
                    "original_currency": currency,
                    "contract_count": 2 if future else None,
                    "face_value": None if future else 1000000,
                    "input_parameter_json": {"usage": "test_fixture"},
                }
            ],
        }
    )
    parameter = RiskParameterSnapshot.model_validate(
        {
            "position_id": "t11-position",
            "portfolio_version": 3,
            "valuation_as_of": NOW,
            "parameter_source": "vendor",
            "parameter_version": "synthetic-arithmetic-v1",
            "data_quality": "verified",
            "market_value": 1000000,
            "modified_duration": 5,
            "convexity": 30,
            "spread_duration": 4,
            "cashflows": [
                {"payment_at": NOW + timedelta(days=365), "amount": 1000000, "currency": currency}
            ],
            "cashflows_complete": True,
            "provenance": {
                "instrument_id": instrument,
                "currency": currency,
                "source": "synthetic_arithmetic_fixture_not_market_data",
                "source_version": "t11-v1",
                "evidence_id": "test-only",
                "observed_at": NOW,
                "available_at": NOW,
                "retrieved_at": NOW,
                "valid_until": NOW,
                "is_test_fixture": True,
            },
            "contract_price": 102.5,
            "contract_multiplier": 10000,
            "contract_face_value": 1000000,
            "ctd_face_value": 1000000,
            "ctd_market_value": 1000000,
            "ctd_instrument_id": "CTD-TEST-ONLY",
            "conversion_factor": 0.8,
            "margin_rate": 0.02,
            "fx_spot": 7,
            "fx_pair": "USD/CNY",
        }
    )
    return contract, parameter


def test_no_default_parameter_trust_or_fixture_permission():
    contract, parameter = sample()
    result = calculate_portfolio_risk(contract, [parameter], valuation_as_of=NOW)
    assert result.results[0].value is None
    assert "test_parameters_not_enabled" in result.results[0].missing_reason
    parameter.provenance.is_test_fixture = False
    result = calculate_portfolio_risk(contract, [parameter], valuation_as_of=NOW)
    assert "missing_verified_server_receipt" in result.results[0].missing_reason
    assert not result.formal_eligible and result.usage == "research_only"


@pytest.mark.parametrize(
    "asset,field",
    [
        ("china_government_bond", "market_value"),
        ("china_government_bond", "modified_duration"),
        ("china_government_bond", "convexity"),
        ("credit_bond", "spread_duration"),
        *[
            ("china_government_bond_futures", field)
            for field in (
                "contract_multiplier",
                "contract_price",
                "margin_rate",
                "contract_face_value",
                "ctd_instrument_id",
                "ctd_face_value",
                "ctd_market_value",
                "conversion_factor",
            )
        ],
    ],
)
def test_required_parameters_never_default_to_zero(asset, field):
    contract, parameter = sample(asset)
    setattr(parameter, field, None)
    result = calculate_portfolio_risk(
        contract, [parameter], valuation_as_of=NOW, allow_test_parameters=True
    )
    assert all(r.value is None and r.result_state == "missing_data" for r in result.results)
    assert all(r.value is None for r in result.summaries)


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"data_quality": "insufficient"}, "unqualified_parameter_quality"),
        ({"data_quality": "stale"}, "unqualified_parameter_quality"),
        ({"parameter_source": "user_assumption"}, "assumed_parameters"),
        ({"cashflows": []}, "missing_complete_cashflows"),
        ({"cashflows_complete": False}, "missing_complete_cashflows"),
        ({"provenance": None}, "missing_provenance"),
    ],
)
def test_quality_and_cashflow_gates(change, reason):
    contract, parameter = sample()
    parameter = RiskParameterSnapshot.model_validate(parameter.model_dump() | change)
    result = calculate_portfolio_risk(
        contract, [parameter], valuation_as_of=NOW, allow_test_parameters=True
    )
    assert result.results[0].value is None
    assert reason in result.results[0].missing_reason


@pytest.mark.parametrize(
    "field,value",
    [
        ("available_at", NOW + timedelta(seconds=1)),
        ("retrieved_at", NOW + timedelta(seconds=1)),
        ("valid_until", NOW - timedelta(seconds=1)),
        ("instrument_id", "OTHER"),
        ("currency", "USD"),
        ("observed_at", NOW - timedelta(seconds=1)),
    ],
)
def test_evidence_binding_and_point_in_time(field, value):
    contract, parameter = sample()
    setattr(parameter.provenance, field, value)
    result = calculate_portfolio_risk(
        contract, [parameter], valuation_as_of=NOW, allow_test_parameters=True
    )
    assert result.results[0].value is None


def test_receipt_binds_values_not_just_version_and_cannot_grant_formal_use():
    contract, parameter = sample()
    parameter.provenance.is_test_fixture = False
    receipt = parameter_digest(parameter)
    parameter.modified_duration = Decimal("999")
    result = calculate_portfolio_risk(
        contract, [parameter], valuation_as_of=NOW, verified_receipts=frozenset({receipt})
    )
    assert result.results[0].value is None
    assert "missing_verified_server_receipt" in result.results[0].missing_reason
    payload = result.results[0].model_dump()
    payload["formal_eligible"] = True
    with pytest.raises(ValidationError):
        ResearchRiskResult.model_validate(payload)


@pytest.mark.parametrize(
    "asset,expected",
    [
        ("china_government_bond", [-500]),
        ("credit_bond", [-500, -400]),
        ("china_government_bond_futures", [2050000, -1250, 41000]),
        ("us_treasury", [-500, 7000000]),
    ],
)
def test_explicit_arithmetic_controls_are_never_formally_eligible(asset, expected):
    contract, parameter = sample(asset, "USD" if asset == "us_treasury" else "CNY")
    result = calculate_portfolio_risk(
        contract, [parameter], valuation_as_of=NOW, allow_test_parameters=True
    )
    assert [r.value for r in result.results] == list(map(Decimal, expected))
    assert result.test_only and result.parameter_digest
    assert all(
        r.test_only and not r.formal_eligible and r.result_state == "degraded"
        for r in result.results + result.summaries
    )


def test_fx_missing_or_wrong_pair_never_uses_unit_rate_and_does_not_erase_usd_dv01():
    contract, parameter = sample("us_treasury", "USD")
    parameter.fx_spot = None
    result = calculate_portfolio_risk(
        contract, [parameter], valuation_as_of=NOW, allow_test_parameters=True
    )
    assert result.results[0].value == -500
    assert result.results[1].value is None
    assert "missing_fx_spot" in result.results[1].missing_reason
    parameter.fx_spot, parameter.fx_pair = Decimal("7"), "CNY/USD"
    result2 = calculate_portfolio_risk(
        contract, [parameter], valuation_as_of=NOW, allow_test_parameters=True
    )
    assert result2.results[1].value is None
    assert result.parameter_digest != result2.parameter_digest


def test_futures_multiplier_and_ctd_not_replaced_by_supplied_dv01():
    contract, parameter = sample("china_government_bond_futures")
    parameter.contract_multiplier = Decimal("1000000")
    parameter.per_contract_dv01 = Decimal("1")
    result = calculate_portfolio_risk(
        contract, [parameter], valuation_as_of=NOW, allow_test_parameters=True
    )
    assert all(r.value is None for r in result.results)
    assert "multiplier_must_be_face_value_per_100" in result.results[0].missing_reason


def test_wrong_asset_currency_and_cashflows_cannot_be_promoted():
    contract, parameter = sample("us_treasury", "CNY")
    result = calculate_portfolio_risk(
        contract, [parameter], valuation_as_of=NOW, allow_test_parameters=True
    )
    assert "unsupported_asset_currency" in result.results[0].missing_reason
    contract, parameter = sample()
    parameter.cashflows[0].payment_at = NOW
    result = calculate_portfolio_risk(
        contract, [parameter], valuation_as_of=NOW, allow_test_parameters=True
    )
    assert "invalid_cashflow_time_or_currency" in result.results[0].missing_reason


def test_duplicate_and_unstable_positions_and_unknown_snapshots_are_rejected():
    contract, parameter = sample()
    with pytest.raises(ValueError, match="duplicate"):
        calculate_portfolio_risk(contract, [parameter, parameter], valuation_as_of=NOW)
    contract.positions[0].id = None
    with pytest.raises(ValueError, match="stable position ids"):
        calculate_portfolio_risk(contract, [], valuation_as_of=NOW)


def test_risk_inputs_cannot_be_reused_after_portfolio_version_changes():
    contract, parameter = sample()
    contract.portfolio.version += 1
    result = calculate_portfolio_risk(
        contract, [parameter], valuation_as_of=NOW, allow_test_parameters=True
    )
    assert result.results[0].value is None
    assert "stale_parameter_portfolio_version" in result.results[0].missing_reason


def test_api_does_not_accept_verification_or_arithmetic_permissions():
    from backend.routers.portfolio_research import RiskCalculationRequest

    contract, parameter = sample()
    request = RiskCalculationRequest.model_validate(
        {
            "portfolio_contract": contract.model_dump(),
            "valuation_as_of": NOW,
            "risk_parameters": [parameter.model_dump()],
            "parameter_snapshot_id": "untrusted",
            "verified_receipts": [parameter_digest(parameter)],
            "allow_test_parameters": True,
        }
    )
    assert not hasattr(request, "verified_receipts")
    assert not hasattr(request, "allow_test_parameters")
    response = calculate_portfolio_risk(
        request.portfolio_contract, request.risk_parameters, valuation_as_of=request.valuation_as_of
    )
    assert all(item.value is None for item in response.results)


def test_fixture_write_checks_actual_session_database_before_any_mutation(monkeypatch):
    contract, parameter = sample()
    response = calculate_portfolio_risk(
        contract, [parameter], valuation_as_of=NOW, allow_test_parameters=True
    )
    repository = PortfolioResearchRepository()
    monkeypatch.setattr(repository, "get_contract", lambda *a: contract.model_dump())
    cursor = MagicMock()
    cursor.fetchone.return_value = {"database_name": "Sentiment_analysis"}
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor

    @contextmanager
    def connection():
        yield conn

    monkeypatch.setattr(repository, "_connection", connection)
    with pytest.raises(PortfolioValidationError, match="_test"):
        repository.save_risk_run("alice", "t11-unit", response, "test")
    assert [call.args[0] for call in cursor.execute.call_args_list] == [
        "SELECT DATABASE() AS database_name"
    ]
    cursor.reset_mock()
    with pytest.raises(PortfolioValidationError, match="_test"):
        repository.add_position(
            "alice", "t11-unit", expected_version=3, position=contract.positions[0].model_dump()
        )
    assert cursor.execute.call_count == 1
