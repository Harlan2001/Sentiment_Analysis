"""P0 四资产配置。

这里只声明 P1 已有真实数据支持的研究对象和市场指标，不将后续阶段的
预测、交易或风险能力伪装为已开放。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class AssetResearchProfile:
    asset_scope: str
    display_name: str
    short_code: str
    instruments: tuple[str, ...]
    default_instrument: str
    benchmark: str
    direction_axis: str
    timezone: str
    calendar: str
    horizons: tuple[str, ...]
    market_metric: str
    market_unit: str
    source_code: str
    source_name: str
    supported_granularities: tuple[str, ...]
    capabilities: dict[str, str]
    profile_version: str = "p1-v1"

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


ASSET_PROFILES: dict[str, AssetResearchProfile] = {
    "cn_gov_bond": AssetResearchProfile(
        asset_scope="cn_gov_bond",
        display_name="中国国债",
        short_code="cgb",
        instruments=("CN_GB_3M", "CN_GB_6M", "CN_GB_1Y", "CN_GB_2Y", "CN_GB_3Y", "CN_GB_5Y", "CN_GB_7Y", "CN_GB_10Y", "CN_GB_30Y"),
        default_instrument="CN_GB_10Y",
        benchmark="CN_GB_10Y",
        direction_axis="yield",
        timezone="Asia/Shanghai",
        calendar="CN_BOND",
        horizons=("3M", "6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "30Y"),
        market_metric="yield",
        market_unit="percent",
        source_code="chinabond",
        source_name="中债国债收益率曲线",
        supported_granularities=("curve", "tenor"),
        capabilities={"display": "available", "analysis": "partial", "validation": "legacy", "trading": "conditional"},
    ),
    "credit_bond": AssetResearchProfile(
        asset_scope="credit_bond",
        display_name="信用债",
        short_code="credit",
        instruments=("CREDIT_CURVE_ALL_1Y", "CREDIT_CURVE_ALL_2Y", "CREDIT_CURVE_ALL_3Y", "CREDIT_CURVE_ALL_5Y", "CREDIT_CURVE_ALL_7Y", "CREDIT_CURVE_ALL_10Y"),
        default_instrument="CREDIT_CURVE_ALL_10Y",
        benchmark="CN_GB_SAME_TENOR",
        direction_axis="credit_spread",
        timezone="Asia/Shanghai",
        calendar="CN_BOND",
        horizons=("1Y", "2Y", "3Y", "5Y", "7Y", "10Y"),
        market_metric="credit_spread",
        market_unit="bp",
        source_code="chinabond",
        source_name="中债中短期票据收益率曲线",
        supported_granularities=("overall_curve", "tenor"),
        capabilities={"display": "available", "analysis": "overall_curve_only", "validation": "conditional", "trading": "not_enabled"},
    ),
    "cn_treasury_futures": AssetResearchProfile(
        asset_scope="cn_treasury_futures",
        display_name="国债期货",
        short_code="futures",
        instruments=("FUT_TS", "FUT_TF", "FUT_T", "FUT_TL"),
        default_instrument="FUT_T",
        benchmark="CFFEX_MEMBER_RANKING",
        direction_axis="position_structure",
        timezone="Asia/Shanghai",
        calendar="CFFEX",
        horizons=("TS", "TF", "T", "TL"),
        market_metric="member_long_short_ratio",
        market_unit="ratio",
        source_code="cffex",
        source_name="中国金融期货交易所成交持仓排名",
        supported_granularities=("product", "contract", "member_ranking"),
        capabilities={"display": "position_structure_only", "analysis": "partial", "validation": "not_enabled", "trading": "conditional"},
    ),
    "us_treasury": AssetResearchProfile(
        asset_scope="us_treasury",
        display_name="美债",
        short_code="ust",
        instruments=("UST_2Y", "UST_5Y", "UST_10Y", "UST_30Y"),
        default_instrument="UST_10Y",
        benchmark="UST_10Y",
        direction_axis="yield",
        timezone="America/New_York",
        calendar="US_BOND",
        horizons=("2Y", "5Y", "10Y", "30Y"),
        market_metric="yield",
        market_unit="percent",
        source_code="us_treasury",
        source_name="美国财政部日度国债收益率曲线",
        supported_granularities=("curve", "tenor", "cn_us_same_day_spread"),
        capabilities={"display": "available", "analysis": "partial", "validation": "conditional", "trading": "not_enabled"},
    ),
}

_ALIASES = {profile.short_code: scope for scope, profile in ASSET_PROFILES.items()}


def get_asset_profile(asset_scope: str) -> AssetResearchProfile:
    canonical = _ALIASES.get(asset_scope, asset_scope)
    try:
        return ASSET_PROFILES[canonical]
    except KeyError as exc:
        raise ValueError(f"未知资产: {asset_scope}") from exc
