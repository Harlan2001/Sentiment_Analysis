"""登记标的及别名，统一解析资产和标的编号。研究资格由使用数据的服务另行检查。"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from backend.market_data.contracts import MATRIX
from backend.research.profiles import ASSET_PROFILES, get_asset_profile

CATALOG_VERSION = "research-instruments-v1"
SourceMode = Literal["legacy", "customer", "snapshot"]

TERM_NAMES = {"3M": "3个月", "6M": "6个月"}
FUTURES_NAMES = {
    "TS": "2年期国债期货",
    "TF": "5年期国债期货",
    "T": "10年期国债期货",
    "TL": "30年期国债期货",
}


class MetricDefinition(BaseModel):
    metric: str
    display_name: str
    unit: str
    chart_type: Literal["line", "candlestick", "bar"]


class DatasetDefinition(BaseModel):
    dataset_kind: str
    source_modes: list[SourceMode]
    metrics: list[MetricDefinition]
    default_metric: str
    supported_intervals: list[Literal["1D"]] = Field(default_factory=lambda: ["1D"])
    requires_contract: bool = False
    availability: Literal["not_checked"] = "not_checked"


class InstrumentDefinition(BaseModel):
    asset_scope: str
    asset_name: str
    instrument_id: str
    display_name: str
    selector: str
    timezone: str
    calendar: str
    is_legacy_default: bool
    datasets: list[DatasetDefinition]


class InstrumentCatalog(BaseModel):
    catalog_version: str = CATALOG_VERSION
    items: list[InstrumentDefinition]
    limitations: list[str] = Field(
        default_factory=lambda: [
            "静态契约目录，不表示数据已接入、K线接口已实现或已获得正式研究资格",
            "仅声明日频，不支持分钟线或自动连续合约换月",
        ]
    )


class ResolvedInstrument(BaseModel):
    catalog_version: str = CATALOG_VERSION
    asset_scope: str
    instrument_id: str
    selector: str
    source_mode: SourceMode
    dataset_kind: str
    metric: str
    unit: str
    chart_type: str
    contract: str | None = None
    requires_contract: bool
    availability: Literal["not_checked"] = "not_checked"


class CatalogNotFound(ValueError):
    """未知资产或标的。"""


def _metric(metric: str, name: str, unit: str, chart: str = "line") -> MetricDefinition:
    return MetricDefinition(metric=metric, display_name=name, unit=unit, chart_type=chart)


def _datasets(scope: str, instrument_id: str) -> list[DatasetDefinition]:
    """根据标的所在目录列出可用来源、指标和计量单位，区分期货价格与持仓数据。"""
    profile = ASSET_PROFILES[scope]
    legacy = instrument_id in profile.instruments
    customer = instrument_id in MATRIX[scope]
    modes = (["legacy"] if legacy else []) + (["customer", "snapshot"] if customer else [])
    if scope == "cn_treasury_futures":
        # 客户观测契约同时声明会员持仓和价格，不能用前者替代后者。
        return [
            DatasetDefinition(
                dataset_kind="member_positions",
                source_modes=modes,
                default_metric="member_long_short_ratio",
                metrics=[_metric("member_long_short_ratio", "会员多空比", "ratio")],
            ),
            DatasetDefinition(
                dataset_kind="futures_price",
                source_modes=["customer", "snapshot"],
                default_metric="close",
                requires_contract=True,
                metrics=[
                    _metric("ohlc", "价格K线（完整开高低收）", "price_per_100_face", "candlestick"),
                    *[
                        _metric(key, name, "price_per_100_face")
                        for key, name in [
                            ("open", "开盘价"),
                            ("high", "最高价"),
                            ("low", "最低价"),
                            ("close", "收盘价"),
                            ("settlement", "结算价"),
                        ]
                    ],
                    _metric("volume", "成交量", "contracts", "bar"),
                    _metric("open_interest", "持仓量", "contracts", "bar"),
                ],
            ),
        ]
    spread = scope == "credit_bond" and legacy
    return [
        DatasetDefinition(
            dataset_kind="credit_spread" if spread else "curve_yield",
            source_modes=modes,
            default_metric="credit_spread" if spread else "yield",
            metrics=[
                _metric("credit_spread", "信用利差", "bp")
                if spread
                else _metric("yield", "收益率", "percent")
            ],
        )
    ]


def instrument_catalog(asset_scope: str | None = None) -> InstrumentCatalog:
    """合并已有行情目录和外部来源标的，提供统一标识与可选的数据集。"""
    try:
        scopes = (
            [get_asset_profile(asset_scope).asset_scope]
            if asset_scope is not None
            else list(ASSET_PROFILES)
        )
    except ValueError as exc:
        raise CatalogNotFound(str(exc)) from exc
    items = []
    for scope in scopes:
        profile = ASSET_PROFILES[scope]
        for instrument_id in dict.fromkeys((*profile.instruments, *MATRIX[scope])):
            selector = instrument_id.rsplit("_", 1)[1]
            term = TERM_NAMES.get(selector, selector.removesuffix("Y") + "年")
            if scope == "cn_treasury_futures":
                label = FUTURES_NAMES[selector]
            elif scope == "credit_bond":
                label = (
                    (
                        "整体中短票信用利差"
                        if instrument_id in profile.instruments
                        else "AAA中短票收益率"
                    )
                    + " · "
                    + term
                )
            else:
                label = profile.display_name + " · " + term
            items.append(
                InstrumentDefinition(
                    asset_scope=scope,
                    asset_name=profile.display_name,
                    instrument_id=instrument_id,
                    display_name=label,
                    selector=selector,
                    timezone=profile.timezone,
                    calendar=profile.calendar,
                    is_legacy_default=instrument_id == profile.default_instrument,
                    datasets=_datasets(scope, instrument_id),
                )
            )
    return InstrumentCatalog(items=items)


def resolve_instrument(
    asset_scope: str,
    source_mode: SourceMode,
    *,
    instrument_id: str | None = None,
    selector: str | None = None,
    dataset_kind: str | None = None,
    metric: str | None = None,
    contract: str | None = None,
) -> ResolvedInstrument:
    """在给定来源内解析标的编号或旧选择器，遇到缺失、歧义及不兼容的指标时拒绝推断。"""
    catalog = instrument_catalog(asset_scope)
    if not instrument_id and not selector:
        raise ValueError("必须提供 instrument_id 或 selector，不自动回退默认标的")
    if instrument_id is not None:
        candidates = [item for item in catalog.items if item.instrument_id == instrument_id]
        if not candidates:
            raise CatalogNotFound("该资产不存在指定标的")
        if selector is not None and candidates[0].selector != selector:
            raise ValueError("instrument_id 与 selector 不一致")
    else:
        candidates = [item for item in catalog.items if item.selector == selector]
        if not candidates:
            raise CatalogNotFound("该资产不存在指定选择项")
    candidates = [
        item for item in candidates if any(source_mode in ds.source_modes for ds in item.datasets)
    ]
    if len(candidates) != 1:
        raise ValueError("标的与来源不兼容或映射不唯一")
    item = candidates[0]
    datasets = [
        ds
        for ds in item.datasets
        if source_mode in ds.source_modes
        and (dataset_kind is None or ds.dataset_kind == dataset_kind)
        and (metric is None or any(m.metric == metric for m in ds.metrics))
    ]
    if contract is not None:
        if (
            item.asset_scope != "cn_treasury_futures"
            or not re.fullmatch(r"(TS|TF|TL|T)\d{4}", contract)
            or contract[:-4] != item.selector
        ):
            raise ValueError("合约格式、品种或资产不一致")
    if len(datasets) != 1:
        raise ValueError("请指定与来源匹配的数据集或指标；价格和会员持仓不能混用")
    dataset = datasets[0]
    if dataset.requires_contract and contract is None:
        raise ValueError("期货价格必须指定具体 contract，不自动选择主力合约")
    if contract is not None and not dataset.requires_contract:
        raise ValueError("会员持仓目录按品种解析，不支持具体合约映射")
    chosen = next(m for m in dataset.metrics if m.metric == (metric or dataset.default_metric))
    return ResolvedInstrument(
        asset_scope=item.asset_scope,
        instrument_id=item.instrument_id,
        selector=item.selector,
        source_mode=source_mode,
        dataset_kind=dataset.dataset_kind,
        metric=chosen.metric,
        unit=chosen.unit,
        chart_type=chosen.chart_type,
        contract=contract,
        requires_contract=dataset.requires_contract,
    )
