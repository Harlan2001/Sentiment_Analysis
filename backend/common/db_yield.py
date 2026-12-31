"""批量导入国债收益率，查询单一期限、新闻前后窗口和报告所需的市场摘要。"""

import logging
import re
from datetime import date, timedelta
from pathlib import Path
from statistics import pstdev
from typing import Literal

from backend.common.database import build_in_placeholders, execute_batch, execute_query
from backend.config.config import BOND_XLSX, PERIOD_MAP

logger = logging.getLogger(__name__)


def read_yield_rows(
    excel_path: Path,
    periods: dict[str, str],
    *,
    errors: Literal["raise", "coerce"] = "raise",
) -> list[tuple[str, str, float]]:
    """按完整期限识别中债表头，逐行展开有效观测，避免将十五年误读成五年。

    国债导入遇到非法数值时报错，信用债沿用跳过无效单元格的处理方式。
    """
    import pandas as pd

    frame = pd.read_excel(excel_path)
    if frame.empty:
        return []
    aliases = {**periods, **{code: code for code in periods.values()}}
    columns = {}
    for index, header in enumerate(frame.columns[1:], start=1):
        for token in re.findall(r"\d+(?:年|月|[YM])", str(header).upper()):
            if token in aliases:
                columns[index] = aliases[token]
                break
    if not columns:
        return []
    dates = pd.to_datetime(frame.iloc[:, 0], errors=errors).dt.strftime("%Y-%m-%d")
    rates = frame.iloc[:, list(columns)].apply(pd.to_numeric, errors=errors)
    return [
        (day, code, float(value))
        for day, row in zip(dates, rates.itertuples(index=False, name=None), strict=True)
        if pd.notna(day)
        for code, value in zip(columns.values(), row, strict=True)
        if pd.notna(value)
    ]


def import_yield_data_from_excel(excel_path: Path = BOND_XLSX) -> dict[str, int]:
    """增量写入国债收益率，日期和期限相同的记录由数据库跳过。"""
    rows = read_yield_rows(excel_path, PERIOD_MAP)
    if not rows:
        return {"parsed": 0, "inserted": 0}
    inserted = execute_batch(
        "INSERT IGNORE INTO yield_data (date, period, value) VALUES (%s, %s, %s)", rows
    )
    logger.info("收益率导入完成，已解析 %d 条，新增 %d 条", len(rows), inserted)
    return {"parsed": len(rows), "inserted": inserted}


def get_yield_series_by_period(start_date: str, end_date: str, period: str) -> list[dict]:
    """按日期升序查询一个期限的收益率，起止日均包含在结果中。"""
    rows = execute_query(
        """SELECT date, value FROM yield_data
            WHERE date BETWEEN %s AND %s AND period = %s ORDER BY date""",
        (start_date, end_date, PERIOD_MAP.get(period, period)),
    )
    return [{"date": day, "value": float(value)} for day, value in rows]


def get_news_yield_window(news_id: int, period: str, before: int, after: int) -> dict | None:
    """以新闻发布日期为中心查询收益率，非交易日沿用窗口内最早观测作为变化基准。"""
    rows = execute_query(
        """SELECT DATE(n.pub_time), y.date, y.value
             FROM news n JOIN yield_data y
               ON y.date BETWEEN DATE_SUB(DATE(n.pub_time), INTERVAL %s DAY)
                              AND DATE_ADD(DATE(n.pub_time), INTERVAL %s DAY)
            WHERE n.id = %s AND y.period = %s ORDER BY y.date""",
        (before, after, news_id, PERIOD_MAP.get(period, period)),
    )
    if not rows:
        return None
    published = rows[0][0]
    data = [{"date": day, "value": float(value)} for _, day, value in rows]
    base = next((item["value"] for item in data if item["date"] == published), data[0]["value"])
    # 基准为零时无法定义相对变化率，仍返回原始序列。
    changes = (
        [
            {"date": item["date"], "change": round((item["value"] - base) / base * 100, 4)}
            for item in data
        ]
        if base
        else []
    )
    return {
        "news_id": news_id,
        "period": period,
        "publish_date": published,
        "data": data,
        "relative_changes": changes,
        "window_before": before,
        "window_after": after,
        "window_start": (published - timedelta(days=before)).isoformat(),
        "window_end": (published + timedelta(days=after)).isoformat(),
    }


def get_yield_data_and_market_summary(
    end_date: str,
    lookback_days: int = 30,
    summary_days: int = 5,
    periods: list[str] | None = None,
) -> dict:
    """一次读取报告回看期内的数据，仅用较短的摘要窗口计算涨跌和总体标准差。"""
    if periods is None:
        periods = ["10年", "5年", "2年", "1年"]
    if not periods:
        return {"yield_data": {}, "market_summary": {}}

    labels = {PERIOD_MAP.get(period, period): period for period in periods}
    end = date.fromisoformat(end_date)
    summary_start = end - timedelta(days=summary_days)
    rows = execute_query(
        f"""SELECT period, date, value FROM yield_data
             WHERE date BETWEEN %s AND %s AND period IN ({build_in_placeholders(labels)})
             ORDER BY period, date""",
        (end - timedelta(days=lookback_days), end, *labels),
    )
    series = {}
    recent = {period: [] for period in periods}
    for code, day, value in rows:
        label = labels[code]
        rate = float(value)
        series.setdefault(label, []).append({"date": day, "value": rate})
        if day >= summary_start:
            recent[label].append(rate)

    summary = {}
    for period, values in recent.items():
        if len(values) < 2:
            continue
        first, latest = values[0], values[-1]
        change = latest - first
        summary[period] = {
            "latest": round(latest, 4),
            "change": round(change, 4),
            "change_pct": round(change / first * 100, 2) if first else 0,
            "volatility": round(pstdev(values), 4),
            "trend": "上行" if change > 0 else "下行" if change < 0 else "平稳",
        }
    return {"yield_data": series, "market_summary": summary}
