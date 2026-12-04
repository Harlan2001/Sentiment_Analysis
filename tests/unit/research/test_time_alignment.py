from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from backend.research.time_alignment import (
    align_daily_dates_conservatively,
    align_event_windows,
    asset_local_time,
)


def test_us_timezone_conversion_observes_dst_and_standard_time():
    winter = asset_local_time(datetime(2026, 1, 15, 14, tzinfo=timezone.utc), "ust")
    summer = asset_local_time(datetime(2026, 7, 15, 13, tzinfo=timezone.utc), "ust")

    assert winter.hour == 9 and winter.utcoffset() == timedelta(hours=-5)
    assert summer.hour == 9 and summer.utcoffset() == timedelta(hours=-4)


def test_alignment_uses_observation_availability_and_counts_valid_observations():
    event = datetime(2026, 12, 4, 9, tzinfo=timezone.utc)
    observations = [event + timedelta(days=index + 1) for index in range(21)]

    result = align_event_windows(event, observations, "us_treasury")

    assert [item.observation_at for item in result.windows] == [
        observations[0].isoformat(),
        observations[1].isoformat(),
        observations[5].isoformat(),
        observations[20].isoformat(),
    ]
    assert result.status == "available"


def test_daily_legacy_alignment_skips_weekend_by_using_actual_observations():
    friday_event = datetime(2026, 12, 4, 10, tzinfo=timezone.utc)
    result = align_daily_dates_conservatively(
        friday_event,
        [date(2026, 12, 4), date(2026, 12, 7), date(2026, 12, 8)],
        "cgb",
    )

    assert result.windows[0].observation_at == "2026-12-07"
    assert result.status == "exploratory"
    assert "保守规则" in result.limitations[0]


def test_naive_timestamps_are_rejected_instead_of_guessing_timezone():
    with pytest.raises(ValueError, match="必须包含时区"):
        asset_local_time(datetime(2026, 1, 1, 9), "ust")
