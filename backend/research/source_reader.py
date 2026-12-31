"""按请求指定的来源读取市场观测，统一返回来源版本和可用状态。"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Callable

from pydantic import BaseModel, Field

from backend.market_data.adapters import CustomerHTTPAdapter
from backend.market_data.contracts import DataState, Observation, validate_batch_quality
from backend.repositories.market_snapshot_repository import MarketSnapshotRepository
from backend.research.instrument_catalog import ResolvedInstrument, SourceMode, resolve_instrument
from backend.research.market_service import MarketDataService
from backend.research.platform_readiness import FeatureDisabledError, require_feature


class SourcePoint(BaseModel):
    observed_at: str
    metric: str
    value: float | None = Field(allow_inf_nan=False)
    unit: str
    source: str
    source_version: str | None = None
    available_at: datetime | None = None
    retrieved_at: datetime | None = None
    quality_status: str
    contract: str | None = None


class SourceReadReply(BaseModel):
    context: ResolvedInstrument
    state: DataState
    message: str
    source_mode: SourceMode
    read_at: datetime
    snapshot_key: str | None = None
    snapshot_cutoff_at: datetime | None = None
    points: list[SourcePoint] = Field(default_factory=list)
    upstream_record_count: int = 0
    matched_record_count: int = 0
    possibly_truncated: bool = False
    limitations: list[str] = Field(
        default_factory=lambda: [
            "只读展示数据；不授予历史研究、预测、风险或回测资格",
            "条数是观测数，不是K线根数；不提供历史区间、翻页、排序修订或连续合约拼接",
        ]
    )


class UnifiedSourceReader:
    def __init__(
        self,
        *,
        legacy_factory: Callable = MarketDataService,
        config_loader: Callable | None = None,
        customer_factory: Callable = CustomerHTTPAdapter,
        snapshot_factory: Callable = MarketSnapshotRepository,
    ):
        # 延迟创建：选中一种来源，只初始化该来源。
        self.legacy_factory = legacy_factory
        # 外部只读来源仅由调用方显式传入，不从环境或文件读取。
        self.config_loader = config_loader
        self.customer_factory = customer_factory
        self.snapshot_factory = snapshot_factory

    def customer_adapter(self):
        config = self.config_loader() if self.config_loader is not None else None
        return self.customer_factory(config) if config is not None else None

    def read(
        self,
        asset_scope: str,
        source_mode: SourceMode,
        *,
        instrument_id: str | None = None,
        selector: str | None = None,
        dataset_kind: str | None = None,
        metric: str | None = None,
        contract: str | None = None,
        snapshot_key: str | None = None,
        limit: int = 60,
    ) -> SourceReadReply:
        """按请求指定的历史表、外部接口或固定快照读取行情，限制数量并核对来源标识。"""
        if not 2 <= limit <= 200:
            raise ValueError("读取条数须在2..200")
        if source_mode == "snapshot":
            if not snapshot_key or not re.fullmatch(r"[\w.-]{1,120}", snapshot_key):
                raise ValueError("snapshot来源须明确提供有效snapshot_key")
        elif snapshot_key is not None:
            raise ValueError("仅snapshot来源接受snapshot_key")
        context = resolve_instrument(
            asset_scope,
            source_mode,
            instrument_id=instrument_id,
            selector=selector,
            dataset_kind=dataset_kind,
            metric=metric,
            contract=contract,
        )
        require_feature("market_data", context.asset_scope)
        result = SourceReadReply(
            context=context,
            source_mode=source_mode,
            read_at=datetime.now(timezone.utc),
            snapshot_key=snapshot_key,
            state="partial",
            message="没有匹配的观测",
        )
        upstream_partial = False
        try:
            if source_mode == "legacy":
                return self._legacy(result, limit)
            if source_mode == "customer":
                try:
                    adapter = self.customer_adapter()
                except (ValueError, OSError):
                    result.state, result.message = "configuration_error", "客户数据配置校验失败"
                    return result
                if adapter is None:
                    result.state, result.message = "not_configured", "客户数据接口尚未配置"
                    return result
                reply = adapter.read(
                    cutoff=result.read_at,
                    asset_scope=context.asset_scope,
                    limit=limit,
                )
                result.state, result.message = reply.state, reply.message
                result.limitations.extend(reply.limitations)
                if reply.state not in {"available", "partial"}:
                    return result
                records = reply.records
                upstream_partial = reply.state == "partial"
                # 适配器按资产限量，过滤后为空不等于上游完整历史不存在。
                result.possibly_truncated = len(records) >= limit
                result.limitations.append("客户请求按资产限量后筛选标的，不能据此声明完整覆盖")
            else:
                snapshot = self.snapshot_factory().get(snapshot_key)
                if snapshot is None:
                    result.state, result.message = "not_found", "指定固定快照不存在"
                    return result
                result.snapshot_cutoff_at = snapshot.validation_cutoff_at
                if snapshot.validation_cutoff_at > result.read_at:
                    raise ValueError("快照截止点晚于读取时点")
                result.limitations.extend(snapshot.limitations)
                result.limitations.append("固定功能验收快照，非实时行情")
                records = snapshot.records
            return self._observations(
                result,
                records,
                limit,
                upstream_partial=upstream_partial,
            )
        except FeatureDisabledError:
            raise
        except (ValueError, OSError):
            result.state, result.message = "invalid_data", "所选来源数据校验失败"
        except Exception:
            result.state, result.message = "connection_error", "所选来源读取失败，请稍后重试"
        result.points = []
        return result

    def _legacy(self, result: SourceReadReply, limit: int) -> SourceReadReply:
        """将已有行情服务的快照映射到指定标的和指标，保留缺失或错误状态。"""
        ctx = result.context
        snapshot = self.legacy_factory().snapshot(
            ctx.asset_scope, selector=ctx.selector, limit=limit
        )
        if snapshot.quality.status == "error":
            result.state, result.message = "connection_error", "旧行情来源读取失败"
            return result
        instrument = next(
            (i for i in snapshot.instruments if i.instrument_id == ctx.instrument_id), None
        )
        if instrument is None:
            result.state, result.message = "not_found", "旧行情来源没有指定标的"
            return result
        if (
            instrument.metric != ctx.metric
            or instrument.unit != ctx.unit
            or any(p.unit != ctx.unit for p in instrument.series)
        ):
            result.state, result.message = "invalid_data", "旧行情指标或单位与规范标的不一致"
            return result
        result.upstream_record_count = result.matched_record_count = len(instrument.series)
        result.possibly_truncated = len(instrument.series) >= limit
        result.points = [
            SourcePoint(
                observed_at=p.observed_at,
                metric=ctx.metric,
                value=p.value,
                unit=p.unit,
                source=snapshot.source["code"],
                quality_status=snapshot.quality.status,
            )
            for p in instrument.series[:limit]
        ]
        result.state = (
            "available"
            if result.points
            and snapshot.quality.status == "fresh"
            and all(p.value is not None for p in result.points)
            and not result.possibly_truncated
            else "partial"
        )
        result.message = "旧行情读取完成"
        result.limitations.extend(snapshot.quality.warnings)
        result.limitations.append("旧行情未提供历史可获得时间或来源版本，不推定时点资格")
        return result

    def _observations(
        self,
        result: SourceReadReply,
        records: list[Observation],
        limit: int,
        *,
        upstream_partial: bool = False,
    ) -> SourceReadReply:
        """校验整批观测的质量和可见时间，再按标的与指标生成有序结果。"""
        # 边界再次核验，防止错误适配器或快照混入口径和截止点之外的数据。
        validate_batch_quality(records)
        if any(r.observed_at > result.read_at or r.available_at > result.read_at for r in records):
            raise ValueError("观测晚于本次读取时点")
        ctx = result.context
        metrics = {"open", "high", "low", "close"} if ctx.metric == "ohlc" else {ctx.metric}
        matched = [
            r
            for r in records
            if r.asset_scope == ctx.asset_scope
            and r.instrument_id == ctx.instrument_id
            and r.dataset_kind == ctx.dataset_kind
            and r.metric in metrics
            and (not ctx.requires_contract or r.contract == ctx.contract)
        ]
        result.upstream_record_count = len(records)
        result.matched_record_count = len(matched)
        result.possibly_truncated = result.possibly_truncated or len(matched) > limit
        result.points = [
            SourcePoint(
                observed_at=r.observed_at.isoformat(),
                metric=r.metric,
                value=r.value,
                unit=r.unit,
                source=r.source,
                source_version=r.source_version,
                available_at=r.available_at,
                retrieved_at=r.retrieved_at,
                quality_status=r.quality_status,
                contract=r.contract,
            )
            for r in matched[:limit]
        ]
        complete = bool(result.points) and all(
            p.value is not None and p.quality_status == "available" for p in result.points
        )
        result.state = (
            "available"
            if complete and not result.possibly_truncated and not upstream_partial
            else "partial"
        )
        result.message = "所选来源观测读取完成" if matched else "本次有界读取没有匹配的观测"
        if ctx.metric == "ohlc":
            result.state = "partial"
            result.limitations.append("仅返回原始OHLC观测，未组装或验证完整K线，留待B03")
        return result
