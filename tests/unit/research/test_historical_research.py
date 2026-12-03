from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.research.historical_research import (
    SampleCandidate,
    StudyObservation,
    calculate_event_study,
    calculate_historical_correlation,
    qualify_samples,
)

NOW = datetime(2026, 1, 2, tzinfo=timezone.utc)


def candidate(sample_id: str, **overrides):
    data = dict(
        sample_id=sample_id,
        event_id=int(sample_id[-1]),
        event_family_id=f"family-{sample_id}",
        application_key="cgb|CN_GB_10Y|yield|5D",
        fact_state="fact",
        available_at=NOW,
        window_start=NOW + timedelta(days=1),
        window_end=NOW + timedelta(days=6),
        market_data_available=True,
        evidence_verified=True,
    )
    data.update(overrides)
    return SampleCandidate(**data)


def test_sample_qualification_deduplicates_family_and_rejects_overlap_and_unverified_ai():
    rows = [
        candidate("s1"),
        candidate("s2", event_family_id="family-s1", window_start=NOW + timedelta(days=8), window_end=NOW + timedelta(days=13)),
        candidate("s3", window_start=NOW + timedelta(days=4), window_end=NOW + timedelta(days=9)),
        candidate("s4", generated_by_model=True, model_output_verified=False, window_start=NOW + timedelta(days=20), window_end=NOW + timedelta(days=25)),
    ]

    result = qualify_samples(rows)

    assert [item.reason for item in result] == [
        "eligible",
        "duplicate_event_family",
        "overlapping_window",
        "unverified_model_output",
    ]


def test_future_leakage_is_rejected():
    result = qualify_samples([candidate("s1", window_start=NOW - timedelta(days=1))])
    assert result[0].reason == "future_leakage"


def test_event_study_keeps_mean_median_and_signal_hit_denominator_separate():
    result = calculate_event_study(
        [
            StudyObservation(sample_id="1", move=2, expected_direction=1),
            StudyObservation(sample_id="2", move=-1, expected_direction=-1),
            StudyObservation(sample_id="3", move=6),
            StudyObservation(sample_id="4", move=99, eligible=False, exclusion_reason="overlap"),
        ],
        minimum_samples=3,
    )

    assert result.average_move == pytest.approx(7 / 3)
    assert result.median_move == 2
    assert result.hit_rate == 1
    assert result.hit_rate_denominator == 2
    assert result.exclusion_reasons == {"overlap": 1}
    assert result.eligibility_state == "formal_validation"


def test_event_study_without_signal_does_not_relabel_up_ratio_as_hit_rate():
    result = calculate_event_study(
        [StudyObservation(sample_id="1", move=1), StudyObservation(sample_id="2", move=2)],
        minimum_samples=3,
    )
    assert result.hit_rate is None
    assert result.hit_rate_denominator == 0
    assert result.eligibility_state == "exploratory"


def test_historical_correlation_is_pearson_and_not_causality():
    result = calculate_historical_correlation([(1, 2), (2, 4), (3, 6)], minimum_samples=3)
    assert result.coefficient == pytest.approx(1)
    assert result.eligibility_state == "formal_validation"
    assert "不代表因果" in result.limitations[0]
