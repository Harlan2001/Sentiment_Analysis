"""B06离线样例输入：不监听端口，所有外部读取均用标记清楚的合成样本。"""

from __future__ import annotations

import ast
import os
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

import jwt
from fastapi import HTTPException
from fastapi.responses import JSONResponse

from backend.auth import dependencies as auth
from backend.market_data.adapters import CustomerConfig
from backend.market_data.contracts import MATRIX, DataReply, Observation, ValidationSnapshot
from backend.portfolio.p6_contracts import PortfolioPositionsContract
from backend.repositories.base import BaseRepository
from backend.repositories.market_history_repository import MarketHistoryRepository
from backend.repositories.market_snapshot_repository import MarketSnapshotRepository
from backend.repositories.research_forecast_repository import ResearchForecastRepository
from backend.research.forecast.service import ForecastEngineeringService
from backend.research.market_service import MarketDataService
from backend.research.platform_readiness import (
    ASSET_FLAGS,
    FEATURE_FLAGS,
    feature_decision,
    operational_rejection,
    route_feature,
)
from backend.research.source_reader import UnifiedSourceReader
from backend.routers import (
    forecast,
    market_data,
    portfolio_research,
    research_events,
    research_factors,
    research_market,
    source_research,
)

FIXTURE_CLOCK = "2026-12-21T08:00:00Z"
AS_OF = "2026-12-20T23:00:00+08:00"
START, END = "2026-12-17", "2026-12-18"
SNAPSHOT_KEY = "b06-synthetic-only"
ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def temporary_flags(updates):
    """只还原本轮开关，不clear整个进程环境（Windows会丢失空值变量）。"""
    original = {key: os.environ.get(key) for key in updates}
    try:
        for key, value in updates.items():
            os.environ[key] = value
        yield
    finally:
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


@dataclass
class FixtureState:
    mode: str = "normal"
    customer_state: str = "available"
    identity: str = "user"
    snapshot_reads: int = 0
    customer_reads: int = 0


def synthetic_snapshot(mode="normal"):
    records = []
    for scope, instruments in MATRIX.items():
        for instrument in instruments:
            future = scope == "cn_treasury_futures"
            zone = ZoneInfo("America/New_York" if scope == "us_treasury" else "Asia/Shanghai")
            for i in range(2):
                stamp = datetime(2026, 12, 17 + i, 16, tzinfo=zone)
                values = (
                    {"open": 100 + i, "high": 102 + i, "low": 99 + i, "close": 101 + i}
                    if future
                    else {"yield": 2 + i / 10}
                )
                if instrument == "CN_GB_10Y" and mode == "zero":
                    values = {"yield": 0}
                for metric, value in values.items():
                    if future and instrument == "FUT_T" and metric == "open":
                        if mode == "incomplete" or mode == "gap" and i == 0:
                            continue
                    records.append(
                        Observation(
                            asset_scope=scope,
                            instrument_id=instrument,
                            dataset_kind="futures_price" if future else "curve_yield",
                            metric=metric,
                            value=value,
                            unit="price_per_100_face" if future else "percent",
                            contract=instrument.removeprefix("FUT_") + "2703" if future else None,
                            observed_at=stamp,
                            available_at=stamp + timedelta(minutes=30),
                            retrieved_at=stamp + timedelta(hours=1),
                            observed_at_precision="datetime",
                            available_at_basis="source_published_at",
                            source="labelled-b06-synthetic",
                            source_version="b06-v2"
                            if mode == "revised"
                            else "b06-other-version"
                            if mode == "mixed_version" and future and metric == "open"
                            else "b06-v1",
                            quality_status="available",
                            rating="AAA" if scope == "credit_bond" else None,
                            curve_type="medium_term_note" if scope == "credit_bond" else None,
                        )
                    )
    return ValidationSnapshot(
        snapshot_key=SNAPSHOT_KEY,
        validation_cutoff_at=AS_OF,
        observation_anchor_date=END,
        records=records,
        limitations=["B06合成联调样本，全部数值为示意，不代表真实行情或正式资格"],
    )


def synthetic_portfolio():
    return PortfolioPositionsContract.model_validate(
        {
            "portfolio": {
                "id": "b06-owned-portfolio",
                "mode": "simulated_position",
                "name": "B06合成组合",
                "as_of": AS_OF,
                "version": 1,
            },
            "positions": [
                {
                    "id": "b06-position",
                    "asset_scope": "china_government_bond",
                    "instrument_id": "CN_GB_10Y",
                    "position_direction": "long",
                    "original_currency": "CNY",
                    "face_value": 1000000,
                }
            ],
        }
    )


class LegacyRows:
    """仅提供旧市场服务所需的原始行，不重写其业务计算。"""

    def get_cn_yield_series(self, terms, limit):
        return {
            term: [{"date": START, "value": 2.0}, {"date": END, "value": 2.1}][:limit]
            for term in terms
        }

    def get_market_series(self, term, limit):
        return [
            {
                "date": day,
                "credit": 3 + i / 10,
                "gov": 2 + i / 10,
                "spread_bp": 100,
                "us": 4 + i / 10,
                "cn": 2 + i / 10,
            }
            for i, day in enumerate([START, END])
        ][:limit]

    def get_term_structure(self):
        return []

    def get_curve(self):
        return []

    def latest_trade_date(self):
        return END

    def list_contracts(self, day):
        return []

    def get_variety_comparison(self, day):
        return []

    def get_ratio_trend(self, variety, limit):
        return [
            {
                "date": day,
                "ratio": 1 + i / 10,
                "long_total": 100 + i * 10,
                "short_total": 100,
                "contract": variety + "2703",
            }
            for i, day in enumerate([START, END])
        ][:limit]


def legacy_service():
    rows = LegacyRows()
    return MarketDataService(
        market_repository=rows,
        credit_repository=rows,
        futures_repository=rows,
        treasury_repository=rows,
    )


def install_runtime_middleware(app):
    """挂载应用实际函数，避开全应用启动时的数据库/ML初始化。"""
    path = ROOT / "backend/app.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    function = next(
        n
        for n in tree.body
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "p8_operational_kill_switches"
    )
    function.decorator_list = []
    namespace = {
        "Request": object,
        "JSONResponse": JSONResponse,
        "route_feature": route_feature,
        "feature_decision": feature_decision,
        "operational_rejection": operational_rejection,
    }
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec"), namespace)
    app.middleware("http")(namespace[function.name])


@contextmanager
def isolated_sources(state):
    """所有patch仅在离线生成期间生效；未选来源或遗漏mock会立即失败。"""

    class Snapshot:
        def get(self, key):
            state.snapshot_reads += 1
            if state.mode == "snapshot_missing":
                return None
            return synthetic_snapshot(state.mode)

    class Customer:
        config = CustomerConfig(
            url="https://fixture.invalid/market", source="labelled-b06-synthetic", auth_mode="none"
        )

        def read(self, *, cutoff, asset_scope=None, limit=64):
            state.customer_reads += 1
            if state.customer_state != "available":
                return DataReply(
                    state=state.customer_state, message="合成客户读取状态，未访问外部端点"
                )
            records = [
                r
                for r in synthetic_snapshot(state.mode).records
                if asset_scope is None or r.asset_scope == asset_scope
            ][:limit]
            return DataReply(state="available", message="合成客户观测", records=records)

    class Portfolio:
        def get_contract(self, username, portfolio_id):
            if username != "b06-user" or portfolio_id != "b06-owned-portfolio":
                raise HTTPException(404, "组合不存在或不可访问")
            return synthetic_portfolio().model_dump(mode="json")

        def save_risk_run(self, username, portfolio_id, response, snapshot_id):
            self.get_contract(username, portfolio_id)
            return "b06-mock-risk-run-not-persisted"

        def list_versions(self, username, portfolio_id):
            self.get_contract(username, portfolio_id)
            return []

        def list_run_history(self, username, portfolio_id):
            self.get_contract(username, portfolio_id)
            return []

        def load_risk_run_results(self, username, portfolio_id, run_id):
            self.get_contract(username, portfolio_id)
            raise HTTPException(404, "合成场景：尚无已保存风险结果")

    class MissingStudyReceipt:
        def run(self, plan, *, execute):
            assert execute is False
            assert all(not c.valuation_time_verified for c in plan.calendars.values())
            raise ValueError("B06场景注入：无服务端P3审核凭证")

    def no_p4_receipt(self, plan, *, execute):
        assert execute is False
        raise ValueError("B06场景注入：无已发布且当前有效的P4凭证")

    def config_loader():
        return None if state.customer_state == "not_configured" else Customer.config

    original_init = UnifiedSourceReader.__init__

    def init_reader(self, **kwargs):
        kwargs.setdefault("legacy_factory", legacy_service)
        kwargs.setdefault("config_loader", config_loader)
        kwargs.setdefault("customer_factory", lambda _: Customer())
        kwargs.setdefault("snapshot_factory", Snapshot)
        original_init(self, **kwargs)

    def history_rows(self, context, start, end):
        return [
            {
                "day": day,
                "value": 100 if context.asset_scope == "credit_bond" else 2 + i / 10,
                "contract": context.selector + "2703",
                "long_total": 100 + i * 10,
                "short_total": 100,
            }
            for i, day in enumerate([START, END])
            if start.isoformat() <= day <= end.isoformat()
        ]

    def current_customer():
        if state.customer_state == "not_configured":
            return None, DataReply(state="not_configured", message="合成未配置状态")
        return Customer(), None

    def verify(token):
        if token != "b06-mock-identity-only":
            raise jwt.InvalidTokenError("synthetic invalid identity")
        return {"sub": "b06-user"}

    def identity(username):
        return {
            "is_active": state.identity != "inactive",
            "is_admin": state.identity == "admin",
            "role": "admin" if state.identity == "admin" else "user",
        }

    flags = {name: "true" for name, _ in ASSET_FLAGS.values()}
    flags.update(
        {
            name: "false" if key in {"external_llm", "dream_strategy_execution"} else "true"
            for key, (name, _) in FEATURE_FLAGS.items()
        }
    )
    with ExitStack() as stack:
        stack.enter_context(temporary_flags({"MARKET_VALIDATION_SNAPSHOT_KEY": SNAPSHOT_KEY}))
        stack.enter_context(temporary_flags(flags))
        stack.enter_context(
            patch.object(
                BaseRepository, "_connection", side_effect=AssertionError("B06禁止真实数据库连接")
            )
        )
        stack.enter_context(
            patch("socket.socket.connect", side_effect=AssertionError("B06禁止真实网络连接"))
        )
        stack.enter_context(patch.object(UnifiedSourceReader, "__init__", init_reader))
        stack.enter_context(
            patch.object(MarketSnapshotRepository, "get", lambda self, key: Snapshot().get(key))
        )
        stack.enter_context(patch.object(MarketHistoryRepository, "read_window", history_rows))
        stack.enter_context(patch.object(market_data, "_customer", current_customer))
        stack.enter_context(patch.object(research_market, "_service", legacy_service))
        stack.enter_context(
            patch.object(
                forecast,
                "_engineering_service",
                lambda: ForecastEngineeringService(market_service=legacy_service()),
            )
        )
        stack.enter_context(patch.object(portfolio_research, "_repository", Portfolio))
        stack.enter_context(
            patch.object(
                ResearchForecastRepository, "list_runs", lambda self, **kwargs: ([], False)
            )
        )
        stack.enter_context(
            patch.object(
                research_events,
                "_repository",
                lambda: SimpleNamespace(
                    get_event_detail=lambda *args, **kwargs: None,
                    get_evidence=lambda *args: None,
                ),
            )
        )
        stack.enter_context(
            patch.object(
                research_factors,
                "_repository",
                lambda: SimpleNamespace(
                    list_factors=lambda **kwargs: [],
                    get_factor=lambda *args: None,
                ),
            )
        )
        stack.enter_context(
            patch.object(
                source_research,
                "_study_repository",
                lambda data, factor_id=None: MissingStudyReceipt(),
            )
        )
        stack.enter_context(
            patch.object(source_research.SourceForecastAdmissionRepository, "run", no_p4_receipt)
        )
        stack.enter_context(patch.object(auth, "AUTH_ENABLED", True))
        stack.enter_context(patch.object(auth, "INTERNAL_TOKEN", None))
        stack.enter_context(patch.object(auth, "verify_jwt_token", verify))
        stack.enter_context(patch.object(auth, "_load_current_identity", identity))
        yield
