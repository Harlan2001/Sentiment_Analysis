"""B04 用户白名单投影。原始行情、诊断与资格证据不直接进入响应。"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from backend.market_data.contracts import aware, validate_batch_quality
from backend.research.daily_chart import DailyChartService
from backend.research.forecast.registry import ForecastCapabilityRegistry
from backend.research.history_reader import BoundedHistoryReader
from backend.research.instrument_catalog import (
    SourceMode,
    instrument_catalog,
    resolve_instrument,
)
from backend.research.platform_readiness import FeatureDisabledError, feature_decision
from backend.research.profiles import get_asset_profile
from backend.strategy.p7_contracts import ExecutionClass
from backend.strategy.p7_service import preflight


class PublicModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class UserStatus(PublicModel):
    status: str
    missing_conditions: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)


class MarketSummary(UserStatus):
    asset_scope: str
    asset_name: str
    instrument_id: str
    instrument_name: str
    metric_name: str
    unit: str
    source_name: str
    contract: str | None = None
    contract_options: list[str] = Field(default_factory=list)
    latest_date: date | None = None
    latest_value: float | None = None
    change_value: float | None = None
    change_unit: str | None = None
    valid_days: int = 0
    coverage_note: str = "尚未核验数据覆盖"


class CapabilitySummary(UserStatus):
    name: str


class PanelSummary(PublicModel):
    market: MarketSummary
    capabilities: list[CapabilitySummary]


class CoverageSummary(PublicModel):
    start: date
    end: date
    source_name: str
    items: list[MarketSummary]
    note: str = "以下仅为所选来源和日期区间的展示覆盖，不代表预测、风险或回测资格"


SOURCES = {"legacy": "旧行情", "customer": "客户行情", "snapshot": "固定快照"}
UNITS = {
    "percent": "%",
    "bp": "基点",
    "price_per_100_face": "元/百元面值",
    "ratio": "倍",
    "contracts": "手",
}
STATES = {
    "available": ("可查看", [], ["查看行情及相关研究证据"]),
    "partial": ("部分可用", ["完整覆盖或数据质量尚待确认"], ["查看可用数据，并核对缺口"]),
    "insufficient_data": ("数据不足", ["尚无合格的日频数据"], ["补充所选区间的有效数据"]),
    "not_configured": ("尚未接入", ["行情来源尚未接入"], ["联系管理员完成数据接入"]),
    "configuration_error": ("接入待完善", ["行情接入设置尚未完成核验"], ["联系管理员核对数据接入"]),
    "timeout": ("暂时不可用", ["本次读取未完成"], ["稍后重试，持续失败时联系管理员"]),
    "connection_error": ("暂时不可用", ["本次读取未完成"], ["稍后重试，持续失败时联系管理员"]),
    "unauthorized": ("暂无访问权限", ["当前数据访问尚未获准"], ["联系管理员核对数据访问权限"]),
    "forbidden": ("暂无访问权限", ["当前数据访问尚未获准"], ["联系管理员核对数据访问权限"]),
    "missing_fields": ("数据待补齐", ["必需行情字段尚未齐全"], ["联系数据提供方补充所需字段"]),
    "invalid_data": ("数据待核对", ["行情数据尚未通过校验"], ["联系数据提供方核对后重试"]),
    "not_found": ("暂无数据", ["尚未找到所选数据"], ["核对选择项并联系管理员确认数据是否已接入"]),
    "disabled": ("功能暂不可用", ["当前资产或行情功能暂未开放"], ["联系管理员确认开放安排"]),
    "contract_required": ("待选择合约", ["尚未选择具体期货合约"], ["选择具体合约后核验价格数据"]),
    "unknown": ("状态待核验", ["本次状态尚未确认"], ["稍后重试或联系管理员"]),
}
ISSUES = {
    "incomplete_ohlc": "开盘、最高、最低、收盘四价尚未齐全",
    "duplicate_or_revision_conflict": "同日存在重复或相互冲突的数据",
    "mixed_source_version_or_contract": "同日数据的来源、批次或合约不一致",
    "mixed_observation_times": "四价并非同一日频观测",
    "unit_mismatch": "行情单位尚未统一",
    "missing_or_nonfinite_value": "行情存在缺失或无效数值",
    "unusable_quality": "行情质量尚未通过核验",
    "missing_price_provenance": "价格来源及批次证据尚未齐全",
    "contract_mismatch": "价格与所选合约不一致",
    "invalid_ohlc_range": "四价之间的高低关系不符合要求",
    "after_as_of": "部分数据在所选截止时间之后才可获得",
    "invalid_observation_time": "数据日期尚未通过核验",
}
COVERAGE_NOTES = {
    "unknown": "仅核验本次样本，完整历史覆盖尚待确认",
    "snapshot_manifest": "仅核验指定快照中的样本，非实时行情",
    "queried_window": "已查询所选日期区间，不代表所有交易日均有数据",
    "truncated": "数据达到读取上限，请缩小日期区间后核验",
}


def _status(state: str) -> dict:
    status, missing, steps = STATES.get(state, STATES["unknown"])
    return {"status": status, "missing_conditions": list(missing), "next_steps": list(steps)}


class UserSummaryService:
    def __init__(self, reader=None, registry=None, strategy_gate=preflight):
        self.reader = reader if reader is not None else BoundedHistoryReader()
        self.registry = registry if registry is not None else ForecastCapabilityRegistry()
        self.strategy_gate = strategy_gate

    @staticmethod
    def _validate_window(scopes, source_mode, start, end, as_of, snapshot_key):
        if source_mode not in SOURCES or start > end or (end - start).days > 365:
            raise ValueError("无效来源或日期范围")
        now = datetime.now(timezone.utc)
        cutoff = aware(as_of) if as_of is not None else now
        if cutoff > now:
            raise ValueError("无效截止时间")
        for scope in scopes:
            if end > cutoff.astimezone(ZoneInfo(get_asset_profile(scope).timezone)).date():
                raise ValueError("日期超出截止时间")
        if source_mode == "snapshot":
            if not snapshot_key or not re.fullmatch(r"[\w.-]{1,120}", snapshot_key):
                raise ValueError("无效快照选择")
        elif snapshot_key is not None:
            raise ValueError("来源与快照选择不一致")
        return cutoff

    def _market(
        self,
        item,
        source_mode,
        start,
        end,
        as_of,
        *,
        metric=None,
        dataset_kind=None,
        contract=None,
        snapshot_key=None,
        source_version=None,
        reader=None,
        state=None,
        contract_options=(),
    ):
        ctx = (
            resolve_instrument(
                item.asset_scope,
                source_mode,
                instrument_id=item.instrument_id,
                metric=metric,
                dataset_kind=dataset_kind,
                contract=contract,
            )
            if state is None
            else None
        )
        ds = next(
            d
            for d in item.datasets
            if source_mode in d.source_modes
            and (dataset_kind is None or d.dataset_kind == dataset_kind)
        )
        definition = next(m for m in ds.metrics if m.metric == (metric or ds.default_metric))
        output = MarketSummary(
            **_status(state or "unknown"),
            asset_scope=item.asset_scope,
            asset_name=item.asset_name,
            instrument_id=item.instrument_id,
            instrument_name=item.display_name,
            metric_name=definition.display_name,
            unit=UNITS[definition.unit],
            source_name=SOURCES[source_mode],
            contract=contract,
            contract_options=list(contract_options),
        )
        if state is not None:
            return output, ctx
        if not feature_decision("market_data", item.asset_scope).allowed:
            for key, value in _status("disabled").items():
                setattr(output, key, value)
            return output, ctx
        try:
            chart = DailyChartService(reader if reader is not None else self.reader).chart(
                item.asset_scope,
                source_mode,
                start=start,
                end=end,
                as_of=as_of,
                instrument_id=item.instrument_id,
                metric=ctx.metric,
                dataset_kind=ctx.dataset_kind,
                contract=contract,
                snapshot_key=snapshot_key,
                source_version=source_version,
                limit=200,
            )
        except FeatureDisabledError:
            chart = None
            status = _status("disabled")
        except Exception:
            chart = None
            status = _status("connection_error")
        else:
            status = _status(chart.state)
        for key, value in status.items():
            setattr(output, key, value)
        if chart is None or chart.state not in {"available", "partial", "insufficient_data"}:
            return output, ctx
        output.coverage_note = COVERAGE_NOTES.get(chart.history.coverage, COVERAGE_NOTES["unknown"])
        conditions = [ISSUES[i.code] for i in chart.issues if i.code in ISSUES]
        if chart.history.possibly_truncated or chart.output_truncated:
            conditions.append("本次读取达到数量上限，完整覆盖尚待确认")
        if not chart.history.point_in_time_verified:
            conditions.append("历史数据在当时可获得的证据尚未核验")
        output.missing_conditions = list(dict.fromkeys(output.missing_conditions + conditions))
        if conditions:
            output.next_steps = ["补齐缺失数据或核对数据口径后重新查看"]
        if chart.history.possibly_truncated or chart.output_truncated:
            output.next_steps = ["缩小日期范围后重新核验数据覆盖"]
        if chart.state not in {"available", "partial"}:
            return output, ctx
        values = [(p.day, p.value) for p in chart.points] or [(b.day, b.close) for b in chart.bars]
        output.valid_days = len(values)
        if values:
            output.latest_date, output.latest_value = values[-1]
            if len(values) > 1:
                delta = round(
                    (values[-1][1] - values[-2][1]) * (100 if ctx.unit == "percent" else 1), 6
                )
                if math.isfinite(delta):
                    output.change_value = delta
                    output.change_unit = "基点" if ctx.unit == "percent" else output.unit
                else:
                    output.missing_conditions.append("相邻有效观测的变化暂不可计算")
        return output, ctx

    def panel(
        self,
        asset_scope: str,
        source_mode: SourceMode,
        *,
        start: date,
        end: date,
        as_of: datetime | None = None,
        snapshot_key: str | None = None,
        source_version: str | None = None,
        horizon="1D",
        forecast_type="direction",
        **identity,
    ):
        ctx = resolve_instrument(asset_scope, source_mode, **identity)
        self._validate_window([ctx.asset_scope], source_mode, start, end, as_of, snapshot_key)
        if horizon not in {"1D", "5D", "20D"} or forecast_type not in {
            "direction",
            "qualitative",
            "probability",
            "magnitude",
            "interval",
        }:
            raise ValueError("不支持的预测选择项")
        if source_version is not None and not 1 <= len(source_version) <= 128:
            raise ValueError("无效数据版本")
        item = next(
            i
            for i in instrument_catalog(ctx.asset_scope).items
            if i.instrument_id == ctx.instrument_id
        )
        market, _ = self._market(
            item,
            source_mode,
            start,
            end,
            as_of,
            metric=ctx.metric,
            dataset_kind=ctx.dataset_kind,
            contract=ctx.contract,
            snapshot_key=snapshot_key,
            source_version=source_version,
        )
        capabilities = self._capabilities(ctx, horizon, forecast_type)
        return PanelSummary(market=market, capabilities=capabilities)

    def _capabilities(self, ctx, horizon, forecast_type):
        risk_conditions = {
            "cn_gov_bond": "现金流、久期及凸性尚待核验",
            "credit_bond": "现金流、久期、凸性及信用利差久期尚待核验",
            "cn_treasury_futures": "期货价格、合约面值、可交割券、转换因子及保证金参数尚待核验",
            "us_treasury": "现金流、久期、凸性及币种换算参数尚待核验",
        }
        definitions = [
            (
                "历史事件研究",
                "event_research",
                ["对应事件的审核与研究证据尚待核验"],
                "进入事件研究核对审核及样本条件",
            ),
            (
                "因子验证",
                "factor_research",
                ["对应因子的审核、证据和有效性尚待核验"],
                "进入因子专题核对所选因子",
            ),
            (
                "预测",
                "forecast_research",
                ["预测资格、独立样本与评价证据尚待核验"],
                "进入预测专题核对目标和样本资格",
            ),
            (
                "组合风险",
                "portfolio_research",
                [
                    "尚未选择持仓与估值版本",
                    "风险参数来源、有效期及核验凭证尚待确认",
                    risk_conditions[ctx.asset_scope],
                ],
                "进入组合专题选择持仓及有效风险参数",
            ),
            (
                "正式回测",
                "strategy_research",
                ["交易数据、交易规则与独立执行证据尚待核验"],
                "进入回测专题核对正式资格与执行证据",
            ),
        ]
        result = []
        for name, feature, missing, step in definitions:
            status = "待核验"
            if not feature_decision(feature, ctx.asset_scope).allowed:
                status, missing, step = "暂时不可用", ["当前功能暂未开放"], "联系管理员确认开放安排"
            else:
                try:
                    if feature == "forecast_research":
                        # 不将AAA收益率映射为信用利差，也不将会员结构映射为价格。
                        metric = "futures_price" if ctx.metric in {"ohlc", "close"} else ctx.metric
                        targets = self.registry.list(
                            asset_scope=ctx.asset_scope, instrument_id=ctx.instrument_id
                        )
                        target = next(
                            (
                                t
                                for t in targets
                                if t.target_metric == metric
                                and t.horizon == horizon
                                and t.forecast_type == forecast_type
                            ),
                            None,
                        )
                        if target is None:
                            status, missing = (
                                "口径不适用",
                                ["所选指标与当前预测目标不一致或目标尚未登记"],
                            )
                        elif target.capability_status != "formal":
                            status, missing = "尚未开放", ["所选目标的正式预测资格尚未通过"]
                    elif feature == "strategy_research":
                        # 原预检按具体身份执行，不借用连续研究序列或活跃券别名。
                        decision = self.strategy_gate(
                            ctx.contract or ctx.instrument_id, ExecutionClass.FORMAL
                        )
                        if not decision["allowed"]:
                            status = "尚未开放"
                except Exception:
                    status = "待核验"
                    missing = ["本次资格状态尚未确认"]
                    step = "稍后重试或进入对应专题核验资格"
            result.append(
                CapabilitySummary(
                    name=name, status=status, missing_conditions=list(missing), next_steps=[step]
                )
            )
        return result

    def coverage(
        self,
        source_mode: SourceMode,
        *,
        start: date,
        end: date,
        asset_scope: str | None = None,
        as_of: datetime | None = None,
        snapshot_key: str | None = None,
        contract: str | None = None,
    ):
        items = [
            i
            for i in instrument_catalog(asset_scope).items
            if any(source_mode in d.source_modes for d in i.datasets)
        ]
        cutoff = self._validate_window(
            {i.asset_scope for i in items}, source_mode, start, end, as_of, snapshot_key
        )
        if contract is not None and not re.fullmatch(r"(TS|TF|TL|T)\d{4}", contract):
            raise ValueError("无效合约选择")
        if contract is not None and not any(i.asset_scope == "cn_treasury_futures" for i in items):
            raise ValueError("非期货资产不接受合约选择")
        # 客户/快照在同一次读取中取样，循环仅在内存重用，不按标的重复远程读取。
        reader, records, failure = self.reader, [], None
        if any(feature_decision("market_data", i.asset_scope).allowed for i in items):
            if source_mode in {"customer", "snapshot"}:
                reader, records, failure = self._coverage_sample(source_mode, cutoff, snapshot_key)
        result = []
        for item in items:
            ds = next(
                d
                for d in item.datasets
                if source_mode in d.source_modes
                and (
                    item.asset_scope != "cn_treasury_futures"
                    or d.dataset_kind
                    == ("member_positions" if source_mode == "legacy" else "futures_price")
                )
            )
            metric = "ohlc" if ds.dataset_kind == "futures_price" else ds.default_metric
            chosen_contract, options = None, []
            state = failure
            if not feature_decision("market_data", item.asset_scope).allowed:
                state = "disabled"
            elif ds.requires_contract:
                options = sorted(
                    {
                        r.contract
                        for r in records
                        if r.instrument_id == item.instrument_id
                        and r.contract
                        and r.observed_at <= cutoff
                        and r.available_at <= cutoff
                        and r.dataset_kind == "futures_price"
                        and start
                        <= (
                            r.observed_at.date()
                            if r.observed_at_precision == "date"
                            else r.observed_at.astimezone(ZoneInfo(item.timezone)).date()
                        )
                        <= end
                    }
                )
                if contract is not None and contract[:-4] == item.selector:
                    chosen_contract = contract
                elif state is None:
                    state = "contract_required"
            row, _ = self._market(
                item,
                source_mode,
                start,
                end,
                as_of,
                metric=metric,
                dataset_kind=ds.dataset_kind,
                contract=chosen_contract,
                snapshot_key=snapshot_key,
                reader=reader,
                state=state,
                contract_options=options,
            )
            result.append(row)
        return CoverageSummary(start=start, end=end, source_name=SOURCES[source_mode], items=result)

    def _coverage_sample(self, source_mode, cutoff, snapshot_key):
        records = []
        try:
            if source_mode == "customer":
                try:
                    config = self.reader.config_loader()
                    adapter = self.reader.customer_factory(config) if config is not None else None
                except (ValueError, OSError):
                    return self.reader, [], "configuration_error"
                if config is None:
                    return self.reader, records, "not_configured"
                reply = adapter.read(cutoff=cutoff, limit=200)
                if reply.state not in {"available", "partial"}:
                    return self.reader, records, reply.state
                records = reply.records

                class FrozenCustomer:
                    def read(self, **kwargs):
                        return reply

                reader = BoundedHistoryReader(
                    config_loader=lambda: object(), customer_factory=lambda _: FrozenCustomer()
                )
            else:
                snapshot = self.reader.snapshot_factory().get(snapshot_key)
                if snapshot is None:
                    return self.reader, records, "not_found"
                records = snapshot.records
                if snapshot.validation_cutoff_at > datetime.now(timezone.utc):
                    return self.reader, [], "invalid_data"

                class FrozenSnapshot:
                    def get(self, key):
                        return snapshot

                reader = BoundedHistoryReader(snapshot_factory=FrozenSnapshot)
            if len(records) > 200:
                return self.reader, [], "invalid_data"
            validate_batch_quality(records)
            return reader, records, None
        except (ValueError, OSError):
            return self.reader, [], "invalid_data"
        except Exception:
            return self.reader, [], "connection_error"
