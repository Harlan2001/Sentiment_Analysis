"""固定研究使用的行情来源、内容版本和时间范围，供后续计算核对输入。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from backend.research.daily_chart import DailyChartReply, DailyChartService
from backend.research.event_study import MarketMark, dataset_hash
from backend.research.instrument_catalog import ResolvedInstrument, SourceMode
from backend.research.platform_readiness import require_feature
from backend.research.profiles import get_asset_profile


class SourceBindingError(ValueError):
    """所选行情的范围、时间或质量不满足研究要求。"""


class SourceVersionConflict(SourceBindingError):
    """后续研究未指定上一步的数据版本，或该版本已经变化。"""


class SourceReadUnavailable(RuntimeError):
    """指定的数据来源暂不可读，调用方需明确处理，不自动切换来源。"""


class ResearchSourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    asset_scope: str
    source_mode: SourceMode
    instrument_id: str
    metric: str
    dataset_kind: str
    start: date
    end: date
    as_of: AwareDatetime
    contract: str | None = None
    snapshot_key: str | None = None
    source_version: str | None = Field(default=None, min_length=1, max_length=128)
    expected_data_version: str | None = Field(default=None, pattern=r"^research-data:[a-f0-9]{64}$")


@dataclass(frozen=True)
class BoundResearchData:
    """JSON值冻结；每次取模型都重新解码，调用方不能修改共享数据。"""

    chart_json: str
    data_version: str

    @property
    def chart(self) -> DailyChartReply:
        return DailyChartReply.model_validate_json(self.chart_json)

    @property
    def context(self) -> ResolvedInstrument:
        return self.chart.history.context

    @property
    def cutoff(self) -> datetime:
        return self.chart.history.as_of

    @property
    def business_metric(self) -> str:
        ctx = self.context
        return "futures_price" if ctx.metric in {"close", "ohlc"} else ctx.metric

    @property
    def domain_instrument(self) -> str:
        ctx = self.context
        return (
            ctx.selector if ctx.asset_scope in {"cn_gov_bond", "us_treasury"} else ctx.instrument_id
        )

    def header(self) -> dict:
        """提取标的、数据来源、时间范围和版本信息，供下游引用同一份行情。"""
        chart = self.chart
        return {
            "asset_scope": self.context.asset_scope,
            "instrument_id": self.context.instrument_id,
            "metric": self.context.metric,
            "dataset_kind": self.context.dataset_kind,
            "source_mode": self.context.source_mode,
            "contract": self.context.contract,
            "start": chart.history.start.isoformat(),
            "end": chart.history.end.isoformat(),
            "as_of": self.cutoff.isoformat(),
            "data_version": self.data_version,
            "formal_qualification": False,
        }

    def points(self):
        chart = self.chart
        return (
            [p.evidence for p in chart.points]
            if chart.points
            else [next(p for p in bar.evidence if p.metric == "close") for bar in chart.bars]
        )

    def require_ready(self) -> None:
        """核对研究窗口、观测质量和版本是否满足要求，阻止有缺口或修订冲突的数据进入计算。"""
        require_feature("market_data", self.context.asset_scope)
        chart = self.chart
        if (
            chart.state not in {"available", "partial"}
            or not self.points()
            or chart.issues
            or chart.output_truncated
            or chart.history.possibly_truncated
            or chart.history.coverage == "unknown"
        ):
            raise SourceBindingError("所选来源缺少完整、无冲突的研究区间数据")
        evidence = (
            self.points() if chart.points else [p for bar in chart.bars for p in bar.evidence]
        )
        for point in evidence:
            if (
                point.value is None
                or point.quality_status != "available"
                or point.quality_issues
                or point.observed_at_precision != "datetime"
                or point.available_at_basis not in {"source_published_at", "client_recorded_at"}
                or point.available_at is None
                or point.retrieved_at is None
                or not point.source_version
            ):
                raise SourceBindingError("行情的历史时点或质量证据尚未通过核验")
            stamp = datetime.fromisoformat(point.observed_at)
            if (
                stamp.tzinfo is None
                or not stamp <= point.available_at <= point.retrieved_at <= self.cutoff
            ):
                raise SourceBindingError("行情时间顺序或截止点不一致")
        # 非价格指标不能通过指标别名进入价格/利差研究。
        expected = {
            "cn_gov_bond": "yield",
            "credit_bond": "credit_spread",
            "cn_treasury_futures": "futures_price",
            "us_treasury": "yield",
        }
        if self.business_metric != expected[self.context.asset_scope]:
            raise SourceBindingError("所选行情指标不适用于该研究口径")

    def assert_identity(self, asset_scope, instrument_id, metric, cutoff, *, domain=False):
        """核对资产、标的、指标和截止时点是否与绑定的行情版本相符。"""
        ctx = self.context
        scope = get_asset_profile(asset_scope).asset_scope
        expected = self.domain_instrument if domain else ctx.instrument_id
        if (
            scope != ctx.asset_scope
            or instrument_id != expected
            or metric != self.business_metric
            or cutoff != self.cutoff
        ):
            raise SourceBindingError("研究资产、标的、指标或截止时间与行情版本不一致")

    def market_marks(self) -> list[MarketMark]:
        """将已核验的图表观测转换为事件研究使用的行情记录，保留每个时点的来源。"""
        self.require_ready()
        ctx = self.context
        alias = get_asset_profile(ctx.asset_scope).short_code
        return [
            MarketMark(
                asset_scope=alias,
                instrument_id=self.domain_instrument,
                metric=self.business_metric,
                value=p.value,
                unit=p.unit,
                observed_at=p.observed_at,
                available_at=p.available_at,
                retrieved_at=p.retrieved_at,
                available_at_basis=p.available_at_basis,
                observed_at_precision=p.observed_at_precision,
                source=p.source,
                source_version=p.source_version,
                quality_status=p.quality_status,
                contract=p.contract,
                quality_issues=p.quality_issues,
            )
            for p in self.points()
        ]


class SourceResearchLoader:
    def __init__(self, chart_service=None):
        self.chart_service = chart_service if chart_service is not None else DailyChartService()

    def load(self, request: ResearchSourceRequest, *, require_pin=False) -> BoundResearchData:
        """按指定来源读取日线并核对预期版本，后续研究必须沿用预览时确认的数据。"""
        if require_pin and request.expected_data_version is None:
            raise SourceVersionConflict("后续研究必须指定前一步的数据版本")
        chart = self.chart_service.chart(
            request.asset_scope,
            request.source_mode,
            start=request.start,
            end=request.end,
            as_of=request.as_of,
            instrument_id=request.instrument_id,
            metric=request.metric,
            dataset_kind=request.dataset_kind,
            contract=request.contract,
            snapshot_key=request.snapshot_key,
            source_version=request.source_version,
            limit=200,
        )
        if chart.state not in {"available", "partial", "insufficient_data"}:
            raise SourceReadUnavailable("所选来源暂不可读取，未切换到其他来源")
        payload = {
            "context": chart.history.context.model_dump(mode="json"),
            "start": request.start.isoformat(),
            "end": request.end.isoformat(),
            "cutoff": request.as_of.astimezone(timezone.utc).isoformat(),
            "snapshot_key": request.snapshot_key,
            "selected_source_version": request.source_version,
            "points": [p.model_dump(mode="json") for p in chart.points],
            "bars": [b.model_dump(mode="json") for b in chart.bars],
            "state": chart.state,
            "issues": [i.model_dump(mode="json") for i in chart.issues],
            "source_truncated": chart.history.possibly_truncated,
            "output_truncated": chart.output_truncated,
            "coverage": chart.history.coverage,
        }
        version = "research-data:" + dataset_hash(payload)
        if request.expected_data_version is not None and request.expected_data_version != version:
            raise SourceVersionConflict("行情数据或研究上下文已变化，请重新核验数据版本")
        return BoundResearchData(chart.model_dump_json(), version)
