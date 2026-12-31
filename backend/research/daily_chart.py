"""日频图表：同日同来源同版本完整数据才可形成图点或K线。"""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from backend.research.history_reader import BoundedHistoryReader, HistoryPoint, HistoryReply
from backend.research.instrument_catalog import SourceMode
from backend.research.profiles import get_asset_profile


class ChartIssue(BaseModel):
    day: date | None = None
    code: str
    missing_fields: list[str] = Field(default_factory=list)


class DailyValue(BaseModel):
    day: date
    value: float
    evidence: HistoryPoint


class DailyCandle(BaseModel):
    day: date
    open: float
    high: float
    low: float
    close: float
    contract: str
    source: str
    source_version: str
    evidence: list[HistoryPoint]


class DailyChartReply(BaseModel):
    history: HistoryReply
    interval: Literal["1D"] = "1D"
    state: str
    chart_type: str
    points: list[DailyValue] = Field(default_factory=list)
    bars: list[DailyCandle] = Field(default_factory=list)
    issues: list[ChartIssue] = Field(default_factory=list)
    rejected_day_count: int = 0
    output_truncated: bool = False
    data_snapshot_id: str | None = None


class DailyChartService:
    def __init__(self, reader: BoundedHistoryReader | None = None):
        self.reader = reader if reader is not None else BoundedHistoryReader()

    def chart(
        self,
        asset_scope: str,
        source_mode: SourceMode,
        *,
        start: date,
        end: date,
        limit: int = 60,
        interval: str = "1D",
        source_version: str | None = None,
        as_of: datetime | None = None,
        **identity,
    ) -> DailyChartReply:
        """按日组装行情图点或价格柱，核对指定数据版本，保留缺项和版本冲突的诊断信息。"""
        if interval != "1D" or not 1 <= limit <= 200:
            raise ValueError("仅支持日频，图点/柱数须在1..200")
        if source_version is not None and not 1 <= len(source_version) <= 128:
            raise ValueError("source_version长度须在1..128")
        history = self.reader.read_window(
            asset_scope,
            source_mode,
            start=start,
            end=end,
            as_of=as_of,
            **identity,
        )
        result = DailyChartReply(
            history=history, state=history.state, chart_type=history.context.chart_type
        )
        if history.state not in {"available", "partial"}:
            return result
        zone = ZoneInfo(get_asset_profile(history.context.asset_scope).timezone)
        grouped = defaultdict(list)
        for point in history.points:
            if source_version is not None and point.source_version != source_version:
                continue
            try:
                if point.observed_at_precision == "date":
                    day = date.fromisoformat(point.observed_at[:10])
                else:
                    timestamp = datetime.fromisoformat(point.observed_at)
                    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                        raise ValueError("缺少时区")
                    day = timestamp.astimezone(zone).date()
            except ValueError:
                result.issues.append(ChartIssue(code="invalid_observation_time"))
                continue
            if start <= day <= end:
                grouped[day].append(point)
        candle = history.context.metric == "ohlc"
        required = {"open", "high", "low", "close"} if candle else {history.context.metric}
        for day, rows in sorted(grouped.items()):
            rows = sorted(rows, key=lambda p: (p.metric, p.source, p.source_version or ""))
            issue = self._validate(rows, required, history, candle)
            if issue is not None:
                issue.day = day
                result.issues.append(issue)
                result.rejected_day_count += 1
                continue
            if candle:
                values = {p.metric: p.value for p in rows}
                if values["low"] > min(values.values()) or values["high"] < max(values.values()):
                    result.issues.append(ChartIssue(day=day, code="invalid_ohlc_range"))
                    result.rejected_day_count += 1
                    continue
                result.bars.append(
                    DailyCandle(
                        day=day,
                        **values,
                        contract=rows[0].contract,
                        source=rows[0].source,
                        source_version=rows[0].source_version,
                        evidence=rows,
                    )
                )
            else:
                result.points.append(DailyValue(day=day, value=rows[0].value, evidence=rows[0]))
        result.output_truncated = len(result.bars or result.points) > limit
        # 固定选择区间内最早limit个有效日，始终升序，不会因输入顺序变化而选不同修订。
        result.points, result.bars = result.points[:limit], result.bars[:limit]
        if not result.points and not result.bars:
            result.state = "insufficient_data"
            result.issues.append(ChartIssue(code="no_qualified_daily_data"))
        else:
            result.state = (
                "available"
                if (
                    not result.issues
                    and not result.output_truncated
                    and not history.possibly_truncated
                    and history.coverage != "unknown"
                    and history.point_in_time_verified
                )
                else "partial"
            )
            # 内容标识，不落库或冒充持久化历史版本。
            payload = (
                history.context.model_dump_json()
                + str(start)
                + str(end)
                + history.as_of.isoformat()
                + str(source_version)
                + "".join(p.model_dump_json() for p in result.points)
                + "".join(b.model_dump_json() for b in result.bars)
            )
            result.data_snapshot_id = "chart-sha256:" + hashlib.sha256(payload.encode()).hexdigest()
        return result

    @staticmethod
    def _validate(rows, required, history, candle) -> ChartIssue | None:
        """检查同一交易日的指标是否齐全、是否存在多个修订版本以及价格关系是否合理。"""
        metrics = [p.metric for p in rows]
        if len(metrics) != len(set(metrics)):
            return ChartIssue(code="duplicate_or_revision_conflict")
        missing = required - set(metrics)
        if missing:
            return ChartIssue(
                code="incomplete_ohlc" if candle else "missing_metric",
                missing_fields=sorted(missing),
            )
        if set(metrics) != required:
            return ChartIssue(code="unexpected_metric")
        if len({(p.source, p.source_version, p.contract) for p in rows}) != 1:
            return ChartIssue(code="mixed_source_version_or_contract")
        if candle and len({(p.observed_at_precision, p.observed_at) for p in rows}) != 1:
            return ChartIssue(code="mixed_observation_times")
        if any(p.unit != history.context.unit for p in rows):
            return ChartIssue(code="unit_mismatch")
        if any(p.value is None or not math.isfinite(p.value) for p in rows):
            return ChartIssue(code="missing_or_nonfinite_value")
        if any(p.quality_status in {"missing", "invalid"} for p in rows):
            return ChartIssue(code="unusable_quality")
        if history.context.requires_contract:
            if any(p.contract != history.context.contract for p in rows):
                return ChartIssue(code="contract_mismatch")
            if any(not p.source or not p.source_version for p in rows):
                return ChartIssue(code="missing_price_provenance")
            if any(p.value < 0 for p in rows):
                return ChartIssue(code="negative_price_or_quantity")
        if any(p.available_at is not None and p.available_at > history.as_of for p in rows):
            return ChartIssue(code="after_as_of")
        return None
