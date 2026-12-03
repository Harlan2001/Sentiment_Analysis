"""四资产官方市场数据统一同步入口。

供服务器 Cron 或人工补跑调用；各资产独立执行，一个来源失败不会跳过其他来源。
所有写入沿用现有表的唯一键和幂等 upsert/insert-ignore 语义。
"""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from backend.common.database import DatabaseConfig, init_database
from backend.common.yield_db import import_yield_data_from_excel
from backend.config.config import BOND_XLSX, MYSQL_CONFIG
from backend.repositories.credit_curve_repository import CreditCurveRepository
from backend.repositories.futures_position_repository import FuturesPositionRepository
from backend.repositories.market_observation_repository import MarketObservationRepository
from backend.repositories.treasury_yield_repository import TreasuryYieldRepository
from backend.tools.bond_downloader import download_history_excel
from backend.tools.credit_curve_source import fetch_credit_curve
from backend.tools.futures_source import FuturesSourceError, fetch_positions
from backend.tools.treasury_source import TreasurySourceError, fetch_treasury_yields

logger = logging.getLogger(__name__)

ASSET_SCOPES: tuple[str, ...] = (
    "cn_gov_bond",
    "credit_bond",
    "cn_treasury_futures",
    "us_treasury",
)


@dataclass
class AssetSyncResult:
    asset_scope: str
    status: str
    started_at: str
    finished_at: str
    observed_at: str | None = None
    fetched: int = 0
    inserted: int = 0
    updated: int = 0
    message: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


def _iso(value: Any) -> str | None:
    return str(value) if value is not None else None


def sync_cn_gov_bond(as_of: date, history_days: int, _: int) -> dict[str, Any]:
    start = as_of - timedelta(days=history_days - 1)
    path = download_history_excel(
        start.strftime("%Y-%m-%d"),
        as_of.strftime("%Y-%m-%d"),
        gjqx="0",
        output_path=BOND_XLSX,
    )
    if not path:
        raise RuntimeError("中债国债曲线下载未生成文件")
    stats = import_yield_data_from_excel(Path(path))
    return {
        "observed_at": _iso(MarketObservationRepository.from_environment().latest_date()),
        "fetched": stats["parsed"],
        "inserted": stats["inserted"],
        "details": {"downloaded_file": Path(path).name},
    }


def sync_credit_bond(as_of: date, history_days: int, _: int) -> dict[str, Any]:
    records = fetch_credit_curve(history_days, end_date=as_of)
    if not records:
        raise RuntimeError("中债信用曲线未解析出有效记录")
    repository = CreditCurveRepository.from_environment()
    stats = repository.upsert_many(records)
    return {
        "observed_at": _iso(repository.latest_date()),
        "fetched": len(records),
        **stats,
    }


def sync_cn_treasury_futures(as_of: date, _: int, lookback_days: int) -> dict[str, Any]:
    repository = FuturesPositionRepository.from_environment()
    attempts: list[str] = []
    for offset in range(lookback_days + 1):
        target = as_of - timedelta(days=offset)
        if target.weekday() >= 5:
            continue
        try:
            records = fetch_positions(target)
        except FuturesSourceError as exc:
            attempts.append(f"{target}: {exc}")
            continue
        stats = repository.upsert_many(records)
        return {
            "observed_at": target.isoformat(),
            "fetched": len(records),
            **stats,
            "details": {"lookback_offset_days": offset},
        }
    detail = attempts[-1] if attempts else "回看窗口内没有工作日"
    raise FuturesSourceError(f"最近 {lookback_days + 1} 个自然日均无可用期货持仓文件；{detail}")


def sync_us_treasury(as_of: date, _: int, __: int) -> dict[str, Any]:
    years = [as_of.year]
    if as_of.month == 1:
        years.append(as_of.year - 1)
    records: list[dict[str, Any]] = []
    errors: list[str] = []
    for year in years:
        try:
            records.extend(fetch_treasury_yields(year))
        except TreasurySourceError as exc:
            errors.append(f"{year}: {exc}")
    if not records:
        raise TreasurySourceError("；".join(errors) or "美国财政部未返回有效记录")
    repository = TreasuryYieldRepository.from_environment()
    stats = repository.upsert_many(records)
    return {
        "observed_at": _iso(repository.latest_date()),
        "fetched": len(records),
        **stats,
        "details": {"years": years, "warnings": errors},
    }


SyncHandler = Callable[[date, int, int], dict[str, Any]]
SYNC_HANDLERS: dict[str, SyncHandler] = {
    "cn_gov_bond": sync_cn_gov_bond,
    "credit_bond": sync_credit_bond,
    "cn_treasury_futures": sync_cn_treasury_futures,
    "us_treasury": sync_us_treasury,
}


def normalize_assets(values: Iterable[str]) -> list[str]:
    assets: list[str] = []
    for value in values:
        for item in value.split(","):
            scope = item.strip()
            if not scope:
                continue
            if scope not in SYNC_HANDLERS:
                raise ValueError(f"未知资产 {scope}；可选值：{','.join(ASSET_SCOPES)}")
            if scope not in assets:
                assets.append(scope)
    if not assets:
        raise ValueError("至少需要选择一个资产")
    return assets


def run_market_sync(
    assets: Iterable[str],
    *,
    as_of: date,
    history_days: int = 365,
    futures_lookback_days: int = 7,
    handlers: dict[str, SyncHandler] | None = None,
) -> list[AssetSyncResult]:
    selected = normalize_assets(assets)
    active_handlers = handlers or SYNC_HANDLERS
    results: list[AssetSyncResult] = []
    for scope in selected:
        started = datetime.now(timezone.utc)
        try:
            payload = active_handlers[scope](as_of, history_days, futures_lookback_days)
            result = AssetSyncResult(
                asset_scope=scope,
                status="success",
                started_at=started.isoformat(),
                finished_at=datetime.now(timezone.utc).isoformat(),
                observed_at=payload.get("observed_at"),
                fetched=int(payload.get("fetched", 0)),
                inserted=int(payload.get("inserted", 0)),
                updated=int(payload.get("updated", 0)),
                details=payload.get("details", {}),
            )
            logger.info("市场数据同步成功: %s %s", scope, result)
        except Exception as exc:
            result = AssetSyncResult(
                asset_scope=scope,
                status="failed",
                started_at=started.isoformat(),
                finished_at=datetime.now(timezone.utc).isoformat(),
                message=f"{type(exc).__name__}: {exc}",
            )
            logger.exception("市场数据同步失败: %s", scope)
        results.append(result)
    return results


def build_parser() -> argparse.ArgumentParser:
    def bounded_int(minimum: int, maximum: int) -> Callable[[str], int]:
        def parse(value: str) -> int:
            number = int(value)
            if not minimum <= number <= maximum:
                raise argparse.ArgumentTypeError(f"必须在 {minimum} 到 {maximum} 之间")
            return number

        return parse

    parser = argparse.ArgumentParser(description="从官方来源同步四资产市场数据")
    parser.add_argument(
        "--assets",
        default=",".join(ASSET_SCOPES),
        help="逗号分隔的资产scope；缺省同步全部资产",
    )
    parser.add_argument("--as-of", help="同步截止日期 YYYY-MM-DD；缺省为运行日")
    parser.add_argument("--history-days", type=bounded_int(30, 365), default=365)
    parser.add_argument("--futures-lookback-days", type=bounded_int(0, 30), default=7)
    return parser


def main(argv: list[str] | None = None) -> int:
    from backend.common.logging_config import setup_logging

    setup_logging()
    args = build_parser().parse_args(argv)
    try:
        as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
        assets = normalize_assets([args.assets])
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    init_database(DatabaseConfig(**MYSQL_CONFIG))
    results = run_market_sync(
        assets,
        as_of=as_of,
        history_days=args.history_days,
        futures_lookback_days=args.futures_lookback_days,
    )
    summary = {
        "as_of": as_of.isoformat(),
        "status": "success" if all(item.status == "success" for item in results) else "partial_failure",
        "results": [asdict(item) for item in results],
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
