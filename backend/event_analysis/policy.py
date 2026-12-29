"""Shared publication boundary for automatic and single-news P2 analysis."""

from datetime import datetime
from zoneinfo import ZoneInfo

NEWS_START = datetime(2026, 11, 22)
CHINA = ZoneInfo("Asia/Shanghai")


def local_datetime(value: str | datetime) -> datetime:
    parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(CHINA).replace(tzinfo=None)
    return parsed


def news_eligible(news: dict) -> bool:
    published = news.get("pub_time")
    return bool(published and local_datetime(published) >= NEWS_START)


def local_now() -> datetime:
    return datetime.now(CHINA).replace(tzinfo=None)
