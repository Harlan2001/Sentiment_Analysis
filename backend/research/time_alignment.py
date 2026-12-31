"""根据交易时区与市场日历，将事件时间对齐到有效观测窗口。"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from backend.research.profiles import get_asset_profile

CALENDAR_RULE_VERSION = "p4-actual-observation-availability-v1"
WINDOW_OFFSETS = {"T": 0, "T+1": 1, "T+5": 5, "T+20": 20}


class AlignedWindow(BaseModel):
    label: str
    observation_at: str | None = None
    status: str


class EventAlignment(BaseModel):
    asset_scope: str
    event_available_at: str
    event_local_at: str
    timezone: str
    calendar: str
    rule_version: str = CALENDAR_RULE_VERSION
    precision: str
    status: str
    windows: list[AlignedWindow] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


def asset_local_time(value: datetime, asset_scope: str) -> datetime:
    """转为资产当地时间；拒绝无时区时间，避免暗中猜测 UTC/北京时间。"""

    if value.tzinfo is None:
        raise ValueError("available_at 必须包含时区")
    profile = get_asset_profile(asset_scope)
    return value.astimezone(ZoneInfo(profile.timezone))


def align_event_windows(
    event_available_at: datetime,
    observation_available_at: list[datetime],
    asset_scope: str,
    *,
    precision: str = "datetime",
) -> EventAlignment:
    """按真实 ``available_at`` 选择 T/T+N，不以自然日替代交易日。

    观测列表本身就是有效观察日序列，因此周末、节假日和中美不同日历不会被
    人工补齐。T 是事件信息可用后第一个已经可获得的观测，绝不回看更早观测。
    """

    profile = get_asset_profile(asset_scope)
    local_event = asset_local_time(event_available_at, profile.asset_scope)
    normalized: list[datetime] = []
    for item in observation_available_at:
        if item.tzinfo is None:
            raise ValueError("observation available_at 必须包含时区")
        normalized.append(item.astimezone(ZoneInfo("UTC")))
    normalized = sorted(set(normalized))
    event_utc = event_available_at.astimezone(ZoneInfo("UTC"))
    eligible = [item for item in normalized if item >= event_utc]
    windows = [
        AlignedWindow(
            label=label,
            observation_at=eligible[offset].isoformat() if len(eligible) > offset else None,
            status="available" if len(eligible) > offset else "insufficient_data",
        )
        for label, offset in WINDOW_OFFSETS.items()
    ]
    complete = all(item.status == "available" for item in windows)
    return EventAlignment(
        asset_scope=profile.asset_scope,
        event_available_at=event_available_at.isoformat(),
        event_local_at=local_event.isoformat(),
        timezone=profile.timezone,
        calendar=profile.calendar,
        precision=precision,
        status="available" if complete else "partial",
        windows=windows,
        limitations=["日频结果不代表盘中即时反应"],
    )


def align_daily_dates_conservatively(
    event_available_at: datetime,
    observation_dates: list[date],
    asset_scope: str,
) -> EventAlignment:
    """旧表只有日期时的保守降级：从事件当地日期后的首个真实观测日起算。"""

    profile = get_asset_profile(asset_scope)
    local_event = asset_local_time(event_available_at, profile.asset_scope)
    eligible_dates = sorted({item for item in observation_dates if item > local_event.date()})
    windows = [
        AlignedWindow(
            label=label,
            observation_at=eligible_dates[offset].isoformat() if len(eligible_dates) > offset else None,
            status="available" if len(eligible_dates) > offset else "insufficient_data",
        )
        for label, offset in WINDOW_OFFSETS.items()
    ]
    return EventAlignment(
        asset_scope=profile.asset_scope,
        event_available_at=event_available_at.isoformat(),
        event_local_at=local_event.isoformat(),
        timezone=profile.timezone,
        calendar=profile.calendar,
        precision="date_only_market_observation",
        status="exploratory" if windows[0].status == "available" else "insufficient_data",
        windows=windows,
        limitations=[
            "旧行情只有观测日期而没有 published_at/available_at，采用下一有效观测日的保守规则",
            "结果仅可用于案例或探索性研究，不代表盘中即时反应",
        ],
    )
