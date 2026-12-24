from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, Mock

import pytest

from backend.portfolio.p6_contracts import PortfolioPositionsContract, RiskParameterSnapshot
from backend.portfolio.source_risk import calculate_risk_from_sources
from backend.repositories.event_study_repository import EventStudyRepository, StudyPlan
from backend.repositories.forecast_admission_repository import ForecastAdmissionRepository
from backend.research.forecast.registry import ForecastCapabilityRegistry
from backend.research.forecast.service import ForecastEngineeringService
from backend.research.source_binding import SourceBindingError
from backend.research.source_forecast import SourceForecastAdmissionRepository
from backend.research.source_studies import SourceEventStudyRepository
from backend.strategy.p7_contracts import BacktestEvidence, ExecutionClass
from backend.strategy.p7_service import get_capability
from backend.strategy.source_assessment import assess_backtest_from_source
from tests.unit.research.test_event_study import BASE, calendar, signal
from tests.unit.research.test_source_binding import source_fixture


def bound(scope="cn_gov_bond", **kwargs):
    loader, request, _ = source_fixture(scope, **kwargs)
    return loader.load(request)


def study_plan(data):
    return StudyPlan(
        application_ids=[1],
        validation_cutoff_at=data.cutoff,
        expected_server_uuid="labelled-test-server",
        snapshot_key="b05-fixture",
        calendars={"cgb": calendar(asset_scope="cgb")},
    )


def portfolio(data):
    future = data.context.requires_contract
    return PortfolioPositionsContract.model_validate(
        {
            "portfolio": {
                "id": "p1",
                "name": "B05 fixture",
                "mode": "simulated_position",
                "as_of": BASE,
                "version": 1,
            },
            "positions": [
                {
                    "id": "pos-1",
                    "asset_scope": "china_government_bond_futures"
                    if future
                    else "china_government_bond",
                    "instrument_id": data.context.contract or data.context.instrument_id,
                    "position_direction": "long",
                    "original_currency": "CNY",
                    "contract_count": 1 if future else None,
                    "face_value": None if future else 1000000,
                }
            ],
        }
    )


def risk_parameter(data):
    point = data.points()[-1]
    return RiskParameterSnapshot.model_validate(
        {
            "position_id": "pos-1",
            "portfolio_version": 1,
            "valuation_as_of": datetime.fromisoformat(point.observed_at),
            "parameter_source": "vendor",
            "parameter_version": "parameter-fixture-v1",
            "data_quality": "verified",
            "market_value": 1000000,
            "modified_duration": 5,
            "convexity": 30,
            "cashflows_complete": True,
            "cashflows": [
                {
                    "payment_at": data.cutoff + timedelta(days=365),
                    "amount": 1000000,
                    "currency": "CNY",
                }
            ],
            "contract_price": point.value if data.context.requires_contract else None,
            "metadata": {"market_data_version": data.data_version},
            "provenance": {
                "instrument_id": data.context.contract or data.context.instrument_id,
                "currency": "CNY",
                "source": point.source,
                "source_version": point.source_version,
                "evidence_id": "unverified-client-claim",
                "observed_at": point.observed_at,
                "available_at": point.available_at,
                "retrieved_at": point.retrieved_at,
                "valid_until": data.cutoff + timedelta(days=1),
            },
        }
    )


def backtest(data):
    return BacktestEvidence(
        instrument_code=data.context.contract or data.context.instrument_id,
        data_snapshot_version=data.data_version,
        trade_count=0,
        order_count=0,
        zero_trade_reason="no_signal",
        backtest_started_at=data.market_marks()[0].observed_at,
        backtest_ended_at=data.market_marks()[-1].available_at,
    )


def test_source_studies_keep_server_inputs_and_actual_p4_gates(monkeypatch):
    data = bound()
    signals = [signal(asset_scope="cgb", instrument_id="10Y", available_at_verified=False)]
    original = Mock(
        return_value=(
            signals,
            data.market_marks(),
            [{"server_review": "current"}],
            data.data_version,
        )
    )
    monkeypatch.setattr(EventStudyRepository, "inputs", original)
    repo = SourceEventStudyRepository(data, factor_id=1)
    plan = study_plan(data)
    marks, version = repo.market_inputs(None, plan, "")
    assert marks[0].value == 1 and version == data.data_version
    conn, cursor = MagicMock(), MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    cursor.fetchone.return_value = None
    output = repo._run(conn, plan, execute=False)
    assert output["snapshot_sha256"] == data.data_version
    assert output["writes"] == 0 and output["llm_requests"] == 0
    assert output["applications"][0]["eligibility_state"] == "insufficient_samples"
    assert output["applications"][0]["windows"]["T"]["sample_count"] == 0
    original.assert_called_once_with(conn, plan, lock=False)
    assert (
        "event_historical_availability_unverified"
        in output["applications"][0]["windows"]["T"]["diagnostic_reason_counts"]
    )


@pytest.mark.parametrize("change", ["asset", "instrument", "metric", "factor", "calendar"])
def test_factor_study_never_mixes_applications_or_identities(monkeypatch, change):
    data = bound()
    s = signal(asset_scope="cgb", instrument_id="10Y")
    if change == "asset":
        s.asset_scope = "ust"
    elif change == "instrument":
        s.instrument_id = "5Y"
    elif change == "metric":
        s.target_metric = "credit_spread"
    elif change == "factor":
        s.factor_id = 999
    monkeypatch.setattr(
        EventStudyRepository, "inputs", Mock(return_value=([s], [], [], data.data_version))
    )
    plan = study_plan(data)
    if change == "calendar":
        plan.calendars["cgb"].timezone = "America/New_York"
    with pytest.raises(SourceBindingError):
        SourceEventStudyRepository(data, factor_id=1).inputs(None, plan)


def test_study_plan_cutoff_and_reference_must_match_source():
    data = bound()
    for changes in [
        {"snapshot_key": "another-key"},
        {"validation_cutoff_at": data.cutoff + timedelta(seconds=1)},
    ]:
        with pytest.raises(SourceBindingError):
            SourceEventStudyRepository(data).market_inputs(
                None, study_plan(data).model_copy(update=changes), ""
            )


def test_default_market_input_sql_is_unchanged_and_locked_when_requested():
    _, _, manifest = source_fixture()
    cursor = MagicMock()
    cursor.fetchone.return_value = {"result_json": manifest.model_dump_json()}
    data = bound()
    rows, version = EventStudyRepository().market_inputs(cursor, study_plan(data), " FOR UPDATE")
    assert rows[0].instrument_id == "10Y"
    sql, args = cursor.execute.call_args.args
    assert sql.endswith(" FOR UPDATE") and args == ("market-snapshot:b05-fixture",)
    assert version and not version.startswith("research-data:")


def test_forecast_uses_same_source_data_but_cannot_train_or_grant_qualification(monkeypatch):
    data = bound()
    service = ForecastEngineeringService(market_service=Mock())
    target = next(
        t
        for t in ForecastCapabilityRegistry().list(instrument_id="CN_GB_10Y")
        if t.forecast_type == "direction" and t.horizon == "1D"
    )
    monkeypatch.setattr(
        "backend.research.forecast.service.train_majority_direction",
        Mock(side_effect=AssertionError("no training")),
    )
    output = service.dataset_preview_from_source(target.target_key, data)
    assert output["source_binding"]["data_version"] == data.data_version
    assert output["dataset"]["market_data_version"] == data.data_version
    assert output["dataset"]["sample_count"] == 30
    assert output["dataset"]["qualification"] == "exploratory"
    assert (
        output["formal_qualification"] is False
        and output["result_state"] == "insufficient_evidence"
    )
    service.market_service.snapshot.assert_not_called()
    other_target = next(
        t
        for t in ForecastCapabilityRegistry().list(instrument_id="UST_10Y")
        if t.forecast_type == "direction"
    )
    with pytest.raises(SourceBindingError):
        service.dataset_preview_from_source(other_target.target_key, data)
    numeric = next(
        t
        for t in ForecastCapabilityRegistry().list(instrument_id="CN_GB_10Y")
        if t.forecast_type == "probability"
    )
    assert service.dataset_preview_from_source(numeric.target_key, data)["dataset"] is None


def test_default_market_input_still_rejects_missing_or_future_snapshot():
    data = bound()
    cursor = MagicMock()
    cursor.fetchone.return_value = None
    with pytest.raises(ValueError, match="不存在"):
        EventStudyRepository().market_inputs(cursor, study_plan(data), "")
    _, _, manifest = source_fixture()
    manifest.validation_cutoff_at += timedelta(days=1)
    cursor.fetchone.return_value = {"result_json": manifest.model_dump_json()}
    with pytest.raises(ValueError, match="截止"):
        EventStudyRepository().market_inputs(cursor, study_plan(data), "")


def test_study_and_forecast_repository_dispatch_keep_binding_and_original_preview(monkeypatch):
    data = bound()
    plan = study_plan(data)
    event_runner = Mock(return_value={"writes": 0, "dry_run": True})
    monkeypatch.setattr(EventStudyRepository, "run", event_runner)
    event = SourceEventStudyRepository(data).run(plan, execute=False)
    assert event["source_binding"]["data_version"] == data.data_version
    event_runner.assert_called_once_with(plan, execute=False)
    forecast_runner = Mock(return_value={"writes": 0, "dry_run": True})
    monkeypatch.setattr(ForecastAdmissionRepository, "run", forecast_runner)
    forecast = SourceForecastAdmissionRepository(data, "cn_gov_bond:CN_GB_10Y:yield:1D:direction")
    result = forecast.run(plan, execute=False)
    assert result["source_binding"]["data_version"] == data.data_version
    forecast_runner.assert_called_once_with(plan, execute=False)


def test_risk_receipts_are_not_granted_by_market_version_or_metadata():
    data = bound()
    parameter = risk_parameter(data)
    result = calculate_risk_from_sources(
        portfolio(data), [parameter], {"pos-1": data}, valuation_as_of=data.cutoff
    )
    assert not result.formal_eligible
    assert all(r.value is None for r in result.results)
    assert "missing_verified_server_receipt" in result.results[0].missing_reason
    assert "market_data_version:" + data.data_version in result.results[0].assumptions


def test_risk_persistence_digest_changes_with_data_even_when_parameters_are_missing():
    loader, request, manifest = source_fixture()
    first = loader.load(request)
    original = calculate_risk_from_sources(
        portfolio(first), [], {"pos-1": first}, valuation_as_of=first.cutoff
    )
    manifest.records[-1].value += 0.1
    revised = loader.load(request)
    second = calculate_risk_from_sources(
        portfolio(revised), [], {"pos-1": revised}, valuation_as_of=revised.cutoff
    )
    assert first.data_version != revised.data_version
    assert original.parameter_digest != second.parameter_digest
    assert all(r.value is None for r in original.results + second.results)


def test_source_forecast_admission_selects_one_exact_target_and_requires_persisted_p4(monkeypatch):
    data = bound()
    target = "cn_gov_bond:CN_GB_10Y:yield:1D:direction"
    repo = SourceForecastAdmissionRepository(data, target)
    assert [t.target_key for t in repo.targets()] == [target]
    assert len(ForecastAdmissionRepository().targets()) > 1
    # No temporary study or client claim can stand in for the existing publication receipt.
    monkeypatch.setattr(repo, "inputs", Mock(return_value=([], [], [], data.data_version)))
    monkeypatch.setattr(EventStudyRepository, "_run", Mock(return_value={"replayed": False}))
    with pytest.raises(ValueError, match="已持久化"):
        repo._admit(MagicMock(), study_plan(data), execute=False)
    other = SourceForecastAdmissionRepository(data, "us_treasury:UST_10Y:yield:1D:direction")
    with pytest.raises(SourceBindingError):
        other.targets()


@pytest.mark.parametrize(
    "change", ["position", "cutoff", "parameter-version", "source", "price", "unknown-position"]
)
def test_risk_rejects_mismatched_position_parameters_and_price(change):
    data = bound("cn_treasury_futures")
    contract, parameter = portfolio(data), risk_parameter(data)
    cutoff = data.cutoff
    if change == "position":
        contract.positions[0].instrument_id = "T2706"
    elif change == "cutoff":
        cutoff += timedelta(seconds=1)
    elif change == "parameter-version":
        parameter.metadata["market_data_version"] = "old-data"
    elif change == "source":
        parameter.provenance.source_version = "different-source-version"
    elif change == "price":
        parameter.contract_price += Decimal("1")
    else:
        parameter.position_id = "other-user-position"
    with pytest.raises(SourceBindingError):
        calculate_risk_from_sources(contract, [parameter], {"pos-1": data}, valuation_as_of=cutoff)


def test_backtest_calls_original_gate_and_keeps_formal_blocked():
    data = bound("cn_treasury_futures")
    # A labelled configured instrument fixture, not an actual registration or authorization.
    capability = get_capability("FCT_T_MAIN").model_copy(update={"instrument_code": "T2703"})
    result = assess_backtest_from_source(capability, ExecutionClass.FORMAL, backtest(data), data)
    assert result.formal_result is False and result.formal_status == "blocked"
    assert result.research_quality != "formal"


@pytest.mark.parametrize("change", ["alias", "version", "cutoff", "window", "scope"])
def test_backtest_cannot_borrow_alias_or_different_data(change):
    data = bound("cn_treasury_futures")
    capability = get_capability("FCT_T_MAIN").model_copy(update={"instrument_code": "T2703"})
    evidence = backtest(data)
    if change == "alias":
        evidence.instrument_code = "FCT_T_MAIN"
    elif change == "version":
        evidence.data_snapshot_version = "different-data"
    elif change == "cutoff":
        evidence.backtest_ended_at = data.cutoff + timedelta(seconds=1)
    elif change == "window":
        evidence.backtest_started_at -= timedelta(days=1)
    else:
        capability.asset_scope = "us_treasury"
    with pytest.raises(SourceBindingError):
        assess_backtest_from_source(capability, ExecutionClass.FORMAL, evidence, data)
