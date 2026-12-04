from __future__ import annotations

import pytest

from tests.unit.research.test_market_service import service


def by_metric(items, metric):
    return next(item for item in items if item.target_metric == metric)


def test_cn_yield_performance_is_bp_change_not_price_return():
    result = service().performance("cgb", selector="10Y", horizon="1D")

    item = result[0]
    assert item.target_metric == "yield_change"
    assert item.change_value == pytest.approx(10.0)
    assert item.unit == "bp"
    assert "价格回报" in item.limitations[0]


def test_credit_decomposes_yield_benchmark_and_spread():
    result = service().performance("credit", selector="10Y", horizon="1D")

    assert by_metric(result, "credit_yield_change").change_value == pytest.approx(10.0)
    assert by_metric(result, "government_yield_change").change_value == pytest.approx(10.0)
    assert by_metric(result, "credit_spread_change").change_value == pytest.approx(0.0)
    assert by_metric(result, "credit_spread_change").benchmark_id == "CN_GB_10Y"


def test_futures_only_returns_member_position_structure_metrics():
    result = service().performance("futures", selector="T", horizon="1D")

    assert {item.target_metric for item in result} == {
        "member_long_short_ratio_change",
        "top20_long_position_change",
        "top20_short_position_change",
    }
    assert all("return" not in item.target_metric and "pnl" not in item.target_metric for item in result)
    assert by_metric(result, "top20_long_position_change").change_value == 10


def test_us_benchmark_metrics_degrade_when_same_day_cn_data_is_missing():
    result = service().performance("ust", selector="10Y", horizon="1D")

    assert by_metric(result, "us_yield_change").change_value == pytest.approx(10.0)
    assert by_metric(result, "cn_yield_change").quality_status == "insufficient_data"
    assert by_metric(result, "cn_us_spread_change").quality_status == "insufficient_data"


def test_horizon_requires_enough_real_observations():
    result = service().performance("cgb", selector="10Y", horizon="5D")
    assert result[0].quality_status == "insufficient_data"
    assert result[0].change_value is None
