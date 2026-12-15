from __future__ import annotations

from datetime import date, timedelta

import pytest

from backend.research.market_service import MarketDataService
from backend.research.profiles import get_asset_profile

TODAY = date.today().isoformat()
YESTERDAY = (date.today() - timedelta(days=1)).isoformat()


class MarketRepo:
    def get_cn_yield_series(self, terms, limit):
        values = {"2Y": (1.5, 1.6), "10Y": (2.0, 2.1)}
        return {
            term: [
                {"date": YESTERDAY, "value": values.get(term, (1.0, 1.1))[0]},
                {"date": TODAY, "value": values.get(term, (1.0, 1.1))[1]},
            ]
            for term in terms
        }


class CreditRepo:
    def get_market_series(self, term, limit):
        return [
            {"date": YESTERDAY, "credit": 2.5, "gov": 2.0, "spread_bp": 50.0},
            {"date": TODAY, "credit": 2.6, "gov": 2.1, "spread_bp": 50.0},
        ]

    def get_term_structure(self):
        return [{"term": "10Y", "credit": 2.6, "gov": 2.1, "spread_bp": 50.0}]


class FuturesRepo:
    def latest_trade_date(self):
        return TODAY

    def list_contracts(self, trade_date):
        return [{"contract": "T2703", "variety": "T"}]

    def get_ratio_trend(self, variety, limit, contract=None):
        return [
            {"date": YESTERDAY, "ratio": 0.9, "long_total": 90, "short_total": 100, "contract": contract or f"{variety}2703"},
            {"date": TODAY, "ratio": 1.0, "long_total": 100, "short_total": 100, "contract": contract or f"{variety}2703"},
        ]

    def get_variety_comparison(self, trade_date):
        return [{"variety": "T", "ratio": 1.0}]


class TreasuryRepo:
    def get_market_series(self, term, limit):
        return [
            {"date": YESTERDAY, "us": 4.0, "cn": 2.0, "spread_bp": -200.0},
            {"date": TODAY, "us": 4.1, "cn": None, "spread_bp": None},
        ]

    def get_curve(self):
        return [{"term": "10Y", "value": 4.1}]


def service(**overrides):
    return MarketDataService(
        market_repository=overrides.get("market_repository", MarketRepo()),
        credit_repository=overrides.get("credit_repository", CreditRepo()),
        futures_repository=overrides.get("futures_repository", FuturesRepo()),
        treasury_repository=overrides.get("treasury_repository", TreasuryRepo()),
    )


def test_asset_profiles_and_aliases_are_canonical():
    assert get_asset_profile("cgb").asset_scope == "cn_gov_bond"
    assert get_asset_profile("credit").asset_scope == "credit_bond"
    assert get_asset_profile("futures").asset_scope == "cn_treasury_futures"
    assert get_asset_profile("ust").asset_scope == "us_treasury"


def test_cn_snapshot_keeps_legacy_yields_and_computes_10y_2y_spread():
    snapshot = service().snapshot("cn_gov_bond")

    assert snapshot.quality.status == "fresh"
    assert snapshot.details["spread_10y_2y_bp"] == pytest.approx(50.0)
    ten_year = next(item for item in snapshot.instruments if item.selector == "10Y")
    assert ten_year.latest.value == pytest.approx(2.1)
    assert ten_year.change_value == pytest.approx(10.0)
    assert ten_year.change_unit == "bp"


def test_us_yield_remains_available_when_same_day_cn_benchmark_is_missing():
    snapshot = service().snapshot("us_treasury", selector="10Y")

    latest = snapshot.instruments[0].latest
    assert latest.value == pytest.approx(4.1)
    assert latest.components["cn_yield"] is None
    assert latest.components["cn_us_spread_bp"] is None
    assert snapshot.quality.status == "partial"
    assert "不插值" in snapshot.details["methodology_notes"][0]


def test_invalid_selector_is_rejected_instead_of_silently_returning_all_terms():
    with pytest.raises(ValueError, match="不支持选择项"):
        service().snapshot("us_treasury", selector="4Y")


def test_five_year_us_treasury_is_an_explicit_supported_target():
    result = service().snapshot("us_treasury", selector="5Y")
    assert result.instruments[0].instrument_id == "UST_5Y"
    assert len(result.instruments) == 1 and result.instruments[0].latest.value == 4.1


def test_overview_isolates_one_asset_failure():
    class BrokenCreditRepo(CreditRepo):
        def get_market_series(self, term, limit):
            raise RuntimeError("credit database unavailable")

    overview = service(credit_repository=BrokenCreditRepo()).overview()

    assert overview.assets["credit_bond"].quality.status == "error"
    assert overview.assets["cn_gov_bond"].quality.status == "fresh"
    assert overview.assets["cn_treasury_futures"].instruments
    assert overview.assets["us_treasury"].instruments
