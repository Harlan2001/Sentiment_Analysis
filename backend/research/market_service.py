"""将已有市场表中的行情转换为统一的只读观测值。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from backend.repositories.credit_curve_repository import CreditCurveRepository
from backend.repositories.futures_position_repository import FuturesPositionRepository
from backend.repositories.market_observation_repository import MarketObservationRepository
from backend.repositories.treasury_yield_repository import TreasuryYieldRepository
from backend.research.market_contracts import (
    MarketInstrument,
    MarketObservation,
    MarketOverview,
    MarketPerformance,
    MarketQuality,
    MarketSnapshot,
    display_quality,
)
from backend.research.market_performance import WINDOWS, calculate_performance
from backend.research.platform_readiness import require_feature
from backend.research.profiles import ASSET_PROFILES, AssetResearchProfile, get_asset_profile
from backend.tools.futures_source import VARIETIES, VARIETY_LABELS

TERM_LABELS = {
    "3M": "3个月", "6M": "6个月", "1Y": "1年", "2Y": "2年", "3Y": "3年",
    "5Y": "5年", "7Y": "7年", "10Y": "10年", "30Y": "30年",
}


class MarketDataService:
    def __init__(
        self,
        market_repository: MarketObservationRepository | None = None,
        credit_repository: CreditCurveRepository | None = None,
        futures_repository: FuturesPositionRepository | None = None,
        treasury_repository: TreasuryYieldRepository | None = None,
    ) -> None:
        self.market_repository = market_repository or MarketObservationRepository.from_environment()
        self.credit_repository = credit_repository or CreditCurveRepository.from_environment()
        self.futures_repository = futures_repository or FuturesPositionRepository.from_environment()
        self.treasury_repository = treasury_repository or TreasuryYieldRepository.from_environment()

    def assets(self) -> list[dict[str, object]]:
        return [profile.to_dict() for profile in ASSET_PROFILES.values()]

    def snapshot(self, asset_scope: str, *, limit: int = 60, selector: str | None = None) -> MarketSnapshot:
        """根据资产配置选择行情读取方式，保留请求的查询范围和标的选择。"""
        profile = get_asset_profile(asset_scope)
        require_feature("market_data", profile.asset_scope)
        adapters: dict[str, Callable[[AssetResearchProfile, int, str | None], MarketSnapshot]] = {
            "cn_gov_bond": self._cn_gov_bond,
            "credit_bond": self._credit_bond,
            "cn_treasury_futures": self._cn_treasury_futures,
            "us_treasury": self._us_treasury,
        }
        return adapters[profile.asset_scope](profile, limit, selector)

    def overview(self, *, limit: int = 60) -> MarketOverview:
        """分别查询各资产快照，单个来源故障只影响对应资产的状态。"""
        assets: dict[str, MarketSnapshot] = {}
        for scope, profile in ASSET_PROFILES.items():
            try:
                assets[scope] = self.snapshot(scope, limit=limit)
            except Exception as exc:  # 单资产错误必须被隔离
                assets[scope] = MarketSnapshot(
                    asset_scope=scope,
                    display_name=profile.display_name,
                    default_instrument=profile.default_instrument,
                    source={"code": profile.source_code, "name": profile.source_name},
                    timezone=profile.timezone,
                    calendar=profile.calendar,
                    quality=MarketQuality(status="error", warnings=[f"该资产数据读取失败: {type(exc).__name__}"]),
                )
        return MarketOverview(assets=assets, generated_at=datetime.now(timezone.utc).isoformat())

    def performance(
        self,
        asset_scope: str,
        *,
        selector: str | None = None,
        horizon: str = "1D",
    ) -> list[MarketPerformance]:
        """读取真实序列并按资产专属口径计算统一 P4 结果。"""

        if horizon not in WINDOWS:
            raise ValueError(f"不支持的研究周期: {horizon}")
        profile = get_asset_profile(asset_scope)
        snapshot = self.snapshot(profile.asset_scope, selector=selector, limit=WINDOWS[horizon] + 1)
        instrument = next(
            (
                item
                for item in snapshot.instruments
                if item.selector == selector or (selector is None and item.instrument_id == profile.default_instrument)
            ),
            None,
        )
        if instrument is None:
            raise ValueError(f"{profile.display_name}没有可用的目标标的")
        return calculate_performance(snapshot, instrument, horizon)

    @staticmethod
    def _base_snapshot(profile: AssetResearchProfile, latest: str | None, instruments: list[MarketInstrument], warnings: list[str] | None = None, **details: Any) -> MarketSnapshot:
        return MarketSnapshot(
            asset_scope=profile.asset_scope,
            display_name=profile.display_name,
            default_instrument=profile.default_instrument,
            source={"code": profile.source_code, "name": profile.source_name},
            observed_at=latest,
            timezone=profile.timezone,
            calendar=profile.calendar,
            quality=display_quality(latest, partial_warnings=warnings),
            instruments=instruments,
            details=details,
        )

    def _cn_gov_bond(self, profile: AssetResearchProfile, limit: int, selector: str | None) -> MarketSnapshot:
        """按所选期限读取国债收益率，未限定期限时返回该资产全部支持的期限。"""
        self._validate_selector(profile, selector)
        terms = [selector] if selector in profile.horizons else list(profile.horizons)
        series_by_term = self.market_repository.get_cn_yield_series(terms, limit)
        instruments = [self._yield_instrument(f"CN_GB_{term}", term, rows, "yield") for term, rows in series_by_term.items()]
        latest = max((item.latest.observed_at for item in instruments if item.latest), default=None)
        by_term = {item.selector: item for item in instruments}
        spread = None
        ten_year = by_term.get("10Y")
        two_year = by_term.get("2Y")
        if (
            ten_year
            and two_year
            and ten_year.latest
            and two_year.latest
            and ten_year.latest.value is not None
            and two_year.latest.value is not None
        ):
            spread = round((ten_year.latest.value - two_year.latest.value) * 100, 2)
        return self._base_snapshot(profile, latest, instruments, spread_10y_2y_bp=spread)

    def _credit_bond(self, profile: AssetResearchProfile, limit: int, selector: str | None) -> MarketSnapshot:
        """按期限组织信用债曲线和利差，保留可获取的市场观测。"""
        self._validate_selector(profile, selector)
        terms = [selector] if selector in profile.horizons else list(profile.horizons)
        instruments: list[MarketInstrument] = []
        missing_benchmark = False
        for term in terms:
            rows = self.credit_repository.get_market_series(term, limit=limit)
            missing_benchmark = missing_benchmark or any(row["gov"] is None for row in rows)
            series = [MarketObservation(observed_at=row["date"], value=row["spread_bp"], unit="bp", components={"credit_yield": row["credit"], "gov_yield": row["gov"], "yield_unit": "percent"}) for row in rows]
            instruments.append(self._instrument(f"CREDIT_CURVE_ALL_{term}", term, "credit_spread", "bp", series, change_scale=1))
        latest = max((item.latest.observed_at for item in instruments if item.latest), default=None)
        warnings = ["部分信用债观测缺少同日同期限国债，未计算对应信用利差"] if missing_benchmark else []
        return self._base_snapshot(
            profile,
            latest,
            instruments,
            warnings,
            term_structure=self.credit_repository.get_term_structure(),
            methodology_notes=["当前仅支持整体中短期票据曲线，不支持评级、行业、主体或单券结论"],
        )

    def _cn_treasury_futures(self, profile: AssetResearchProfile, limit: int, selector: str | None) -> MarketSnapshot:
        """按最新交易日确定可用合约，从会员持仓数据构造期货概览。"""
        self._validate_selector(profile, selector)
        overview_date = self.futures_repository.latest_trade_date()
        contracts = self.futures_repository.list_contracts(overview_date) if overview_date else []
        instruments: list[MarketInstrument] = []
        varieties = [selector] if selector in VARIETIES else list(VARIETIES)
        for variety in varieties:
            rows = self.futures_repository.get_ratio_trend(variety, limit)
            series = [MarketObservation(observed_at=row["date"], value=row["ratio"], unit="ratio", components={"long_total": row["long_total"], "short_total": row["short_total"], "contract": row.get("contract")}) for row in rows]
            instruments.append(self._instrument(f"FUT_{variety}", variety, "member_long_short_ratio", "ratio", series, change_scale=1, label=VARIETY_LABELS[variety]))
        latest = str(overview_date) if overview_date else max((item.latest.observed_at for item in instruments if item.latest), default=None)
        return self._base_snapshot(
            profile,
            latest,
            instruments,
            contracts=contracts,
            comparison=self.futures_repository.get_variety_comparison(overview_date) if overview_date else [],
            methodology_notes=["仅为中金所前20名会员排名结构，不等于全市场持仓、客户持仓或价格收益"],
        )

    def _us_treasury(self, profile: AssetResearchProfile, limit: int, selector: str | None) -> MarketSnapshot:
        """按美债期限装配收益率序列，保留最新观测时间和原始单位。"""
        self._validate_selector(profile, selector)
        terms = [selector] if selector in profile.horizons else list(profile.horizons)
        instruments: list[MarketInstrument] = []
        missing_benchmark = False
        for term in terms:
            rows = self.treasury_repository.get_market_series(term, limit=limit)
            missing_benchmark = missing_benchmark or any(row["cn"] is None for row in rows)
            series = [MarketObservation(observed_at=row["date"], value=row["us"], unit="percent", components={"cn_yield": row["cn"], "cn_us_spread_bp": row["spread_bp"], "alignment": "same_calendar_date_no_interpolation"}) for row in rows]
            instruments.append(self._instrument(f"UST_{term}", term, "yield", "percent", series, change_scale=100))
        latest = max((item.latest.observed_at for item in instruments if item.latest), default=None)
        warnings = ["部分美债观测缺少同日同期限中债，未计算对应中美利差"] if missing_benchmark else []
        return self._base_snapshot(
            profile,
            latest,
            instruments,
            warnings,
            curve=self.treasury_repository.get_curve(),
            spread_definition="CN yield - US yield",
            methodology_notes=["中美利差仅使用双方同日有效观测，不插值"],
        )

    def _yield_instrument(self, instrument_id: str, term: str, rows: list[dict[str, Any]], metric: str) -> MarketInstrument:
        series = [MarketObservation(observed_at=row["date"], value=row["value"], unit="percent") for row in rows]
        return self._instrument(instrument_id, term, metric, "percent", series, change_scale=100)

    @staticmethod
    def _instrument(instrument_id: str, selector: str, metric: str, unit: str, series: list[MarketObservation], *, change_scale: float, label: str | None = None) -> MarketInstrument:
        """用末两次观测计算变化量，百分比指标的变化按基点展示。"""
        latest = series[-1] if series else None
        previous = series[-2] if len(series) > 1 else None
        change = None if not latest or not previous or latest.value is None or previous.value is None else round((latest.value - previous.value) * change_scale, 4)
        return MarketInstrument(
            instrument_id=instrument_id,
            label=label or TERM_LABELS.get(selector, selector),
            selector=selector,
            metric=metric,
            unit=unit,
            latest=latest,
            previous=previous,
            change_value=change,
            change_unit="bp" if unit == "percent" else unit,
            series=series,
        )

    @staticmethod
    def _validate_selector(profile: AssetResearchProfile, selector: str | None) -> None:
        if selector is not None and selector not in profile.horizons:
            allowed = "、".join(profile.horizons)
            raise ValueError(f"{profile.display_name}不支持选择项 {selector}；可选值：{allowed}")
