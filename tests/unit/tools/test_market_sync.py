from __future__ import annotations

from datetime import date

import pytest

from backend.tools import market_sync


def test_normalize_assets_deduplicates_and_rejects_unknown_scope():
    assert market_sync.normalize_assets(["credit_bond,us_treasury", "credit_bond"]) == [
        "credit_bond",
        "us_treasury",
    ]

    with pytest.raises(ValueError, match="未知资产"):
        market_sync.normalize_assets(["credit_bond,unknown"])


def test_run_market_sync_isolates_asset_failure():
    calls: list[str] = []

    def success(scope: str):
        def handler(as_of, history_days, lookback_days):
            calls.append(scope)
            return {"observed_at": str(as_of), "fetched": history_days, "inserted": 1}

        return handler

    def failure(as_of, history_days, lookback_days):
        calls.append("credit_bond")
        raise RuntimeError("source unavailable")

    results = market_sync.run_market_sync(
        ["cn_gov_bond", "credit_bond", "us_treasury"],
        as_of=date(2026, 11, 30),
        history_days=30,
        handlers={
            "cn_gov_bond": success("cn_gov_bond"),
            "credit_bond": failure,
            "us_treasury": success("us_treasury"),
        },
    )

    assert calls == ["cn_gov_bond", "credit_bond", "us_treasury"]
    assert [item.status for item in results] == ["success", "failed", "success"]
    assert results[1].message == "RuntimeError: source unavailable"


def test_futures_sync_looks_back_to_latest_available_business_day(monkeypatch):
    attempted: list[date] = []
    stored: list[dict] = []

    def fetch(target):
        attempted.append(target)
        if target != date(2026, 11, 27):
            raise market_sync.FuturesSourceError("not published")
        return [{"trade_date": target.isoformat()}]

    class Repository:
        @classmethod
        def from_environment(cls):
            return cls()

        def upsert_many(self, records):
            stored.extend(records)
            return {"inserted": 1, "updated": 0}

    monkeypatch.setattr(market_sync, "fetch_positions", fetch)
    monkeypatch.setattr(market_sync, "FuturesPositionRepository", Repository)

    result = market_sync.sync_cn_treasury_futures(date(2026, 11, 30), 365, 7)

    assert attempted == [date(2026, 11, 30), date(2026, 11, 27)]
    assert stored == [{"trade_date": "2026-11-27"}]
    assert result["observed_at"] == "2026-11-27"
    assert result["details"]["lookback_offset_days"] == 3


def test_us_sync_falls_back_to_previous_year_in_early_january(monkeypatch):
    requested_years: list[int] = []

    def fetch(year):
        requested_years.append(year)
        if year == 2027:
            raise market_sync.TreasurySourceError("new-year file not ready")
        return [{"trade_date": "2026-12-31", "term": "10Y", "value": 4.0}]

    class Repository:
        @classmethod
        def from_environment(cls):
            return cls()

        def upsert_many(self, records):
            assert len(records) == 1
            return {"inserted": 1, "updated": 0}

        def latest_date(self):
            return "2026-12-31"

    monkeypatch.setattr(market_sync, "fetch_treasury_yields", fetch)
    monkeypatch.setattr(market_sync, "TreasuryYieldRepository", Repository)

    result = market_sync.sync_us_treasury(date(2027, 1, 2), 365, 7)

    assert requested_years == [2027, 2026]
    assert result["observed_at"] == "2026-12-31"
    assert result["details"]["warnings"] == ["2027: new-year file not ready"]


def test_cli_range_validation_is_concise():
    parser = market_sync.build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(["--history-days", "366"])
