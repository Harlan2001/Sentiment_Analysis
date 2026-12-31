"""统一接口日期格式、上海本地时间和研究数据的 UTC 比较规则。"""

from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")


def fmt_dt(value, fmt: str = "%Y-%m-%d") -> str | None:
    """看板日期为空时返回空值，已格式化的文本保持原样。"""
    return safe_fmt_dt(value, fmt) if value else None


def fmt_dt2(value) -> str | None:
    """仅将数据库时间对象格式化到秒，缺失或未解析的时间返回空值。"""
    return value.strftime("%Y-%m-%d %H:%M:%S") if isinstance(value, (date, time)) else None


def safe_fmt_dt(value, fmt: str = "%Y-%m-%d") -> str:
    """格式化行情日期，保留非日期输入原有的字符串表示。"""
    return value.strftime(fmt) if isinstance(value, (date, time)) else str(value)


def to_iso(value) -> str | None:
    """保留空值与原有时区，将数据库日期或时间转换为 ISO 文本。"""
    if value is None:
        return None
    return value.isoformat() if isinstance(value, (date, time)) else str(value)


def as_utc(value: datetime) -> datetime:
    """研究仓储按 UTC 保存无时区时间。已有时区的时间需换算到同一时刻。"""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def local_datetime(value: str | datetime) -> datetime:
    """将带时区的输入换算为上海时间，无时区输入按数据库中的上海本地时间处理。"""
    parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
    if parsed.tzinfo is None:
        return parsed
    return parsed.astimezone(SHANGHAI).replace(tzinfo=None)


def local_now() -> datetime:
    """按新闻表的存储约定返回不带时区标记的上海当前时间。"""
    return datetime.now(SHANGHAI).replace(tzinfo=None)
