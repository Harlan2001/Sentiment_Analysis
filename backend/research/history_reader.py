"""B03 有界历史读取：保留观测时点证据，不推定全历史覆盖。"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Callable
from zoneinfo import ZoneInfo

from pydantic import Field
from pymysql.err import OperationalError

from backend.market_data.contracts import aware, validate_batch_quality
from backend.repositories.market_history_repository import MarketHistoryRepository
from backend.research.instrument_catalog import SourceMode, resolve_instrument
from backend.research.platform_readiness import FeatureDisabledError, require_feature
from backend.research.profiles import get_asset_profile
from backend.research.source_reader import SourcePoint, SourceReadReply, UnifiedSourceReader


class HistoryPoint(SourcePoint):
    observed_at_precision: str = "date"
    available_at_basis: str | None = None
    quality_issues: list[str] = Field(default_factory=list)


class HistoryReply(SourceReadReply):
    points: list[HistoryPoint] = Field(default_factory=list)
    start: date
    end: date
    as_of: datetime
    coverage: str = "unknown"
    point_in_time_verified: bool = False


class BoundedHistoryReader(UnifiedSourceReader):
    """复用B02来源工厂及策略；旧read接口保持不变。"""

    def __init__(self, *, history_factory: Callable = MarketHistoryRepository, **kwargs):
        super().__init__(**kwargs)
        self.history_factory = history_factory

    def read_window(
        self,
        asset_scope: str,
        source_mode: SourceMode,
        *,
        start: date,
        end: date,
        as_of: datetime | None = None,
        snapshot_key: str | None = None,
        **identity,
    ) -> HistoryReply:
        now = datetime.now(timezone.utc)
        if start > end or (end - start).days > 365:
            raise ValueError("日期区间须为1..366个自然日")
        cutoff = aware(as_of) if as_of is not None else now
        if cutoff > now:
            raise ValueError("as_of不能晚于当前时间")
        context = resolve_instrument(asset_scope, source_mode, **identity)
        zone = ZoneInfo(get_asset_profile(context.asset_scope).timezone)
        if end > cutoff.astimezone(zone).date():
            raise ValueError("end不能晚于as_of所在市场日期")
        if source_mode == "snapshot":
            if not snapshot_key or not re.fullmatch(r"[\w.-]{1,120}", snapshot_key):
                raise ValueError("snapshot来源须明确提供有效snapshot_key")
        elif snapshot_key is not None:
            raise ValueError("仅snapshot来源接受snapshot_key")
        require_feature("market_data", context.asset_scope)
        result = HistoryReply(
            context=context,
            source_mode=source_mode,
            snapshot_key=snapshot_key,
            read_at=now,
            start=start,
            end=end,
            as_of=cutoff,
            state="partial",
            message="没有合格的区间观测",
            limitations=["只读展示，不授予正式研究资格；不补日、不插值、不自动切换来源"],
        )
        try:
            if source_mode == "legacy":
                if as_of is not None:
                    result.limitations.append("旧行情缺少可获得时间和修订版本，不能验证历史as_of")
                    return result
                rows = self.history_factory().read_window(context, start, end)
                result.upstream_record_count = len(rows)
                result.possibly_truncated = len(rows) > 200
                result.coverage = "truncated" if result.possibly_truncated else "queried_window"
                sentinel_day = str(rows[200]["day"]) if result.possibly_truncated else None
                rows = rows[:200]
                if context.asset_scope == "cn_treasury_futures":
                    # 哨兵与最后一个样本日重合时，该日合约不完整，不能猜测主力。
                    rows = [r for r in rows if str(r["day"]) != sentinel_day]
                    # 与旧会员趋势保持每日持仓规模最大合约口径；不拼接价格。
                    chosen = {}
                    for row in rows:
                        key = str(row["day"])
                        total = (row["long_total"] or 0) + (row["short_total"] or 0)
                        current = chosen.get(key)
                        if current is None or (-total, row["contract"]) < current[0]:
                            chosen[key] = ((-total, row["contract"]), row)
                    rows = [r for _, r in chosen.values()]
                for row in rows:
                    value = row.get("value")
                    if context.asset_scope == "cn_treasury_futures":
                        value = (
                            row["long_total"] / row["short_total"]
                            if row["short_total"] and row["long_total"] is not None
                            else None
                        )
                    result.points.append(
                        HistoryPoint(
                            observed_at=str(row["day"]),
                            metric=context.metric,
                            value=float(value) if value is not None else None,
                            unit=context.unit,
                            source=get_asset_profile(context.asset_scope).source_code,
                            quality_status="legacy_unverified",
                            contract=row.get("contract"),
                        )
                    )
                result.limitations.append("旧行情无历史可获得时间/版本；仅提供当前库中的区间值")
            else:
                if source_mode == "customer":
                    try:
                        config = self.config_loader()
                        adapter = self.customer_factory(config) if config is not None else None
                    except (ValueError, OSError):
                        result.state, result.message = "configuration_error", "客户数据配置校验失败"
                        return result
                    if adapter is None:
                        result.state, result.message = "not_configured", "客户数据接口尚未配置"
                        return result
                    reply = adapter.read(cutoff=cutoff, asset_scope=context.asset_scope, limit=200)
                    result.state, result.message = reply.state, reply.message
                    if reply.state not in {"available", "partial"}:
                        return result
                    records = reply.records
                    if len(records) > 200:
                        raise ValueError("客户批次超限")
                    result.possibly_truncated = len(records) >= 200
                    result.limitations.extend(reply.limitations)
                    result.limitations.append(
                        "客户仅承诺单次200条；区间为本次样本筛选，未验证完整历史覆盖"
                    )
                else:
                    snapshot = self.snapshot_factory().get(snapshot_key)
                    if snapshot is None:
                        result.state, result.message = "not_found", "指定固定快照不存在"
                        return result
                    if snapshot.validation_cutoff_at > now:
                        raise ValueError("未来快照")
                    result.snapshot_cutoff_at = snapshot.validation_cutoff_at
                    records = snapshot.records
                    if len(records) > 200:
                        raise ValueError("快照批次超限")
                    result.limitations.extend(snapshot.limitations)
                    result.limitations.append("固定验收快照，非实时；覆盖仅针对该清单")
                    result.coverage = "snapshot_manifest"
                validate_batch_quality(records)
                result.upstream_record_count = len(records)
                metrics = (
                    {"open", "high", "low", "close"}
                    if context.metric == "ohlc"
                    else {context.metric}
                )
                for r in records:
                    day = (
                        r.observed_at.date()
                        if r.observed_at_precision == "date"
                        else r.observed_at.astimezone(zone).date()
                    )
                    if (
                        r.asset_scope != context.asset_scope
                        or r.instrument_id != context.instrument_id
                        or r.dataset_kind != context.dataset_kind
                        or r.metric not in metrics
                        or context.requires_contract
                        and r.contract != context.contract
                        or not start <= day <= end
                        or r.observed_at > cutoff
                        or r.available_at > cutoff
                    ):
                        continue
                    result.points.append(
                        HistoryPoint(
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
                            observed_at_precision=r.observed_at_precision,
                            available_at_basis=r.available_at_basis,
                            quality_issues=list(r.quality_issues),
                        )
                    )
            result.matched_record_count = len(result.points)
            result.state = "partial"  # 图表服务进一步校验，不把样本读取当作完整历史。
            result.message = "有界历史样本读取完成"
            result.point_in_time_verified = bool(result.points) and all(
                p.available_at is not None
                and p.source_version
                and p.available_at_basis in {"source_published_at", "client_recorded_at"}
                and p.quality_status == "available"
                for p in result.points
            )
        except FeatureDisabledError:
            raise
        except (TimeoutError, OperationalError) as exc:
            timed_out = isinstance(exc, TimeoutError) or exc.args and exc.args[0] == 3024
            result.state = "timeout" if timed_out else "connection_error"
            result.message = "所选来源历史读取超时或连接失败"
            result.points = []
        except (ValueError, OSError, TypeError):
            result.state, result.message = "invalid_data", "所选来源历史数据校验失败"
            result.points = []
        except Exception:
            result.state, result.message = "connection_error", "所选来源历史读取失败"
            result.points = []
        return result
