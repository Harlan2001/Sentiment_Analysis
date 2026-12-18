"""Labelled contract fixtures; no synthetic values enter real acceptance statistics."""

from datetime import timedelta

import pytest

from backend.market_data.contracts import MATRIX
from backend.repositories.research_forecast_repository import (
    ForecastPersistenceError,
    ResearchForecastRepository,
)
from backend.research.forecast.admission import MINIMUM, qualify_target, samples_for_target
from backend.research.forecast.dataset import purged_time_split
from backend.research.forecast.registry import ForecastCapabilityRegistry
from tests.unit.research.test_event_study import BASE, calendar, mark, signal


def target(kind="direction", horizon="1D"):
    return ForecastCapabilityRegistry().resolve(f"us_treasury:UST_5Y:yield:{horizon}:{kind}")


def fixture_inputs():
    cal = calendar()
    signals = [
        signal(
            sample_id=str(i),
            event_id=i,
            family_id=i,
            news_id=i,
            pub_time=(BASE + timedelta(days=i, hours=-4)).replace(tzinfo=None).isoformat(),
            available_at=BASE + timedelta(days=i, hours=-4),
            approval_at=BASE + timedelta(days=i, hours=-3),
        )
        for i in range(1, 81)
    ]
    marks = [mark(m, 4 - i * 0.01) for i, m in enumerate(cal.marks)]
    p4 = {
        "applications": [
            {
                "application_id": 1,
                "windows": {
                    f"T+{n}": {
                        "eligibility_state": "sufficient_descriptive_samples",
                        "sample_count": 80,
                    }
                    for n in [1, 5, 20]
                },
            }
        ]
    }
    return signals, marks, cal, BASE + timedelta(days=92), p4


def test_registry_is_exact_16_by_three_by_five_and_numeric_closed():
    rows = ForecastCapabilityRegistry().list()
    assert len(rows) == 240 and len({r.target_key for r in rows}) == 240
    assert {(r.asset_scope, r.instrument_id) for r in rows} == {
        (a, i) for a, ids in MATRIX.items() for i in ids
    }
    assert {r.horizon for r in rows} == {"1D", "5D", "20D"}
    assert all(not r.legacy_compatible for r in rows)
    assert sum(r.capability_status == "blocked" for r in rows) == 144


def test_qualified_fixture_runs_only_test_baseline_with_purge_and_embargo():
    t = target()
    inputs = fixture_inputs()
    samples, diagnostics = samples_for_target(t, *inputs)
    result = qualify_target(t, samples, diagnostics, cutoff=inputs[3], fingerprint="fixture")
    assert result["result_state"] == "normal" and result["model"]["status"] == "test_only"
    q = result["qualification"]
    assert q["purged_ids"] and q["embargoed_ids"] and not q["formal_qualification"]
    assert all(q["split_counts"][k] >= MINIMUM[k] for k in ["train", "validation", "test"])
    assert result["probability"] is result["expected_move"] is result["prediction_interval"] is None
    assert all(
        f.available_at <= s.data_cutoff_at < s.label_realized_at
        for s in samples
        for f in s.feature_snapshot.features
    )


@pytest.mark.parametrize("kind", ["probability", "magnitude", "interval"])
def test_even_dense_qualified_data_never_self_calibrates(kind, monkeypatch):
    t = target(kind)
    inputs = fixture_inputs()
    samples, d = samples_for_target(t, *inputs)
    monkeypatch.setattr(
        "backend.research.forecast.admission.train_majority_direction",
        lambda *a, **k: pytest.fail("uncalibrated training"),
    )
    r = qualify_target(t, samples, d, cutoff=inputs[3], fingerprint="fixture")
    assert r["result_state"] == "target_not_enabled" and r["model"] is None
    assert "independent_calibration_missing" in r["qualification"]["reasons"]


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"available_at_verified": False}, "event_point_in_time_unverified"),
        ({"approval_at": BASE + timedelta(days=100)}, "feature_approval_after_cutoff"),
        ({"pub_time": "2026-09-13 23:59:59"}, "news_outside_recent_window"),
    ],
)
def test_invalid_event_provenance_is_excluded(change, reason):
    signals, marks, cal, cutoff, p4 = fixture_inputs()
    signals = [signals[0].model_copy(update=change)]
    samples, d = samples_for_target(target(), signals, marks, cal, cutoff, p4)
    assert not samples[0].eligible and reason in d[0]["reasons"]


def test_missing_quote_does_not_compress_horizon_and_label_never_leaks():
    signals, marks, cal, cutoff, p4 = fixture_inputs()
    samples, d = samples_for_target(
        target(), signals[:1], [m for m in marks if m.observed_at != cal.marks[2]], cal, cutoff, p4
    )
    assert not samples[0].eligible and "missing_endpoint_mark" in d[0]["reasons"]
    marks[1] = marks[1].model_copy(
        update={"available_at": cal.marks[3], "retrieved_at": cal.marks[3]}
    )
    samples, d = samples_for_target(target(), signals[:1], marks, cal, cutoff, p4)
    assert not samples[0].eligible and "label_not_future_of_prediction" in d[0]["reasons"]


def test_insufficient_or_duplicate_events_never_trigger_training(monkeypatch):
    inputs = fixture_inputs()
    signals, marks, cal, cutoff, p4 = inputs
    samples, d = samples_for_target(target(), [signals[0], signals[0]], marks, cal, cutoff, p4)
    monkeypatch.setattr(
        "backend.research.forecast.admission.train_majority_direction",
        lambda *a, **k: pytest.fail("small sample training"),
    )
    r = qualify_target(target(), samples, d, cutoff=cutoff, fingerprint="fixture")
    assert r["result_state"] == "insufficient_samples" and r["model"] is None
    assert r["qualification"]["eligible_count"] == 1
    assert r["qualification"]["exclusions"]["duplicate_event_family"] == 1


def test_split_rejects_future_features_mixed_targets_and_negative_embargo():
    inputs = fixture_inputs()
    samples, _ = samples_for_target(target(), *inputs)
    with pytest.raises(ValueError, match="embargo"):
        purged_time_split(samples, embargo=timedelta(days=-1))
    mixed = [samples[0].model_copy(update={"target_key": "other"}), *samples[1:]]
    with pytest.raises(ValueError, match="混合"):
        purged_time_split(mixed)
    samples[0].feature_snapshot.features[0].available_at = samples[0].data_cutoff_at + timedelta(
        days=1
    )
    with pytest.raises(ValueError, match="未来特征"):
        purged_time_split(samples)


def test_direct_persistence_cannot_bypass_numeric_gate_or_refusal():
    repo = ResearchForecastRepository()
    for column in ["probability", "expected_move", "prediction_interval"]:
        with pytest.raises(ForecastPersistenceError):
            repo.save_run({column: 0.5, "result_state": "normal"})
    with pytest.raises(ForecastPersistenceError):
        repo.save_run({"result_state": "insufficient_samples", "target_direction": "flat"})
