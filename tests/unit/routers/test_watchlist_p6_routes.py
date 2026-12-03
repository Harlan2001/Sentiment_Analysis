from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from backend.routers import watchlist


def _request(username: str = "alice"):
    return SimpleNamespace(state=SimpleNamespace(username=username))


def _spec_payload():
    return {
        "asset_type": "credit_bond",
        "instrument_id": "CREDIT_AAA_3Y",
        "metric_key": "credit_spread",
        "condition_type": "threshold",
        "operator": "gte",
        "threshold_value": Decimal("75"),
        "threshold_unit": "bp",
        "data_source": "licensed_daily_curve",
        "source_frequency_seconds": 86_400,
        "check_frequency_seconds": 86_400,
        "maximum_data_age_seconds": 172_800,
        "user_timezone": "Asia/Shanghai",
        "cooldown_seconds": 3_600,
        "enabled": True,
    }


def test_watchlist_filters_are_forwarded_without_changing_response(monkeypatch):
    class Repo:
        def list_items(self, username, **filters):
            assert username == "alice"
            assert filters == {
                "asset_type": "us_treasury",
                "object_type": "instrument",
                "search": "10Y",
            }
            return [{"id": "watch-1"}]

    monkeypatch.setattr(watchlist, "_repository", lambda: Repo())
    response = watchlist.list_watchlist(
        _request(), asset_type="us_treasury", object_type="instrument", search="10Y"
    )
    assert response == {"data": {"items": [{"id": "watch-1"}]}}


def test_rule_revision_creates_a_new_version_through_repository(monkeypatch):
    class Repo:
        def revise_rule(self, username, rule_id, spec):
            assert (username, rule_id) == ("alice", "rule-1")
            assert spec.metric_key == "credit_spread"
            return {"id": rule_id, "current_version": 2}

    monkeypatch.setattr(watchlist, "_monitoring_repository", lambda: Repo())
    spec = watchlist.MonitoringRuleSpec(**_spec_payload())
    response = watchlist.revise_monitoring_rule(_request(), "rule-1", spec)
    assert response["data"]["current_version"] == 2


def test_evaluation_never_returns_a_downstream_financial_action(monkeypatch):
    rule = {"id": "rule-1", "current_version": 1, **_spec_payload()}

    class Repo:
        def get_rule(self, username, rule_id):
            return rule

        def record_evaluation(self, username, loaded_rule, observation, decision):
            assert decision.matched is True
            assert decision.downstream_action is None
            return {
                "evaluation_id": "eval-1",
                "alert_id": "alert-1",
                "disposition": "matched",
                "decision": decision.model_dump(mode="json"),
            }

    monkeypatch.setattr(watchlist, "_monitoring_repository", lambda: Repo())
    now = datetime(2026, 12, 3, 9, tzinfo=timezone.utc)
    observation = watchlist.MonitoringObservation(
        observed_value="80",
        data_at=now,
        acquired_at=now,
        evaluated_at=now,
        data_batch_id="credit-20261203",
    )
    response = watchlist.evaluate_monitoring_rule(_request(), "rule-1", observation)

    assert response["data"]["alert_id"] == "alert-1"
    assert response["data"]["decision"]["downstream_action"] is None
