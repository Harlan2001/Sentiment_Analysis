"""Labelled arithmetic fixtures, never presented as real financial observations."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from backend.research.event_study import (
    MIN_SAMPLES,
    MarketMark,
    StudySignal,
    TradingCalendar,
    aligned_windows,
    dataset_hash,
    derive_spread,
    metric_move,
    study_application,
    summarize,
)

TZ = ZoneInfo("Asia/Shanghai")
BASE = datetime(2026, 9, 14, 16, tzinfo=TZ)


def calendar(**changes):
    data = dict(
        asset_scope="ust",
        timezone="Asia/Shanghai",
        marks=[BASE + timedelta(days=i) for i in range(100)],
        source="labelled-fixture",
        source_version="unit",
        source_urls=["https://unit.invalid"],
        valuation_time_verified=True,
    )
    return TradingCalendar(**(data | changes))


def signal(**changes):
    data = dict(
        sample_id="fixture-1",
        application_id=1,
        factor_id=1,
        event_id=1,
        family_id=1,
        news_id=1,
        pub_time="2026-09-15 12:00:00",
        available_at=BASE + timedelta(days=1, hours=-4),
        approval_at=BASE + timedelta(days=80),
        asset_scope="ust",
        instrument_id="5Y",
        target_metric="yield",
        horizon="explicit test mapping",
        expected_direction="down",
        approved=True,
        source_fingerprint="fixture",
        available_at_verified=True,
        direction_windows=["T", "T+1", "T+5", "T+20"],
    )
    return StudySignal(**(data | changes))


def mark(stamp, value=3.0, **changes):
    data = dict(
        asset_scope="ust",
        instrument_id="5Y",
        metric="yield",
        value=value,
        unit="percent",
        observed_at=stamp,
        available_at=stamp,
        retrieved_at=stamp,
        available_at_basis="source_published_at",
        source="labelled-fixture",
        source_version="unit",
        quality_status="available",
        row_reference="fixture:" + stamp.isoformat(),
    )
    return MarketMark(**(data | changes))


def run(points=None, signals=None, cal=None, cutoff=None):
    cal = cal or calendar()
    return study_application(
        signals or [signal()],
        points
        if points is not None
        else [mark(stamp, 3 - i * 0.01) for i, stamp in enumerate(cal.marks)],
        cal,
        cutoff or BASE + timedelta(days=99),
    )


def test_exact_calendar_windows_correct_bp_and_small_sample_uncertainty():
    result = run()
    assert result["eligibility_state"] == "insufficient_samples"
    for label, expected in [("T", -1), ("T+1", -2), ("T+5", -6), ("T+20", -21)]:
        w = result["windows"][label]
        assert w["sample_count"] == w["candidate_count"] == 1 and w["excluded_count"] == 0
        assert w["average_move"] == pytest.approx(expected)
        assert w["median_move"] == pytest.approx(expected)
        assert w["hit_rate"] == w["majority_base"] == 1
        assert w["volatility"] is None and w["uncertainty"]["mean_normal_approx_95"] is None
        assert 0 < w["uncertainty"]["hit_rate_wilson_95"][0] < 1
        assert w["diagnostics"][0]["move"] == pytest.approx(expected)


def test_nontrading_day_after_close_timezone_and_missing_quote_never_compress_calendar():
    marks = [
        datetime(2026, 12, d, 15, 30, tzinfo=ZoneInfo("America/New_York"))
        for d in [10, 11, 14, 15, 16, 17, 18, 21]
    ]
    cal = calendar(timezone="America/New_York", marks=marks)
    s = signal(available_at=datetime(2026, 12, 12, 9, tzinfo=TZ))  # Friday after NY close.
    windows = aligned_windows(s, cal, marks[-1])
    assert windows["T"]["end_at"] == marks[2]
    assert windows["T+1"]["end_at"] == marks[3]
    points = [mark(m) for m in marks if m != marks[3]]
    w = run(points, [s], cal, marks[-1])["windows"]["T+1"]
    assert w["sample_count"] == 0 and w["diagnostic_reason_counts"]["missing_endpoint_mark"] == 1


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"quality_status": "validation_only"}, "market_quality_not_qualified"),
        ({"quality_issues": ["unverified"]}, "market_quality_not_qualified"),
        ({"available_at_basis": "first_seen_at_retrieval"}, "historical_availability_unverified"),
        ({"observed_at_precision": "date"}, "date_only_market_mark"),
        ({"observed_at": BASE + timedelta(hours=1)}, "observation_time_mismatch"),
        ({"available_at": BASE - timedelta(hours=1)}, "market_time_order_invalid"),
        ({"retrieved_at": BASE + timedelta(days=200)}, "market_after_cutoff"),
        (
            {"available_at": BASE + timedelta(days=2), "retrieved_at": BASE + timedelta(days=2)},
            "baseline_not_available_before_event",
        ),
        ({"value": None}, "missing_or_nonfinite_market_value"),
    ],
)
def test_bad_market(changes, reason):
    cal = calendar()
    points = [mark(m) for m in cal.marks]
    points[0] = mark(BASE, **changes)
    w = run(points)["windows"]["T"]
    assert w["sample_count"] == 0 and reason in w["diagnostic_reason_counts"]


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"approved": False}, "application_or_review_not_approved"),
        ({"available_at_verified": False}, "event_historical_availability_unverified"),
        ({"instrument_id": "ALL"}, "unresolved_instrument_scope"),
        ({"available_at": BASE + timedelta(days=150)}, "information_after_cutoff"),
    ],
)
def test_bad_signal(changes, reason):
    w = run(signals=[signal(**changes)])["windows"]["T"]
    assert w["sample_count"] == 0 and reason in w["diagnostic_reason_counts"]


def test_calendar_future_missing_baseline_and_unverified_valuation():
    w = run(cutoff=BASE + timedelta(days=2))["windows"]["T+5"]
    assert w["sample_count"] == 0 and "future_window_incomplete" in w["diagnostic_reason_counts"]
    w = run(cal=calendar(marks=[BASE]), signals=[signal(available_at=BASE)])["windows"]["T+1"]
    assert {"calendar_coverage_incomplete", "baseline_calendar_missing"} <= w[
        "diagnostic_reason_counts"
    ].keys()
    assert run(cal=calendar(valuation_time_verified=False))["windows"]["T"]["sample_count"] == 0


def test_ambiguous_revisions_and_dedup_overlap_denominators():
    cal = calendar()
    points = [mark(m) for m in cal.marks] + [mark(BASE, source_version="revision")]
    assert "ambiguous_market_versions" in run(points)["windows"]["T"]["diagnostic_reason_counts"]
    same = signal(sample_id="second", news_id=2)
    w = run(signals=[signal(), same])["windows"]["T"]
    assert (w["candidate_count"], w["sample_count"], w["excluded_count"]) == (2, 1, 1)
    assert w["diagnostic_reason_counts"]["duplicate_event_family"] == 1
    w = run(signals=[signal(), same.model_copy(update={"family_id": 2})])["windows"]["T"]
    assert w["diagnostic_reason_counts"]["overlapping_event_window"] == 1


def test_horizon_unmapped_and_summary_majority_volatility_uncertainty():
    w = run(signals=[signal(direction_windows=[])])["windows"]["T"]
    assert w["sample_count"] == 1 and w["hit_rate_denominator"] == 0 and w["hit_rate"] is None
    assert w["direction_exclusion_counts"] == {"application_horizon_unmapped": 1}
    samples = [
        dict(sample_id=str(i), move=v, expected_direction="up", direction_eligible=True)
        for i, v in enumerate([1, 2, -1, 0] * 5)
    ]
    result = summarize(samples, [{"included": True, "reasons": []} for _ in samples])
    assert MIN_SAMPLES == 20 and result["sample_count"] == 20
    assert result["eligibility_state"] == "sufficient_descriptive_samples"
    assert result["hit_rate"] == result["majority_base"] == 0.5
    assert result["median_move"] == 0.5 and result["average_move"] == 0.5
    assert result["volatility"] == pytest.approx((25 / 19) ** 0.5)
    assert result["uncertainty"]["mean_normal_approx_95"][0] < 0.5
    empty = summarize([], [{"included": False, "reasons": ["missing"]}])
    assert empty["hit_rate"] is empty["majority_base"] is empty["average_move"] is None


@pytest.mark.parametrize(
    "asset,metric,unit,start,end,expected",
    [
        ("cgb", "yield", "percent", 2, 2.01, 1),
        ("ust", "yield", "percent", 4, 3.98, -2),
        ("credit", "credit_spread", "bp", 80, 83, 3),
        ("futures", "futures_price", "price_per_100_face", 100, 102, 2),
    ],
)
def test_asset_specific_metric(asset, metric, unit, start, end, expected):
    s = signal(asset_scope=asset, target_metric=metric)
    args = dict(
        asset_scope=asset,
        metric=metric,
        unit=unit,
        contract="T2703",
        curve_id="AAA_MTN",
        benchmark_id="CGB_5Y",
    )
    a, b = mark(BASE, start, **args), mark(BASE + timedelta(days=1), end, **args)
    assert metric_move(s, a, b)[0] == pytest.approx(expected)


@pytest.mark.parametrize(
    "asset,metric,unit,extra,reason",
    [
        ("ust", "yield", "bp", {}, "yield_unit_mismatch"),
        ("credit", "credit_spread", "percent", {}, "spread_unit_mismatch"),
        ("credit", "credit_spread", "bp", {}, "credit_curve_or_benchmark_mismatch"),
        ("futures", "futures_price", "contracts", {}, "futures_price_unit_mismatch"),
        ("futures", "futures_price", "price_per_100_face", {}, "futures_contract_roll_unverified"),
        (
            "futures",
            "futures_price",
            "price_per_100_face",
            {"contract": "T2703", "value": 0},
            "invalid_futures_price",
        ),
        ("ust", "yield", "percent", {"metric": "member_positions"}, "market_identity_mismatch"),
        ("futures", "yield", "percent", {}, "asset_metric_mismatch"),
    ],
)
def test_no_wrong_metric_roll_or_members_as_prices(asset, metric, unit, extra, reason):
    s = signal(asset_scope=asset, target_metric=metric)
    args = dict(asset_scope=asset, metric=metric, unit=unit) | extra
    with pytest.raises(ValueError, match=reason):
        metric_move(s, mark(BASE, **args), mark(BASE + timedelta(days=1), **args))


def test_spread_components_preserve_quality_and_require_exact_pair():
    c = mark(BASE, 3.5, asset_scope="credit", curve_id="AAA_MTN")
    g = mark(BASE, 3, asset_scope="cgb")
    s = derive_spread(c, g, benchmark_id="CGB_5Y")
    assert s.value == 50 and s.unit == "bp" and s.quality_status == "available"
    g = g.model_copy(
        update={
            "available_at_basis": "first_seen_at_retrieval",
            "quality_status": "validation_only",
        }
    )
    assert derive_spread(c, g, benchmark_id="CGB_5Y").quality_status == "validation_only"
    for change, reason in [
        ({"observed_at": BASE + timedelta(days=1)}, "tenor_or_time"),
        ({"unit": "bp"}, "percent_yields"),
        ({"value": None}, "components_missing"),
        ({"asset_scope": "ust"}, "asset_mismatch"),
    ]:
        with pytest.raises(ValueError, match=reason):
            derive_spread(c, g.model_copy(update=change), benchmark_id="CGB_5Y")


def test_strict_identity_calendar_and_nonfinite_guards():
    with pytest.raises(ValueError):
        run(signals=[signal(), signal(application_id=2)])
    with pytest.raises(ValueError):
        run(cal=calendar(asset_scope="cgb"))
    with pytest.raises(ValueError):
        study_application([], [], calendar(), BASE)
    with pytest.raises(ValidationError):
        signal(available_at=BASE.replace(tzinfo=None))
    with pytest.raises(ValidationError):
        mark(BASE, value=float("nan"))
    with pytest.raises(ValidationError):
        calendar(marks=[BASE, BASE])
    with pytest.raises(ValidationError):
        calendar(marks=[BASE, BASE - timedelta(days=1)])
    assert dataset_hash({"a": 1, "b": 2}) == dataset_hash({"b": 2, "a": 1})


def test_spread_pairing_uses_explicit_tenor_and_preserves_component_precision():
    c = mark(
        BASE, 3.5, asset_scope="credit", instrument_id="AAA_MTN_5Y", tenor="5Y", curve_id="AAA_MTN"
    )
    g = mark(
        BASE, 3, asset_scope="cgb", instrument_id="CGB_5Y", tenor="5Y", observed_at_precision="date"
    )
    result = derive_spread(c, g, benchmark_id="CGB_5Y")
    assert result.value == 50 and result.instrument_id == "AAA_MTN_5Y"
    assert result.observed_at_precision == "date"
    with pytest.raises(ValueError, match="tenor_or_time"):
        derive_spread(
            c.model_copy(update={"tenor": None, "instrument_id": "ALL"}), g, benchmark_id="CGB_5Y"
        )
    with pytest.raises(ValueError, match="time_order"):
        derive_spread(
            c,
            g.model_copy(update={"available_at": BASE - timedelta(days=1)}),
            benchmark_id="CGB_5Y",
        )


def test_metric_validation_failure_is_counted_as_an_exclusion():
    cal = calendar()
    points = [mark(m, unit="bp") for m in cal.marks]
    result = run(points)["windows"]["T"]
    assert result["sample_count"] == 0 and result["exclusion_reasons"] == {"yield_unit_mismatch": 1}
