"""规定四资产新闻分析的发布时间下限和入选条件。"""

from datetime import datetime

from backend.common.datetime_util import local_datetime

NEWS_START = datetime(2026, 11, 22)


def news_eligible(news: dict) -> bool:
    """发布时间缺失或早于四资产分析起点的新闻不进入队列。"""
    published = news.get("pub_time")
    return bool(published and local_datetime(published) >= NEWS_START)
