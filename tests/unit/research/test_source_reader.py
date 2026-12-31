from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from backend.market_data.contracts import DataReply, Observation, ValidationSnapshot
from backend.research.platform_readiness import FeatureDisabledError
from backend.research.source_reader import UnifiedSourceReader
from tests.unit.research.test_market_service import service

AT = datetime(2026, 1, 2, tzinfo=timezone.utc)


def observation(**updates):
    payload = dict(
        asset_scope="cn_gov_bond",
        instrument_id="CN_GB_10Y",
        dataset_kind="curve_yield",
        metric="yield",
        value=0,
        unit="percent",
        observed_at=AT,
        available_at=AT,
        available_at_basis="source_published_at",
        retrieved_at=AT,
        source="customer-source",
        source_version="version-1",
        quality_status="available",
    )
    return Observation(**{**payload, **updates})


def snapshot(records):
    return ValidationSnapshot(
        snapshot_key="b02-test",
        validation_cutoff_at=AT,
        observation_anchor_date=AT.date(),
        records=records,
        limitations=["测试快照"],
    )


@pytest.fixture
def sources():
    legacy, loader, customer, repo = (
        Mock(side_effect=AssertionError("未选来源被调用")),
        Mock(),
        Mock(),
        Mock(),
    )
    loader.return_value = object()
    customer.return_value.read.return_value = DataReply(
        state="available",
        message="customer reply",
        records=[observation()],
    )
    repo.return_value.get.return_value = snapshot([observation()])
    reader = UnifiedSourceReader(
        legacy_factory=legacy,
        config_loader=loader,
        customer_factory=customer,
        snapshot_factory=repo,
    )
    return reader, legacy, loader, customer, repo


@pytest.mark.parametrize(
    "scope,selector,metric,unit",
    [
        ("cgb", "10Y", "yield", "percent"),
        ("credit", "10Y", "credit_spread", "bp"),
        ("futures", "T", "member_long_short_ratio", "ratio"),
        ("ust", "10Y", "yield", "percent"),
    ],
)
def test_legacy_reads_canonical_instrument_only(sources, scope, selector, metric, unit):
    reader, legacy, loader, customer, repo = sources
    legacy.side_effect = None
    legacy.return_value = service()
    result = reader.read(scope, "legacy", selector=selector, limit=2)
    assert result.state in {"available", "partial"}
    assert len(result.points) == 2
    assert all(p.metric == metric and p.unit == unit for p in result.points)
    assert all(p.available_at is None and p.source_version is None for p in result.points)
    assert result.possibly_truncated
    loader.assert_not_called()
    customer.assert_not_called()
    repo.assert_not_called()


def test_customer_is_lazy_bounded_and_preserves_zero_and_provenance(sources):
    reader, legacy, loader, customer, repo = sources
    result = reader.read("cgb", "customer", selector="10Y", limit=20)
    assert result.state == "available"
    assert result.points[0].value == 0
    assert result.points[0].source_version == "version-1"
    assert result.points[0].available_at == AT
    assert result.source_mode == result.context.source_mode == "customer"
    assert result.upstream_record_count == result.matched_record_count == 1
    customer.return_value.read.assert_called_once_with(
        cutoff=result.read_at,
        asset_scope="cn_gov_bond",
        limit=20,
    )
    legacy.assert_not_called()
    repo.assert_not_called()


@pytest.mark.parametrize(
    "state",
    [
        "not_configured",
        "configuration_error",
        "timeout",
        "missing_fields",
        "invalid_data",
        "connection_error",
        "not_found",
    ],
)
def test_customer_failures_never_fall_back_or_accept_records(sources, state):
    reader, legacy, _, customer, repo = sources
    customer.return_value.read.return_value = DataReply(
        state=state,
        message="安全的失败提示",
        records=[observation()],
    )
    result = reader.read("cgb", "customer", selector="10Y")
    assert result.state == state
    assert result.points == []
    assert result.message == "安全的失败提示"
    legacy.assert_not_called()
    repo.assert_not_called()


@pytest.mark.parametrize(
    "exc,state",
    [
        (ValueError("secret-token"), "configuration_error"),
        (OSError("secret-path"), "configuration_error"),
        (RuntimeError("secret-url"), "connection_error"),
    ],
)
def test_customer_unexpected_errors_are_sanitized_and_isolated(sources, exc, state):
    reader, legacy, loader, _, repo = sources
    loader.side_effect = exc
    result = reader.read("cgb", "customer", selector="10Y")
    assert result.state == state
    assert "secret" not in result.model_dump_json()
    legacy.assert_not_called()
    repo.assert_not_called()
    # 单资产失败不污染后续请求或切换来源。
    assert (
        reader.read("ust", "snapshot", selector="10Y", snapshot_key="b02-test").state == "partial"
    )


def test_unconfigured_customer_does_not_open_adapter(sources):
    reader, legacy, loader, customer, repo = sources
    loader.return_value = None
    assert reader.read("cgb", "customer", selector="10Y").state == "not_configured"
    customer.assert_not_called()
    legacy.assert_not_called()
    repo.assert_not_called()


def test_snapshot_requires_explicit_key_and_never_loads_customer(sources):
    reader, legacy, loader, customer, repo = sources
    result = reader.read("cgb", "snapshot", selector="10Y", snapshot_key="b02-test")
    assert result.state == "available"
    assert result.snapshot_key == "b02-test"
    assert result.snapshot_cutoff_at == AT
    assert result.points[0].source_version == "version-1"
    assert "固定功能验收快照，非实时行情" in result.limitations
    repo.return_value.get.assert_called_once_with("b02-test")
    legacy.assert_not_called()
    loader.assert_not_called()
    customer.assert_not_called()


def test_snapshot_missing_corrupt_or_unavailable_never_uses_other_sources(sources):
    reader, legacy, loader, _, repo = sources
    repo.return_value.get.return_value = None
    assert (
        reader.read("cgb", "snapshot", selector="10Y", snapshot_key="missing").state == "not_found"
    )
    repo.return_value.get.side_effect = ValueError("private details")
    assert (
        reader.read("cgb", "snapshot", selector="10Y", snapshot_key="bad").state == "invalid_data"
    )
    repo.return_value.get.side_effect = RuntimeError("private details")
    result = reader.read("cgb", "snapshot", selector="10Y", snapshot_key="down")
    assert result.state == "connection_error" and "private" not in result.model_dump_json()
    legacy.assert_not_called()
    loader.assert_not_called()


@pytest.mark.parametrize("mode", ["customer", "snapshot"])
def test_filters_asset_instrument_metric_contract_and_preserves_null(sources, mode):
    reader, _, _, customer, repo = sources
    records = [
        observation(),
        observation(instrument_id="CN_GB_5Y"),
        observation(asset_scope="us_treasury", instrument_id="UST_10Y"),
    ]
    records[0] = observation(value=None, quality_status="missing")
    customer.return_value.read.return_value = DataReply(
        state="partial", message="ok", records=records
    )
    repo.return_value.get.return_value = snapshot(records)
    result = reader.read(
        "cgb", mode, selector="10Y", **({"snapshot_key": "b02-test"} if mode == "snapshot" else {})
    )
    assert result.state == "partial" and len(result.points) == 1
    assert result.points[0].value is None
    assert result.upstream_record_count == 3 and result.matched_record_count == 1


def test_partial_customer_limit_is_not_complete_coverage(sources):
    reader, _, _, customer, _ = sources
    customer.return_value.read.return_value = DataReply(
        state="available",
        message="ok",
        records=[observation(), observation(instrument_id="CN_GB_5Y")],
    )
    result = reader.read("cgb", "customer", selector="10Y", limit=2)
    assert result.possibly_truncated and result.state == "partial"
    missing = reader.read("cgb", "customer", selector="2Y", limit=2)
    assert missing.points == [] and missing.state == "partial"


def test_snapshot_filters_before_limiting(sources):
    reader, _, _, _, repo = sources
    records = [
        observation(instrument_id="CN_GB_5Y"),
        observation(),
        observation(observed_at=AT.replace(day=1)),
        observation(observed_at=AT.replace(year=2025)),
    ]
    repo.return_value.get.return_value = snapshot(records)
    result = reader.read("cgb", "snapshot", selector="10Y", snapshot_key="b02-test", limit=2)
    assert result.upstream_record_count == 4 and result.matched_record_count == 3
    assert len(result.points) == 2 and result.possibly_truncated and result.state == "partial"


def test_futures_contract_selection_does_not_merge_prices_or_assemble_candles(sources):
    reader, _, _, customer, _ = sources
    records = [
        observation(
            asset_scope="cn_treasury_futures",
            instrument_id="FUT_T",
            dataset_kind="futures_price",
            metric=m,
            value=100,
            unit="price_per_100_face",
            contract=c,
        )
        for c in ["T2703", "T2706"]
        for m in ["open", "close"]
    ]
    customer.return_value.read.return_value = DataReply(
        state="available", message="ok", records=records
    )
    result = reader.read("futures", "customer", selector="T", metric="ohlc", contract="T2703")
    assert len(result.points) == 2 and result.state == "partial"
    assert {p.contract for p in result.points} == {"T2703"}
    assert {p.metric for p in result.points} == {"open", "close"}
    close = reader.read("futures", "customer", selector="T", metric="close", contract="T2706")
    assert len(close.points) == 1 and close.points[0].contract == "T2706"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"source_mode": "bogus"},
        {"limit": 1},
        {"limit": 201},
        {"source_mode": "snapshot"},
        {"source_mode": "snapshot", "snapshot_key": "../x"},
        {"snapshot_key": "not-customer"},
        {"instrument_id": "AAA_MTN_10Y"},
        {"selector": "4Y"},
        {"metric": "credit_spread"},
    ],
)
def test_invalid_request_rejected_before_io(sources, kwargs):
    reader, legacy, loader, customer, repo = sources
    with pytest.raises(ValueError):
        reader.read(
            **{"asset_scope": "cgb", "source_mode": "customer", "selector": "10Y", **kwargs}
        )
    for factory in (legacy, loader, customer, repo):
        factory.assert_not_called()


def test_disabled_asset_blocks_all_source_io(sources, monkeypatch):
    reader, legacy, loader, customer, repo = sources

    def disabled(*args):
        raise FeatureDisabledError("disabled")

    monkeypatch.setattr("backend.research.source_reader.require_feature", disabled)
    with pytest.raises(FeatureDisabledError):
        reader.read("cgb", "customer", selector="10Y")
    for factory in (legacy, loader, customer, repo):
        factory.assert_not_called()


def test_duplicate_customer_batch_and_future_observation_are_rejected(sources):
    reader, _, _, customer, _ = sources
    customer.return_value.read.return_value = DataReply(
        state="available",
        message="ok",
        records=[observation(), observation()],
    )
    assert reader.read("cgb", "customer", selector="10Y").state == "invalid_data"
    future = AT.replace(year=2099)
    customer.return_value.read.return_value.records = [
        observation(
            observed_at=future,
            available_at=future,
            retrieved_at=future,
        )
    ]
    assert reader.read("cgb", "customer", selector="10Y").points == []


@pytest.mark.parametrize(
    "mutation,state",
    [
        ("error", "connection_error"),
        ("no_instrument", "not_found"),
        ("unit", "invalid_data"),
        ("metric", "invalid_data"),
        ("point_unit", "invalid_data"),
        ("empty", "partial"),
        ("nan", "invalid_data"),
    ],
)
def test_legacy_invalid_and_empty_results_are_not_filled(sources, mutation, state):
    reader, legacy, loader, _, repo = sources
    data = service().snapshot("cgb", selector="10Y", limit=2)
    if mutation == "error":
        data.quality.status = "error"
    elif mutation == "no_instrument":
        data.instruments.clear()
    elif mutation == "empty":
        data.instruments[0].series.clear()
    elif mutation == "point_unit":
        data.instruments[0].series[0].unit = "ratio"
    elif mutation == "nan":
        data.instruments[0].series[0].value = float("nan")
    else:
        setattr(data.instruments[0], mutation, "wrong")
    legacy.side_effect = None
    legacy.return_value.snapshot.return_value = data
    result = reader.read("cgb", "legacy", selector="10Y")
    assert result.state == state and result.points == []
    loader.assert_not_called()
    repo.assert_not_called()


def test_future_snapshot_manifest_is_invalid(sources):
    reader, _, _, _, repo = sources
    manifest = snapshot([observation()])
    manifest.validation_cutoff_at = AT.replace(year=2099)
    repo.return_value.get.return_value = manifest
    assert (
        reader.read("cgb", "snapshot", selector="10Y", snapshot_key="future").state
        == "invalid_data"
    )


def test_customer_credit_and_member_contract_provenance(sources):
    reader, _, _, customer, _ = sources
    customer.return_value.read.return_value = DataReply(
        state="available",
        message="ok",
        records=[
            observation(
                asset_scope="credit_bond",
                instrument_id="AAA_MTN_10Y",
                rating="AAA",
                curve_type="medium_term_note",
            ),
        ],
    )
    result = reader.read("credit", "customer", selector="10Y")
    assert result.context.instrument_id == "AAA_MTN_10Y"
    assert result.points[0].metric == "yield" and result.points[0].unit == "percent"
    customer.return_value.read.return_value.records = [
        observation(
            asset_scope="cn_treasury_futures",
            instrument_id="FUT_T",
            dataset_kind="member_positions",
            metric="member_long_short_ratio",
            unit="ratio",
            contract="T2703",
        )
    ]
    members = reader.read("futures", "customer", selector="T", dataset_kind="member_positions")
    assert members.points[0].metric == "member_long_short_ratio"
    assert members.points[0].contract == "T2703"


def test_partial_upstream_never_promotes_target_to_available(sources):
    reader, _, _, customer, _ = sources
    customer.return_value.read.return_value.state = "partial"
    assert reader.read("cgb", "customer", selector="10Y").state == "partial"


def test_legacy_runtime_gate_is_not_swallowed(sources):
    reader, legacy, *_ = sources
    legacy.side_effect = FeatureDisabledError("disabled")
    with pytest.raises(FeatureDisabledError):
        reader.read("cgb", "legacy", selector="10Y")


def test_default_reader_has_no_external_market_connection():
    reader = UnifiedSourceReader()
    result = reader.read("cgb", "customer", selector="10Y")
    assert result.state == "not_configured"
    assert result.points == []
