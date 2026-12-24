from __future__ import annotations

import pytest

from backend.market_data.contracts import MATRIX
from backend.research.instrument_catalog import (
    CatalogNotFound,
    instrument_catalog,
    resolve_instrument,
)
from backend.research.profiles import ASSET_PROFILES


def test_catalog_preserves_all_legacy_and_customer_instruments():
    catalog = instrument_catalog()
    assert len(catalog.items) == 27
    assert len({i.instrument_id for i in catalog.items}) == 27
    for scope, profile in ASSET_PROFILES.items():
        items = [i for i in catalog.items if i.asset_scope == scope]
        assert {i.instrument_id for i in items} == set(profile.instruments) | set(MATRIX[scope])
        assert [i.instrument_id for i in items if i.is_legacy_default] == [
            profile.default_instrument,
        ]
        for item in items:
            assert item.timezone == profile.timezone
            assert item.calendar == profile.calendar
            for dataset in item.datasets:
                assert dataset.availability == "not_checked"
                assert dataset.supported_intervals == ["1D"]
                assert dataset.default_metric in {m.metric for m in dataset.metrics}
    assert catalog.limitations


@pytest.mark.parametrize("scope,profile", ASSET_PROFILES.items())
def test_every_legacy_selector_round_trips(scope, profile):
    for instrument_id, selector in zip(profile.instruments, profile.horizons, strict=True):
        result = resolve_instrument(profile.short_code, "legacy", selector=selector)
        assert result.asset_scope == scope
        assert result.instrument_id == instrument_id
        assert result.metric == profile.market_metric
        assert result.unit == profile.market_unit


@pytest.mark.parametrize("mode", ["customer", "snapshot"])
def test_customer_matrix_round_trips_without_promoting_availability(mode):
    for scope, instruments in MATRIX.items():
        for instrument_id in instruments:
            kwargs = {"dataset_kind": "member_positions"} if scope == "cn_treasury_futures" else {}
            result = resolve_instrument(
                scope,
                mode,
                selector=instrument_id.rsplit("_", 1)[1],
                **kwargs,
            )
            assert result.instrument_id == instrument_id
            assert result.availability == "not_checked"


def test_credit_curves_remain_distinct():
    legacy = resolve_instrument("credit", "legacy", selector="10Y")
    customer = resolve_instrument("credit", "customer", selector="10Y")
    assert (legacy.instrument_id, legacy.metric, legacy.unit) == (
        "CREDIT_CURVE_ALL_10Y",
        "credit_spread",
        "bp",
    )
    assert (customer.instrument_id, customer.metric, customer.unit) == (
        "AAA_MTN_10Y",
        "yield",
        "percent",
    )


@pytest.mark.parametrize(
    "selector,contract",
    [
        ("TS", "TS2703"),
        ("TF", "TF2703"),
        ("T", "T2703"),
        ("TL", "TL2703"),
    ],
)
def test_futures_price_identity_and_kline_contract(selector, contract):
    result = resolve_instrument(
        "futures",
        "customer",
        selector=selector,
        metric="ohlc",
        contract=contract,
    )
    assert result.instrument_id == f"FUT_{selector}"
    assert result.contract == contract
    assert result.dataset_kind == "futures_price"
    assert result.chart_type == "candlestick"
    assert result.unit == "price_per_100_face"
    assert result.requires_contract
    close = resolve_instrument(
        "futures",
        "snapshot",
        instrument_id=f"FUT_{selector}",
        dataset_kind="futures_price",
        contract=contract,
    )
    assert close.metric == "close"
    assert close.chart_type == "line"


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"instrument_id": "CN_GB_10Y", "selector": "5Y"},
        {"instrument_id": "CN_GB_3M", "source_mode": "customer"},
        {
            "asset_scope": "credit",
            "instrument_id": "CREDIT_CURVE_ALL_10Y",
            "source_mode": "customer",
        },
        {"asset_scope": "credit", "instrument_id": "AAA_MTN_10Y"},
        {"selector": "10Y", "metric": "close"},
        {"selector": "10Y", "dataset_kind": "futures_price"},
        {"selector": "10Y", "contract": "T2703"},
        {"asset_scope": "futures", "selector": "T", "source_mode": "customer"},
        {"asset_scope": "futures", "selector": "T", "metric": "ohlc"},
        {"asset_scope": "futures", "selector": "T", "source_mode": "customer", "metric": "ohlc"},
        {
            "asset_scope": "futures",
            "selector": "T",
            "source_mode": "customer",
            "metric": "ohlc",
            "contract": "TF2703",
        },
        {
            "asset_scope": "futures",
            "selector": "T",
            "source_mode": "customer",
            "metric": "ohlc",
            "contract": "T2703junk",
        },
        {"asset_scope": "futures", "selector": "T", "contract": "T2703"},
    ],
)
def test_invalid_combinations_never_fall_back(kwargs):
    params = {"asset_scope": "cgb", "source_mode": "legacy", **kwargs}
    with pytest.raises(ValueError):
        resolve_instrument(**params)


@pytest.mark.parametrize(
    "scope,kwargs",
    [
        ("unknown", {"selector": "10Y"}),
        ("cgb", {"instrument_id": "UST_10Y"}),
        ("ust", {"selector": "4Y"}),
    ],
)
def test_unknown_targets_are_not_found(scope, kwargs):
    with pytest.raises(CatalogNotFound):
        resolve_instrument(scope, "legacy", **kwargs)


def test_catalog_returns_independent_models():
    first = instrument_catalog("cgb")
    first.items[0].datasets[0].source_modes.clear()
    assert instrument_catalog("cgb").items[0].datasets[0].source_modes == ["legacy"]
