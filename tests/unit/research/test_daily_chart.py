from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import Mock

import pytest

from backend.research.daily_chart import DailyChartService
from backend.research.history_reader import HistoryPoint, HistoryReply
from backend.research.instrument_catalog import resolve_instrument

START = date(2026, 1, 1)
END = date(2026, 1, 5)
AS_OF = datetime(2026, 1, 10, tzinfo=timezone.utc)


def point(metric="close", value=100, **overrides):
    return HistoryPoint(
        **{
            "observed_at": "2026-01-02T00:00:00+08:00",
            "observed_at_precision": "date",
            "metric": metric,
            "value": value,
            "unit": "price_per_100_face",
            "source": "fixture",
            "source_version": "v1",
            "contract": "T2703",
            "quality_status": "available",
            "available_at": AS_OF,
            "available_at_basis": "source_published_at",
            **overrides,
        }
    )


def candles(**overrides):
    return [
        point(m, v, **overrides)
        for m, v in [
            ("open", 100),
            ("high", 102),
            ("low", 99),
            ("close", 101),
        ]
    ]


def run(rows, *, metric="ohlc", source_version=None, limit=60, state="partial", **history_changes):
    ctx = resolve_instrument("futures", "snapshot", selector="T", metric=metric, contract="T2703")
    history = HistoryReply(
        **{
            "context": ctx,
            "state": state,
            "message": "fixture",
            "source_mode": "snapshot",
            "read_at": AS_OF,
            "start": START,
            "end": END,
            "as_of": AS_OF,
            "points": rows,
            "point_in_time_verified": True,
            "coverage": "snapshot_manifest",
            **history_changes,
        }
    )
    reader = Mock()
    reader.read_window.return_value = history
    result = DailyChartService(reader).chart(
        "futures",
        "snapshot",
        start=START,
        end=END,
        as_of=AS_OF,
        selector="T",
        metric=metric,
        contract="T2703",
        source_version=source_version,
        limit=limit,
    )
    return result


def test_complete_ohlc_and_zero_are_exact_and_evidenced():
    result = run(candles())
    assert result.state == "available"
    bar = result.bars[0]
    assert (bar.open, bar.high, bar.low, bar.close) == (100, 102, 99, 101)
    assert (bar.contract, bar.source, bar.source_version) == ("T2703", "fixture", "v1")
    assert len(bar.evidence) == 4 and result.data_snapshot_id
    assert result.points == []
    assert run([point(m, 0) for m in ["open", "high", "low", "close"]]).bars[0].close == 0


@pytest.mark.parametrize("missing", ["open", "high", "low", "close"])
def test_missing_ohlc_never_filled(missing):
    result = run([p for p in candles() if p.metric != missing])
    assert result.state == "insufficient_data" and result.bars == []
    assert result.rejected_day_count == 1
    assert result.issues[0].code == "incomplete_ohlc"
    assert result.issues[0].missing_fields == [missing]
    assert result.data_snapshot_id is None


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("source_version", "v2", "mixed_source_version_or_contract"),
        ("source", "another", "mixed_source_version_or_contract"),
        ("contract", "T2706", "mixed_source_version_or_contract"),
        ("unit", "percent", "unit_mismatch"),
        ("value", None, "missing_or_nonfinite_value"),
        ("value", -1, "negative_price_or_quantity"),
        ("quality_status", "invalid", "unusable_quality"),
        ("available_at", AS_OF.replace(year=2027), "after_as_of"),
    ],
)
def test_bad_price_rows_reject_entire_day(field, value, code):
    rows = candles()
    setattr(rows[0], field, value)
    result = run(rows)
    assert result.bars == [] and result.issues[0].code == code


def test_invalid_range_duplicates_revisions_and_missing_provenance():
    rows = candles()
    rows[0].value = 103
    assert run(rows).issues[0].code == "invalid_ohlc_range"
    for duplicate in [point("close", 101), point("close", 102, source_version="v2")]:
        assert run(candles() + [duplicate]).issues[0].code == "duplicate_or_revision_conflict"
    assert run(candles(source_version=None)).issues[0].code == "missing_price_provenance"
    assert run(candles(contract="T2706")).issues[0].code == "contract_mismatch"


def test_no_stitching_across_intraday_observations_and_no_extra_metrics():
    rows = candles()
    rows[0].observed_at = "2026-01-02T12:00:00+08:00"
    assert run(rows).issues[0].code == "mixed_observation_times"
    assert run(candles() + [point("settlement")]).issues[0].code == "unexpected_metric"


def test_explicit_revision_selection_does_not_stitch_missing_fields():
    rows = candles() + candles(source_version="v2")
    assert run(rows).bars == []
    assert run(rows, source_version="v2").bars[0].source_version == "v2"
    rows = [p for p in rows if not (p.metric == "open" and p.source_version == "v2")]
    assert run(rows, source_version="v2").issues[0].missing_fields == ["open"]
    assert run(rows, source_version="absent").state == "insufficient_data"


def test_daily_sort_limit_and_digest_are_order_independent():
    rows = candles(observed_at="2026-01-03") + candles(observed_at="2026-01-01")
    first, second = run(rows, limit=1), run(list(reversed(rows)), limit=1)
    assert first.output_truncated and first.state == "partial"
    assert [b.day for b in first.bars] == [START]
    assert first.data_snapshot_id == second.data_snapshot_id
    assert run(rows).data_snapshot_id != first.data_snapshot_id
    assert run(rows, possibly_truncated=True).state == "partial"


def test_scalar_close_does_not_pretend_to_be_a_candle_and_rejects_intraday_duplicates():
    result = run([point("close", 0)], metric="close")
    assert result.points[0].value == 0 and result.bars == []
    rows = [point(), point(observed_at="2026-01-02T12:00:00+08:00")]
    assert run(rows, metric="close").issues[0].code == "duplicate_or_revision_conflict"
    assert run([point(metric="open")], metric="close").issues[0].code == "missing_metric"


def test_date_precision_and_datetime_market_timezone_are_distinct():
    rows = candles(observed_at="2026-01-01T23:00:00-05:00")
    assert run(rows).bars[0].day == START  # 日期精度保留源交易日期
    for p in rows:
        p.observed_at_precision = "datetime"
    assert run(rows).bars[0].day == date(2026, 1, 2)
    for p in rows:
        p.observed_at = "2026-01-02T00:00:00"
    assert run(rows).issues[0].code == "invalid_observation_time"


@pytest.mark.parametrize("state", ["timeout", "not_configured", "invalid_data", "not_found"])
def test_source_failures_are_preserved(state):
    result = run([], state=state)
    assert result.state == state and not result.bars and not result.points


def test_missing_days_are_not_inserted_and_unknown_coverage_not_promoted():
    result = run(
        candles(observed_at="2026-01-02") + candles(observed_at="2026-01-05"), coverage="unknown"
    )
    assert [b.day for b in result.bars] == [date(2026, 1, 2), END]
    assert result.state == "partial"
    assert run(candles(), point_in_time_verified=False).state == "partial"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"limit": 0},
        {"limit": 201},
        {"interval": "1m"},
        {"source_version": ""},
        {"source_version": "x" * 129},
    ],
)
def test_invalid_chart_request_has_no_io(kwargs):
    reader = Mock()
    with pytest.raises(ValueError):
        DailyChartService(reader).chart("futures", "snapshot", start=START, end=END, **kwargs)
    reader.read_window.assert_not_called()
