from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import Mock

import pytest
from pymysql.err import OperationalError

from backend.market_data.contracts import DataReply, ValidationSnapshot
from backend.research.history_reader import BoundedHistoryReader
from backend.research.platform_readiness import FeatureDisabledError
from tests.unit.research.test_source_reader import observation, snapshot

START, END = date(2026, 1, 1), date(2026, 1, 5)
CUTOFF = datetime(2026, 1, 10, tzinfo=timezone.utc)


@pytest.fixture
def setup_reader():
    history, loader, customer, repo = Mock(), Mock(), Mock(), Mock()
    history.return_value.read_window.return_value = [{"day": START, "value": 0}]
    loader.return_value = object()
    customer.return_value.read.return_value = DataReply(
        state="available",
        message="ok",
        records=[observation()],
    )
    repo.return_value.get.return_value = snapshot([observation()])
    reader = BoundedHistoryReader(
        history_factory=history,
        config_loader=loader,
        customer_factory=customer,
        snapshot_factory=repo,
    )
    return reader, history, loader, customer, repo


def read(reader, mode="snapshot", **kwargs):
    params = {"start": START, "end": END, "selector": "10Y"}
    if mode == "snapshot":
        params["snapshot_key"] = "b02-test"
    return reader.read_window("cgb", mode, **{**params, **kwargs})


def test_real_window_legacy_is_bounded_and_not_historical_asof(setup_reader):
    reader, history, loader, customer, repo = setup_reader
    result = read(reader, "legacy")
    ctx, start, end = history.return_value.read_window.call_args.args
    assert (ctx.instrument_id, start, end) == ("CN_GB_10Y", START, END)
    assert result.coverage == "queried_window" and result.points[0].value == 0
    assert result.points[0].source_version is None and not result.point_in_time_verified
    history.reset_mock()
    assert read(reader, "legacy", as_of=CUTOFF).points == []
    history.assert_not_called()
    for unused in (loader, customer, repo):
        unused.assert_not_called()


def test_snapshot_cutoff_filter_and_provenance(setup_reader):
    reader, history, loader, _, repo = setup_reader
    result = read(reader, as_of=CUTOFF)
    assert result.points[0].available_at_basis == "source_published_at"
    assert result.point_in_time_verified and result.coverage == "snapshot_manifest"
    assert result.snapshot_cutoff_at == datetime(2026, 1, 2, tzinfo=timezone.utc)
    history.assert_not_called()
    loader.assert_not_called()
    # 可获得时间晚于as_of时，不能使用这个样本，即使观测日更早。
    late = observation(available_at=CUTOFF, retrieved_at=CUTOFF)
    manifest = ValidationSnapshot(
        snapshot_key="late",
        validation_cutoff_at=CUTOFF,
        observation_anchor_date=START,
        records=[late],
    )
    repo.return_value.get.return_value = manifest
    assert read(reader, as_of=datetime(2026, 1, 6, tzinfo=timezone.utc)).points == []


def test_customer_cutoff_is_passed_and_never_claims_full_coverage(setup_reader):
    reader, history, _, customer, repo = setup_reader
    result = read(reader, "customer", as_of=CUTOFF)
    customer.return_value.read.assert_called_once_with(
        cutoff=CUTOFF, asset_scope="cn_gov_bond", limit=200
    )
    assert result.coverage == "unknown" and result.state == "partial"
    assert len(result.points) == 1
    history.assert_not_called()
    repo.assert_not_called()


@pytest.mark.parametrize("state", ["timeout", "unauthorized", "forbidden", "invalid_data"])
def test_customer_failure_does_not_retry_source(setup_reader, state):
    reader, history, _, customer, repo = setup_reader
    customer.return_value.read.return_value.state = state
    result = read(reader, "customer")
    assert result.state == state and result.points == []
    history.assert_not_called()
    repo.assert_not_called()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"start": END, "end": START},
        {"start": date(2024, 1, 1)},
        {"as_of": datetime(2099, 1, 1, tzinfo=timezone.utc)},
        {"as_of": datetime(2026, 1, 10)},
        {"as_of": datetime(2026, 1, 1, tzinfo=timezone.utc)},
        {"snapshot_key": None},
        {"snapshot_key": "../bad"},
        {"metric": "credit_spread"},
    ],
)
def test_bad_window_or_identity_has_no_io(setup_reader, kwargs):
    reader, *factories = setup_reader
    with pytest.raises(ValueError):
        read(reader, **kwargs)
    for factory in factories:
        factory.assert_not_called()


def test_configuration_missing_snapshot_missing_and_errors_are_sanitized(setup_reader):
    reader, history, loader, customer, repo = setup_reader
    loader.return_value = None
    assert read(reader, "customer").state == "not_configured"
    loader.side_effect = OSError("secret")
    assert read(reader, "customer").state == "configuration_error"
    customer.assert_not_called()
    repo.return_value.get.return_value = None
    assert read(reader).state == "not_found"
    repo.return_value.get.side_effect = ValueError("secret")
    assert read(reader).state == "invalid_data"
    repo.return_value.get.side_effect = RuntimeError("secret")
    result = read(reader)
    assert result.state == "connection_error" and "secret" not in result.model_dump_json()
    history.assert_not_called()


def test_revision_duplicates_future_manifest_and_oversized_batch_rejected(setup_reader):
    reader, _, _, customer, repo = setup_reader
    customer.return_value.read.return_value.records = [observation(), observation()]
    assert read(reader, "customer").state == "invalid_data"
    customer.return_value.read.return_value.records = [observation()] * 201
    assert read(reader, "customer").state == "invalid_data"
    manifest = snapshot([observation()])
    manifest.validation_cutoff_at = CUTOFF.replace(year=2099)
    repo.return_value.get.return_value = manifest
    assert read(reader).state == "invalid_data"
    manifest.validation_cutoff_at = CUTOFF
    manifest.records = [observation()] * 201
    assert read(reader).state == "invalid_data"


def test_legacy_sentinel_drops_incomplete_member_day_and_null_short_not_zero(setup_reader):
    reader, history, *_ = setup_reader
    history.return_value.read_window.return_value = [
        {"day": START, "contract": "T2703", "long_total": 10, "short_total": 5},
        {"day": START, "contract": "T2706", "long_total": 20, "short_total": 10},
        {"day": END, "contract": "T2703", "long_total": None, "short_total": 0},
    ]
    result = reader.read_window("futures", "legacy", start=START, end=END, selector="T")
    assert result.points[0].contract == "T2706" and result.points[0].value == 2
    assert result.points[1].value is None
    history.return_value.read_window.return_value = [
        {"day": START, "contract": f"T{i:04}", "long_total": i, "short_total": 1}
        for i in range(201)
    ]
    result = reader.read_window("futures", "legacy", start=START, end=END, selector="T")
    assert result.points == [] and result.possibly_truncated and result.coverage == "truncated"


def test_disabled_asset_and_wrong_snapshot_parameter_no_io(setup_reader, monkeypatch):
    reader, *factories = setup_reader
    with pytest.raises(ValueError):
        read(reader, "customer", snapshot_key="wrong-mode")

    def disabled(*args):
        raise FeatureDisabledError("disabled")

    monkeypatch.setattr("backend.research.history_reader.require_feature", disabled)
    with pytest.raises(FeatureDisabledError):
        read(reader)
    for factory in factories:
        factory.assert_not_called()


def test_legacy_runtime_feature_error_not_hidden(setup_reader):
    reader, history, *_ = setup_reader
    history.side_effect = FeatureDisabledError("disabled")
    with pytest.raises(FeatureDisabledError):
        read(reader, "legacy")


@pytest.mark.parametrize(
    "error,state",
    [
        (TimeoutError("secret"), "timeout"),
        (OperationalError(3024, "secret"), "timeout"),
        (OperationalError(2006, "secret"), "connection_error"),
    ],
)
def test_database_deadline_errors_never_fall_back(setup_reader, error, state):
    reader, history, loader, customer, repo = setup_reader
    history.side_effect = error
    result = read(reader, "legacy")
    assert result.state == state and result.points == []
    assert "secret" not in result.model_dump_json()
    for unused in (loader, customer, repo):
        unused.assert_not_called()
