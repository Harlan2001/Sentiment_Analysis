from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import Mock, patch

import pytest
from pydantic import ValidationError

from backend.research.daily_chart import DailyChartService
from backend.research.forecast.registry import ForecastCapabilityRegistry
from backend.research.history_reader import BoundedHistoryReader
from backend.research.platform_readiness import FeatureDisabledError
from backend.research.user_summary import MarketSummary, UserSummaryService
from backend.strategy.p7_contracts import ExecutionClass
from backend.strategy.p7_service import list_capabilities
from tests.unit.research.test_source_reader import observation, snapshot

START, END = date(2026, 1, 1), date(2026, 1, 5)
AS_OF = datetime(2026, 1, 10, tzinfo=timezone.utc)
SECRET = "private-sql-url-token-path"
MARKET_FIELDS = {
    "status",
    "missing_conditions",
    "next_steps",
    "asset_scope",
    "asset_name",
    "instrument_id",
    "instrument_name",
    "metric_name",
    "unit",
    "source_name",
    "contract",
    "contract_options",
    "latest_date",
    "latest_value",
    "change_value",
    "change_unit",
    "valid_days",
    "coverage_note",
}
CAP_FIELDS = {"name", "status", "missing_conditions", "next_steps"}


@pytest.fixture
def summary_setup():
    history, config, customer, repo = Mock(), Mock(), Mock(), Mock()
    history.return_value.read_window.return_value = [{"day": START, "value": 0}]
    config.return_value = object()
    from backend.market_data.contracts import DataReply

    records = [observation(source=SECRET, source_version=SECRET)]
    customer.return_value.read.return_value = DataReply(
        state="available", message=SECRET, records=records
    )
    repo.return_value.get.return_value = snapshot(records)
    reader = BoundedHistoryReader(
        history_factory=history,
        config_loader=config,
        customer_factory=customer,
        snapshot_factory=repo,
    )
    return UserSummaryService(reader), history, config, customer, repo


def panel(service, mode="snapshot", **kwargs):
    params = {"start": START, "end": END, "as_of": AS_OF, "selector": "10Y"}
    if mode == "snapshot":
        params["snapshot_key"] = "b02-test"
    return service.panel("cgb", mode, **{**params, **kwargs})


def coverage(service, mode="snapshot", **kwargs):
    params = {"start": START, "end": END, "as_of": AS_OF}
    if mode == "snapshot":
        params["snapshot_key"] = "b02-test"
    return service.coverage(mode, **{**params, **kwargs})


def test_panel_has_exact_whitelist_chinese_status_and_no_diagnostic(summary_setup):
    service, *_ = summary_setup
    result = panel(service)
    data = result.model_dump()
    assert set(data) == {"market", "capabilities"}
    assert set(data["market"]) == MARKET_FIELDS
    assert all(set(c) == CAP_FIELDS for c in data["capabilities"])
    assert data["market"]["status"] == "可查看"
    assert data["market"]["latest_value"] == 0
    assert data["market"]["source_name"] == "固定快照"
    assert SECRET not in result.model_dump_json()
    for name in [
        "source_version",
        "data_snapshot_id",
        "evidence",
        "components",
        "read_at",
        "auth_mode",
    ]:
        assert name not in result.model_dump_json()
    assert all(c.status in {"待核验", "尚未开放", "口径不适用"} for c in result.capabilities)
    assert all(c.missing_conditions and c.next_steps for c in result.capabilities)


def test_public_models_reject_extra_diagnostic_fields(summary_setup):
    result = panel(summary_setup[0]).market.model_dump()
    with pytest.raises(ValidationError):
        MarketSummary(**result, diagnostic=SECRET)


def test_yield_change_is_bp_and_previous_valid_day(summary_setup):
    service, _, _, _, repo = summary_setup
    repo.return_value.get.return_value = snapshot(
        [
            observation(
                observed_at=AS_OF.replace(day=1),
                available_at=AS_OF.replace(day=1),
                retrieved_at=AS_OF.replace(day=1),
                value=1.1,
            ),
            observation(value=1.2),
        ]
    )
    result = panel(service).market
    assert result.latest_value == 1.2 and result.change_value == 10
    assert result.change_unit == "基点" and result.valid_days == 2


@pytest.mark.parametrize(
    "state,status",
    [
        ("timeout", "暂时不可用"),
        ("connection_error", "暂时不可用"),
        ("unauthorized", "暂无访问权限"),
        ("forbidden", "暂无访问权限"),
        ("missing_fields", "数据待补齐"),
        ("invalid_data", "数据待核对"),
        ("not_configured", "尚未接入"),
        ("configuration_error", "接入待完善"),
        ("not_found", "暂无数据"),
    ],
)
def test_customer_state_is_chinese_safe_and_never_falls_back(summary_setup, state, status):
    service, history, _, customer, repo = summary_setup
    customer.return_value.read.return_value.state = state
    result = panel(service, "customer")
    assert result.market.status == status
    assert result.market.latest_value is None and result.market.missing_conditions
    assert SECRET not in result.model_dump_json()
    assert result.market.next_steps
    history.assert_not_called()
    repo.assert_not_called()


@pytest.mark.parametrize("mode", ["customer", "snapshot"])
def test_coverage_one_external_read_for_sixteen_targets(summary_setup, mode):
    service, history, config, customer, repo = summary_setup
    result = coverage(service, mode)
    assert len(result.items) == 16
    assert all(set(i.model_dump()) == MARKET_FIELDS for i in result.items)
    assert SECRET not in result.model_dump_json()
    assert all(
        i.status == "待选择合约" for i in result.items if i.asset_scope == "cn_treasury_futures"
    )
    history.assert_not_called()
    if mode == "customer":
        config.assert_called_once()
        customer.return_value.read.assert_called_once_with(cutoff=AS_OF, limit=200)
        repo.assert_not_called()
    else:
        repo.return_value.get.assert_called_once_with("b02-test")
        config.assert_not_called()


def test_legacy_coverage_keeps_its_own_curves_and_never_claims_historical_eligibility(
    summary_setup,
):
    service, history, config, customer, repo = summary_setup
    result = coverage(service, "legacy", as_of=None)
    assert len(result.items) == 23
    assert history.return_value.read_window.call_count == 23
    credits = [i for i in result.items if i.asset_scope == "credit_bond"]
    assert len(credits) == 6 and all(i.unit == "基点" for i in credits)
    assert all(i.status != "可查看" for i in result.items)
    for unused in (config, customer, repo):
        unused.assert_not_called()


def test_futures_options_are_only_visible_in_window_and_do_not_guess_contract(summary_setup):
    service, _, _, _, repo = summary_setup
    records = [
        observation(
            asset_scope="cn_treasury_futures",
            instrument_id="FUT_T",
            dataset_kind="futures_price",
            metric=m,
            value=100,
            unit="price_per_100_face",
            contract="T2703",
        )
        for m in ["open", "high", "low", "close"]
    ]
    repo.return_value.get.return_value = snapshot(records)
    without = coverage(service)
    t = next(i for i in without.items if i.instrument_id == "FUT_T")
    assert t.status == "待选择合约" and t.contract is None and t.contract_options == ["T2703"]
    with_contract = coverage(service, contract="T2703")
    t = next(i for i in with_contract.items if i.instrument_id == "FUT_T")
    assert t.status == "可查看" and t.latest_value == 100
    assert all(
        i.status == "待选择合约"
        for i in with_contract.items
        if i.asset_scope == "cn_treasury_futures" and i.instrument_id != "FUT_T"
    )
    assert coverage(service, start=date(2026, 1, 3)).items[-6].contract_options == []


def test_credit_and_member_metrics_never_borrow_forecast_or_backtest_eligibility(summary_setup):
    service, *_ = summary_setup
    gate = Mock(return_value={"allowed": False, "reasons": [SECRET]})
    service.strategy_gate = gate
    result = service.panel(
        "credit", "customer", start=START, end=END, as_of=AS_OF, instrument_id="AAA_MTN_10Y"
    )
    assert next(c for c in result.capabilities if c.name == "预测").status == "口径不适用"
    result = service.panel(
        "futures",
        "customer",
        start=START,
        end=END,
        as_of=AS_OF,
        selector="T",
        metric="member_long_short_ratio",
    )
    assert next(c for c in result.capabilities if c.name == "预测").status == "口径不适用"
    service.panel(
        "futures",
        "customer",
        start=START,
        end=END,
        as_of=AS_OF,
        selector="T",
        metric="close",
        contract="T2703",
    )
    gate.assert_called_with("T2703", ExecutionClass.FORMAL)
    assert all(call.args[0] != "FCT_T_MAIN" for call in gate.call_args_list)


def test_even_formal_registry_or_gate_does_not_grant_execution(summary_setup):
    service, *_ = summary_setup
    before = [c.model_dump_json() for c in list_capabilities()]
    target = ForecastCapabilityRegistry().list(
        asset_scope="cn_gov_bond", instrument_id="CN_GB_10Y"
    )[1]
    target = target.model_copy(
        update={
            "capability_status": "formal",
            "forecast_type": "direction",
            "horizon": "1D",
            "capability_reason": SECRET,
        }
    )
    service.registry = Mock()
    service.registry.list.return_value = [target]
    service.strategy_gate = Mock(return_value={"allowed": True, "reasons": [SECRET]})
    result = panel(service)
    assert next(c for c in result.capabilities if c.name == "预测").status == "待核验"
    assert next(c for c in result.capabilities if c.name == "正式回测").status == "待核验"
    assert before == [c.model_dump_json() for c in list_capabilities()]
    assert SECRET not in result.model_dump_json()


def test_gate_errors_degrade_independently_without_hiding_market(summary_setup):
    service, *_ = summary_setup
    service.registry = Mock()
    service.registry.list.side_effect = RuntimeError(SECRET)
    service.strategy_gate = Mock(side_effect=RuntimeError(SECRET))
    result = panel(service)
    assert result.market.status == "可查看"
    assert SECRET not in result.model_dump_json()
    assert all(c.status == "待核验" for c in result.capabilities)


def test_flags_only_downgrade_and_skip_io(summary_setup, monkeypatch):
    service, history, config, customer, repo = summary_setup
    for flag in [
        "MARKET_DATA",
        "EVENT_RESEARCH",
        "FACTOR_RESEARCH",
        "FORECAST_RESEARCH",
        "PORTFOLIO_RESEARCH",
        "STRATEGY_RESEARCH",
    ]:
        monkeypatch.setenv(f"P8_FEATURE_{flag}_ENABLED", "false")
    result = panel(service)
    assert result.market.status == "功能暂不可用"
    assert all(c.status == "暂时不可用" for c in result.capabilities)
    assert all(i.status == "功能暂不可用" for i in coverage(service).items)
    for unused in (history, config, customer, repo):
        unused.assert_not_called()


@pytest.mark.parametrize(
    "error,status",
    [
        (ValueError(SECRET), "接入待完善"),
        (OSError(SECRET), "接入待完善"),
        (RuntimeError(SECRET), "暂时不可用"),
    ],
)
def test_coverage_setup_errors_do_not_leak_or_break_futures_rows(summary_setup, error, status):
    service, history, config, _, repo = summary_setup
    config.side_effect = error
    result = coverage(service, "customer")
    assert len(result.items) == 16 and all(i.status == status for i in result.items)
    assert SECRET not in result.model_dump_json()
    history.assert_not_called()
    repo.assert_not_called()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"start": END, "end": START},
        {"start": date(2020, 1, 1)},
        {"as_of": datetime(2099, 1, 1, tzinfo=timezone.utc)},
        {"as_of": datetime(2026, 1, 10)},
        {"as_of": AS_OF.replace(day=1)},
        {"snapshot_key": "../private"},
        {"contract": "T2703secret"},
    ],
)
def test_bad_coverage_request_before_io(summary_setup, kwargs):
    service, *factories = summary_setup
    with pytest.raises(ValueError):
        coverage(service, **kwargs)
    for factory in factories:
        factory.assert_not_called()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"horizon": "2D"},
        {"forecast_type": "unknown"},
        {"source_version": ""},
        {"snapshot_key": "../private"},
        {"selector": "unknown"},
    ],
)
def test_bad_panel_request_before_io(summary_setup, kwargs):
    service, *factories = summary_setup
    with pytest.raises(ValueError):
        panel(service, **kwargs)
    for factory in factories:
        factory.assert_not_called()


@pytest.mark.parametrize(
    "error,status",
    [
        (FeatureDisabledError(SECRET), "功能暂不可用"),
        (RuntimeError(SECRET), "暂时不可用"),
    ],
)
def test_chart_exceptions_are_not_exposed(summary_setup, monkeypatch, error, status):
    service, *_ = summary_setup
    monkeypatch.setattr(DailyChartService, "chart", Mock(side_effect=error))
    result = panel(service)
    assert result.market.status == status and result.market.latest_value is None
    assert SECRET not in result.model_dump_json()


def test_incomplete_price_conditions_are_chinese_not_issue_codes(summary_setup):
    service, _, _, _, repo = summary_setup
    repo.return_value.get.return_value = snapshot(
        [
            observation(
                asset_scope="cn_treasury_futures",
                instrument_id="FUT_T",
                dataset_kind="futures_price",
                metric="close",
                value=100,
                unit="price_per_100_face",
                contract="T2703",
            )
        ]
    )
    result = service.panel(
        "futures",
        "snapshot",
        start=START,
        end=END,
        as_of=AS_OF,
        snapshot_key="b02-test",
        selector="T",
        metric="ohlc",
        contract="T2703",
    )
    assert result.market.status == "数据不足" and result.market.latest_value is None
    assert "开盘、最高、最低、收盘四价尚未齐全" in result.market.missing_conditions
    assert "incomplete_ohlc" not in result.model_dump_json()


def test_truncated_read_explains_next_step_without_counts_or_versions(summary_setup):
    service, *_ = summary_setup
    chart = DailyChartService(service.reader).chart(
        "cgb",
        "customer",
        start=START,
        end=END,
        as_of=AS_OF,
        selector="10Y",
    )
    chart.history.possibly_truncated = True
    with patch.object(DailyChartService, "chart", return_value=chart):
        result = panel(service, "customer")
    assert "数量上限" in "".join(result.market.missing_conditions)
    assert result.market.next_steps == ["缩小日期范围后重新核验数据覆盖"]


def test_missing_snapshot_and_invalid_batches_are_safe_for_all_rows(summary_setup):
    service, _, config, customer, repo = summary_setup
    repo.return_value.get.return_value = None
    assert all(i.status == "暂无数据" for i in coverage(service).items)
    repo.return_value.get.side_effect = ValueError(SECRET)
    assert all(i.status == "数据待核对" for i in coverage(service).items)
    repo.return_value.get.side_effect = RuntimeError(SECRET)
    assert all(i.status == "暂时不可用" for i in coverage(service).items)
    repo.return_value.get.side_effect = None
    manifest = snapshot([observation()])
    manifest.validation_cutoff_at = AS_OF.replace(year=2099)
    repo.return_value.get.return_value = manifest
    assert all(i.status == "数据待核对" for i in coverage(service).items)
    config.return_value = None
    assert all(i.status == "尚未接入" for i in coverage(service, "customer").items)
    config.return_value = object()
    customer.return_value.read.return_value.state = "timeout"
    assert all(i.status == "暂时不可用" for i in coverage(service, "customer").items)
    customer.return_value.read.return_value.state = "available"
    customer.return_value.read.return_value.records = [observation(), observation()]
    assert all(i.status == "数据待核对" for i in coverage(service, "customer").items)
    customer.return_value.read.return_value.records = [observation()] * 201
    assert all(i.status == "数据待核对" for i in coverage(service, "customer").items)


def test_invalid_mode_and_spurious_snapshot_or_contract_do_not_read(summary_setup):
    service, *factories = summary_setup
    for mode, kwargs in [
        ("auto", {}),
        ("customer", {"snapshot_key": "not-customer"}),
        ("snapshot", {"asset_scope": "cgb", "contract": "T2703"}),
    ]:
        with pytest.raises(ValueError):
            coverage(service, mode, **kwargs)
    for factory in factories:
        factory.assert_not_called()
