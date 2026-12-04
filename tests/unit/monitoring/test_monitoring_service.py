from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from backend.monitoring.contracts import MonitoringObservation, MonitoringRuleSpec
from backend.monitoring.service import alert_disposition, evaluate_rule

NOW = datetime(2026, 12, 3, 9, 30, tzinfo=timezone.utc)


def _rule(**changes) -> MonitoringRuleSpec:
    data = {
        "asset_type": "cn_gov_bond",
        "instrument_id": "CGB_10Y",
        "metric_key": "yield",
        "condition_type": "threshold",
        "operator": "gte",
        "threshold_value": "2.10",
        "threshold_unit": "percent",
        "data_source": "official_daily_curve",
        "source_frequency_seconds": 86_400,
        "check_frequency_seconds": 86_400,
        "maximum_data_age_seconds": 172_800,
        "user_timezone": "Asia/Shanghai",
        "cooldown_seconds": 3_600,
        "enabled": True,
    }
    data.update(changes)
    return MonitoringRuleSpec(**data)


def _observation(**changes) -> MonitoringObservation:
    data = {
        "observed_value": "2.15",
        "data_at": NOW - timedelta(hours=1),
        "acquired_at": NOW - timedelta(minutes=30),
        "evaluated_at": NOW,
        "data_batch_id": "curve-20261203",
        "source_record_id": "official:2026-12-03:10Y",
    }
    data.update(changes)
    return MonitoringObservation(**data)


def test_threshold_rule_matches_with_traceable_observation():
    result = evaluate_rule("rule-1", 2, _rule(), _observation())

    assert result.eligible is True
    assert result.matched is True
    assert result.comparison_value == Decimal("2.15")
    assert result.status == "matched"
    assert result.downstream_action is None


def test_change_rule_uses_delta_instead_of_current_level():
    rule = _rule(
        condition_type="change",
        threshold_value="0.05",
        threshold_unit="percentage_point",
    )
    result = evaluate_rule(
        "rule-2",
        1,
        rule,
        _observation(observed_value="2.15", previous_value="2.09"),
    )

    assert result.matched is True
    assert result.comparison_value == Decimal("0.06")


def test_stale_data_is_ineligible_and_never_triggers():
    result = evaluate_rule(
        "rule-3",
        1,
        _rule(maximum_data_age_seconds=86_400),
        _observation(data_at=NOW - timedelta(days=2), acquired_at=NOW - timedelta(days=1)),
    )

    assert result.eligible is False
    assert result.matched is False
    assert result.status == "stale_data"


def test_missing_previous_value_does_not_turn_into_zero_change():
    result = evaluate_rule(
        "rule-4",
        1,
        _rule(condition_type="change"),
        _observation(previous_value=None),
    )

    assert result.eligible is False
    assert result.status == "insufficient_data"
    assert result.comparison_value is None


def test_event_family_is_the_dedupe_identity():
    rule = _rule(
        condition_type="event",
        operator=None,
        threshold_value=None,
        threshold_unit=None,
        metric_key="public_event",
    )
    first = evaluate_rule(
        "rule-event",
        3,
        rule,
        _observation(observed_value=None, event_occurred=True, event_family_id="family-88"),
    )
    revised = evaluate_rule(
        "rule-event",
        3,
        rule,
        _observation(
            observed_value=None,
            event_occurred=True,
            event_family_id="family-88",
            data_batch_id="revision-2",
        ),
    )

    assert first.matched is True
    assert first.dedupe_key == revised.dedupe_key


def test_duplicate_and_cooldown_suppress_alert_but_not_evaluation():
    decision = evaluate_rule("rule-1", 1, _rule(), _observation())

    assert alert_disposition(
        decision,
        duplicate_exists=True,
        latest_triggered_at=None,
        evaluated_at=NOW,
        cooldown_seconds=0,
    ) == "duplicate_suppressed"
    assert alert_disposition(
        decision,
        duplicate_exists=False,
        latest_triggered_at=NOW - timedelta(minutes=30),
        evaluated_at=NOW,
        cooldown_seconds=3_600,
    ) == "cooldown_suppressed"
    assert decision.matched is True


def test_check_frequency_cannot_exceed_source_frequency():
    with pytest.raises(ValidationError, match="检查频率不得高于"):
        _rule(check_frequency_seconds=60)


def test_timezone_must_be_iana_timezone():
    with pytest.raises(ValidationError, match="IANA"):
        _rule(user_timezone="Beijing")


def test_observation_timestamps_require_timezone_and_monotonic_order():
    with pytest.raises(ValidationError, match="必须包含时区"):
        _observation(data_at=datetime(2026, 12, 3, 8, 30))

    with pytest.raises(ValidationError, match="获取时间不得早于"):
        _observation(data_at=NOW, acquired_at=NOW - timedelta(seconds=1))
