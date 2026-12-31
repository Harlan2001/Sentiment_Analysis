"""下载和解析中债中短期票据收益率曲线。该来源仅返回整体曲线，不区分信用评级。"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from backend.common.db_yield import read_yield_rows
from backend.config.config import DATA_DIR
from backend.tools.bond_downloader import MAX_WINDOW_DAYS, download_history_excel

# 中短期票据包含十五年和二十年两个国债表中未登记的期限。
_TERM_MAP = {f"{years}年": f"{years}Y" for years in (1, 2, 3, 5, 7, 10, 15, 20, 30)}


class CreditCurveError(RuntimeError):
    """取数失败（网络异常 / 接口改版 / 非交易日无数据）。"""


def parse_credit_curve(excel_path: Path) -> list[dict[str, Any]]:
    """读取信用债期限列，按行情表精度保留四位小数。"""
    try:
        rows = read_yield_rows(excel_path, _TERM_MAP, errors="coerce")
    except Exception as exc:
        raise CreditCurveError(f"Excel 解析失败: {exc}") from exc
    return [
        {"trade_date": day, "term": term, "value": round(value, 4)} for day, term, value in rows
    ]


def fetch_credit_curve(days: int = 365, end_date: date | None = None) -> list[dict[str, Any]]:
    """下载并解析最近 N 天的信用债曲线（N 不超过 365）。"""
    try:
        path = download_history_excel(
            end_date or date.today(),
            min(days, MAX_WINDOW_DAYS),
            DATA_DIR / "CreditBonds.xlsx",
            name_type="2",
        )
    except (OSError, ValueError) as exc:
        raise CreditCurveError(f"信用债曲线下载失败: {exc}") from exc
    return parse_credit_curve(path)
