from __future__ import annotations

from datetime import timedelta
from unittest.mock import Mock

import pytest

from backend.market_data.contracts import Observation, ValidationSnapshot
from backend.research.daily_chart import DailyChartService
from backend.research.history_reader import BoundedHistoryReader
from backend.research.source_binding import (
    ResearchSourceRequest,
    SourceBindingError,
    SourceReadUnavailable,
    SourceResearchLoader,
    SourceVersionConflict,
)
from tests.unit.research.test_event_study import BASE


def source_fixture(scope="cn_gov_bond", *, metric=None, count=30, **changes):
    instrument = {
        "cn_gov_bond": "CN_GB_10Y",
        "us_treasury": "UST_10Y",
        "credit_bond": "AAA_MTN_10Y",
        "cn_treasury_futures": "FUT_T",
    }[scope]
    futures = scope == "cn_treasury_futures"
    metric = metric or ("close" if futures else "yield")
    cutoff = BASE + timedelta(days=90)
    records = []
    for i in range(count):
        stamp = BASE + timedelta(days=i)
        metrics = ["open", "high", "low", "close"] if metric == "ohlc" else [metric]
        for name in metrics:
            records.append(
                Observation(
                    **{
                        "asset_scope": scope,
                        "instrument_id": instrument,
                        "dataset_kind": "futures_price" if futures else "curve_yield",
                        "metric": name,
                        "value": (100 if futures else 1) + i / 100,
                        "unit": "price_per_100_face" if futures else "percent",
                        "contract": "T2703" if futures else None,
                        "observed_at": stamp,
                        "available_at": stamp,
                        "retrieved_at": stamp,
                        "available_at_basis": "source_published_at",
                        "observed_at_precision": "datetime",
                        "source": "labelled-b05-fixture",
                        "source_version": "unit-v1",
                        "quality_status": "available",
                        "rating": "AAA" if scope == "credit_bond" else None,
                        "curve_type": "medium_term_note" if scope == "credit_bond" else None,
                        **changes,
                    }
                )
            )
    manifest = ValidationSnapshot(
        snapshot_key="b05-fixture",
        validation_cutoff_at=cutoff,
        observation_anchor_date=BASE.date(),
        records=records,
    )
    repo = Mock()
    repo.return_value.get.return_value = manifest
    reader = BoundedHistoryReader(snapshot_factory=repo)
    loader = SourceResearchLoader(DailyChartService(reader))
    request = ResearchSourceRequest(
        asset_scope=scope,
        source_mode="snapshot",
        instrument_id=instrument,
        metric=metric,
        dataset_kind="futures_price" if futures else "curve_yield",
        contract="T2703" if futures else None,
        start=BASE.date(),
        end=(BASE + timedelta(days=count - 1)).date(),
        as_of=cutoff,
        snapshot_key="b05-fixture",
    )
    return loader, request, manifest


def test_bound_version_is_repeatable_pinned_and_immutable():
    loader, request, _ = source_fixture()
    data = loader.load(request)
    pinned = request.model_copy(update={"expected_data_version": data.data_version})
    assert loader.load(pinned, require_pin=True).data_version == data.data_version
    assert (
        loader.load(request.model_copy(update={"asset_scope": "cgb"})).data_version
        == data.data_version
    )
    data.chart.points[0].evidence.value = 99
    data.points()[0].value = 88
    assert data.points()[0].value == 1
    data.require_ready()
    assert all(m.instrument_id == "10Y" and m.asset_scope == "cgb" for m in data.market_marks())
    assert data.header()["formal_qualification"] is False


@pytest.mark.parametrize(
    "field,value",
    [
        ("value", 1.5),
        ("source_version", "unit-v2"),
        ("source", "other-fixture"),
        ("quality_issues", ["historical_uncertainty"]),
    ],
)
def test_revisions_change_version_and_are_never_silently_reused(field, value):
    loader, request, manifest = source_fixture()
    old = loader.load(request)
    setattr(manifest.records[0], field, value)
    with pytest.raises(SourceVersionConflict):
        loader.load(
            request.model_copy(update={"expected_data_version": old.data_version}), require_pin=True
        )


def test_cutoff_window_and_snapshot_key_are_part_of_version():
    loader, request, _ = source_fixture()
    version = loader.load(request).data_version
    for change in [
        {"as_of": request.as_of + timedelta(seconds=1)},
        {"start": request.start + timedelta(days=1)},
        {"snapshot_key": "other-key"},
    ]:
        with pytest.raises(SourceVersionConflict):
            loader.load(request.model_copy(update={"expected_data_version": version, **change}))


def test_required_pin_is_checked_before_reading():
    _, request, _ = source_fixture()
    chart = Mock()
    with pytest.raises(SourceVersionConflict):
        SourceResearchLoader(chart).load(request, require_pin=True)
    chart.chart.assert_not_called()


def test_failed_source_is_not_a_revised_dataset_or_a_fallback():
    loader, request, _ = source_fixture()
    data = loader.load(request)
    chart = data.chart
    chart.state = "timeout"
    source = Mock()
    source.chart.return_value = chart
    with pytest.raises(SourceReadUnavailable):
        SourceResearchLoader(source).load(
            request.model_copy(update={"expected_data_version": data.data_version})
        )
    source.chart.assert_called_once()


@pytest.mark.parametrize(
    "changes",
    [
        {"observed_at_precision": "date"},
        {"quality_status": "validation_only"},
        {"quality_issues": ["nonempty-quality-warning"]},
        {"value": None, "quality_status": "missing"},
    ],
)
def test_displayable_or_missing_observations_do_not_gain_research_qualification(changes):
    loader, request, _ = source_fixture(**changes)
    data = loader.load(request)
    with pytest.raises(SourceBindingError):
        data.require_ready()


def test_retrieval_after_cutoff_does_not_become_historical_evidence():
    loader, request, _ = source_fixture()
    data = loader.load(request.model_copy(update={"as_of": BASE + timedelta(days=30)}))
    chart = data.chart
    chart.points[0].evidence.retrieved_at = request.as_of
    from backend.research.source_binding import BoundResearchData

    altered = BoundResearchData(chart.model_dump_json(), data.data_version)
    with pytest.raises(SourceBindingError):
        altered.require_ready()


def test_credit_yield_is_never_a_spread_and_ohlc_only_supplies_verified_close():
    loader, request, _ = source_fixture("credit_bond")
    with pytest.raises(SourceBindingError):
        loader.load(request).market_marks()
    loader, request, _ = source_fixture("cn_treasury_futures", metric="ohlc")
    data = loader.load(request)
    assert data.business_metric == "futures_price"
    assert all(m.metric == "futures_price" and m.contract == "T2703" for m in data.market_marks())


def test_ohlc_non_close_quality_warning_is_not_lost():
    loader, request, manifest = source_fixture("cn_treasury_futures", metric="ohlc")
    manifest.records[0].quality_issues = ["open_not_independently_verified"]
    data = loader.load(request)
    assert any(p.quality_issues for p in data.chart.bars[0].evidence)
    with pytest.raises(SourceBindingError):
        data.require_ready()


@pytest.mark.parametrize(
    "identity",
    [
        ("ust", "CN_GB_10Y", "yield"),
        ("cgb", "CN_GB_5Y", "yield"),
        ("cgb", "CN_GB_10Y", "credit_spread"),
    ],
)
def test_cross_asset_instrument_metric_rejected(identity):
    loader, request, _ = source_fixture()
    data = loader.load(request)
    with pytest.raises(SourceBindingError):
        data.assert_identity(*identity, data.cutoff)


def test_unknown_coverage_and_truncation_cannot_be_upgraded():
    loader, request, _ = source_fixture()
    data = loader.load(request)
    from backend.research.source_binding import BoundResearchData

    for change in ["coverage", "truncated"]:
        chart = data.chart
        if change == "coverage":
            chart.history.coverage = "unknown"
        else:
            chart.history.possibly_truncated = True
        with pytest.raises(SourceBindingError):
            BoundResearchData(chart.model_dump_json(), data.data_version).require_ready()
