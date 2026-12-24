"""从真实路由导出B06限定OpenAPI和离线HTTP样例；不会启动业务应用。"""

from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import importlib.metadata
import json
import subprocess
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "docs/多资产投研/B06"


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def build_contract_app():
    from fastapi import FastAPI

    from backend.routers import (
        forecast,
        market_data,
        portfolio_research,
        research_events,
        research_factors,
        research_market,
        strategy_research,
    )

    app = FastAPI(title="Multi-asset API — scoped route export", version="B06")
    # 对应backend/app.py中相关路由的相对注册顺序；不导入/运行其startup钩子。
    for router in (
        market_data.router,
        portfolio_research.router,
        forecast.router,
        research_market.router,
        research_events.router,
        research_factors.router,
        strategy_research.router,
    ):
        app.include_router(router)
    return app


def exported_schema(app):
    from backend.config.config import API_PREFIX

    methods = {
        "/research/assets": {"get"},
        "/research/instruments": {"get"},
        "/research/instruments/resolve": {"get"},
        "/research/market/overview": {"get"},
        "/research/{asset_scope}/market": {"get"},
        "/research/{asset_scope}/performance": {"get"},
        "/research/{asset_scope}/chart": {"get"},
        "/research/{asset_scope}/panel-summary": {"get"},
        "/research/market-data/contract": {"get"},
        "/research/market-data/status": {"get"},
        "/research/market-data/observations": {"get"},
        "/research/market-data/connection-test": {"post"},
        "/research/market-data/read": {"get"},
        "/research/market-data/coverage": {"get"},
        "/research/source-research/data-preview": {"post"},
        "/research/source-research/event-study": {"post"},
        "/research/source-research/factor-study": {"post"},
        "/research/source-research/forecast-admission": {"post"},
        "/research-events/{event_id}": {"get"},
        "/research-events/{event_id}/impact-versions": {"get"},
        "/research-events/evidence/{evidence_id}/detail": {"get"},
        "/research-factors": {"get"},
        "/research-factors/{factor_id}": {"get"},
        "/forecast/capabilities": {"get"},
        "/forecast/capabilities/{target_key}": {"get"},
        "/forecast/dataset-preview": {"get"},
        "/forecast/dataset-preview/source": {"post"},
        "/forecast/research-history": {"get"},
        "/research/portfolios/{portfolio_id}": {"get"},
        "/research/portfolios/{portfolio_id}/versions": {"get"},
        "/research/portfolios/{portfolio_id}/runs": {"get"},
        "/research/portfolios/{portfolio_id}/risk-calculations": {"post"},
        "/research/portfolios/{portfolio_id}/scenario-runs": {"post"},
        "/research/strategies/capabilities": {"get"},
        "/research/strategies/capabilities/{instrument_code}": {"get"},
        "/research/strategies/preflight": {"post"},
        "/research/strategies/backtest-results/assess": {"post"},
    }
    schema = copy.deepcopy(app.openapi())
    expected = {API_PREFIX + path: verbs for path, verbs in methods.items()}
    missing = set(expected) - set(schema["paths"])
    if missing:
        raise AssertionError(f"交接清单与实际路由不一致: {sorted(missing)}")
    schema["paths"] = {
        path: {verb: schema["paths"][path][verb] for verb in sorted(verbs)}
        for path, verbs in sorted(expected.items())
    }
    # 删除未被选中操作引用的组件；引用本身保留FastAPI实际生成值。
    all_components = schema.get("components", {})
    needed, queue = set(), list(find_refs(schema["paths"]))
    while queue:
        ref = queue.pop()
        if ref in needed:
            continue
        needed.add(ref)
        value = resolve_ref({"components": all_components}, ref)
        queue.extend(find_refs(value) - needed)
    schema["components"] = {}
    for ref in sorted(needed):
        _, _, category, name = ref.split("/")
        schema["components"].setdefault(category, {})[name] = all_components[category][name]
    return schema


def find_refs(value):
    result = set()
    if isinstance(value, dict):
        if "$ref" in value:
            result.add(value["$ref"])
        for child in value.values():
            result.update(find_refs(child))
    elif isinstance(value, list):
        for child in value:
            result.update(find_refs(child))
    return result


def resolve_ref(schema, ref):
    if not ref.startswith("#/"):
        raise AssertionError("交接schema不允许未解析的外部引用")
    current = schema
    for token in ref[2:].split("/"):
        current = current[token.replace("~1", "/").replace("~0", "~")]
    return current


async def generate_cases(app):
    import httpx
    from freezegun import freeze_time

    from backend.auth.dependencies import auth_middleware
    from backend.config.config import API_PREFIX
    from backend.portfolio.p6_contracts import PortfolioPositionsContract, ScenarioDefinition
    from backend.repositories.event_study_repository import StudyPlan
    from backend.research.event_study import TradingCalendar
    from backend.research.source_binding import ResearchSourceRequest
    from backend.strategy.p7_contracts import BacktestEvidence
    from scripts.multi_asset_handoff_fixtures import (
        AS_OF,
        END,
        FIXTURE_CLOCK,
        SNAPSHOT_KEY,
        START,
        FixtureState,
        install_runtime_middleware,
        isolated_sources,
        synthetic_portfolio,
        synthetic_snapshot,
        temporary_flags,
    )

    install_runtime_middleware(app)
    app.middleware("http")(auth_middleware)
    state = FixtureState()
    cases = []
    base = f"{API_PREFIX}/research"
    query = {
        "source_mode": "snapshot",
        "snapshot_key": SNAPSHOT_KEY,
        "start": START,
        "end": END,
        "as_of": AS_OF,
    }
    gov = {**query, "selector": "10Y"}
    future = {**query, "selector": "T", "metric": "ohlc", "contract": "T2703"}
    source = ResearchSourceRequest(
        asset_scope="cn_gov_bond",
        source_mode="snapshot",
        instrument_id="CN_GB_10Y",
        metric="yield",
        dataset_kind="curve_yield",
        start=START,
        end=END,
        as_of=AS_OF,
        snapshot_key=SNAPSHOT_KEY,
    ).model_dump(mode="json")

    with freeze_time(FIXTURE_CLOCK, real_asyncio=True), isolated_sources(state):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://b06.invalid"
        ) as client:

            async def capture(
                case_id,
                title,
                path,
                *,
                method="GET",
                params=None,
                body=None,
                status=200,
                mode="normal",
                customer_state="available",
                identity="user",
                feature_disabled=False,
                asset_disabled=False,
                note="真实路由及算法，来源为合成样本",
            ):
                state.mode, state.customer_state, state.identity = mode, customer_state, identity
                state.snapshot_reads = state.customer_reads = 0
                flags = {}
                if feature_disabled:
                    flags["P8_FEATURE_MARKET_DATA_ENABLED"] = "false"
                if asset_disabled:
                    flags["P8_ASSET_CGB_ENABLED"] = "false"
                headers = (
                    {}
                    if identity == "visitor"
                    else {"Authorization": "Bearer b06-mock-identity-only"}
                )
                with temporary_flags(flags):
                    response = await client.request(
                        method, path, params=params, json=body, headers=headers
                    )
                if response.status_code != status:
                    raise AssertionError(
                        f"{case_id}: expected {status}, got {response.status_code}: {response.text}"
                    )
                record = {
                    "id": case_id,
                    "title": title,
                    "synthetic": True,
                    "setup": {
                        "mode": mode,
                        "customer_state": customer_state,
                        "identity": identity,
                        "market_disabled": feature_disabled,
                        "asset_disabled": asset_disabled,
                        "note": note,
                    },
                    "request": {
                        "method": method,
                        "path": path,
                        "query": params or {},
                        "json": body,
                    },
                    "response": {"status": response.status_code, "body": response.json()},
                    "source_reads": {
                        "snapshot": state.snapshot_reads,
                        "customer": state.customer_reads,
                    },
                }
                cases.append(copy.deepcopy(record))
                return response.json()

            await capture("catalog", "四资产规范目录", base + "/instruments")
            await capture("legacy-assets", "原四资产配置", base + "/assets")
            await capture(
                "legacy-overview", "原市场总览", base + "/market/overview", params={"limit": 2}
            )
            await capture(
                "legacy-market",
                "原单资产行情",
                base + "/cgb/market",
                params={"selector": "10Y", "limit": 2},
            )
            await capture(
                "legacy-performance",
                "原市场表现",
                base + "/cgb/performance",
                params={"selector": "10Y", "horizon": "1D"},
            )
            await capture("customer-contract", "实际客户观测契约", base + "/market-data/contract")
            await capture(
                "customer-status", "配置完整不代表连通已测试", base + "/market-data/status"
            )
            await capture(
                "customer-observations",
                "固定观测清单读取",
                base + "/market-data/observations",
                params={"mode": "snapshot", "asset_scope": "cn_gov_bond", "limit": 2},
            )
            await capture(
                "admin-probe",
                "管理员仅做有界连接探测",
                base + "/market-data/connection-test",
                method="POST",
                identity="admin",
            )
            for mode in ("legacy", "customer"):
                await capture(
                    "credit-" + mode,
                    "信用债口径显式映射",
                    base + "/instruments/resolve",
                    params={"asset_scope": "credit", "source_mode": mode, "selector": "10Y"},
                )
            await capture(
                "invalid-selector",
                "未知期限",
                base + "/instruments/resolve",
                status=404,
                params={"asset_scope": "cgb", "source_mode": "legacy", "selector": "4Y"},
            )
            await capture(
                "wrong-source",
                "整体利差不能映射客户AAA收益率",
                base + "/instruments/resolve",
                status=422,
                params={
                    "asset_scope": "credit",
                    "source_mode": "customer",
                    "instrument_id": "CREDIT_CURVE_ALL_10Y",
                },
            )
            await capture(
                "legacy-read",
                "旧行情读取",
                base + "/market-data/read",
                params={"asset_scope": "cgb", "source_mode": "legacy", "selector": "10Y"},
            )
            await capture(
                "customer-timeout",
                "读取超时不回退",
                base + "/market-data/read",
                customer_state="timeout",
                params={"asset_scope": "cgb", "source_mode": "customer", "selector": "10Y"},
            )
            await capture(
                "snapshot-missing",
                "固定快照不存在",
                base + "/market-data/read",
                mode="snapshot_missing",
                params={
                    "asset_scope": "cgb",
                    "source_mode": "snapshot",
                    "selector": "10Y",
                    "snapshot_key": SNAPSHOT_KEY,
                },
            )
            await capture("gov-chart", "收益率日频图", base + "/cgb/chart", params=gov)
            for mode, label in (
                ("normal", "完整四价"),
                ("incomplete", "缺开盘价不补造"),
                ("gap", "部分日期缺四价"),
                ("mixed_version", "同日版本冲突"),
            ):
                await capture(
                    "futures-" + mode, label, base + "/futures/chart", params=future, mode=mode
                )
            await capture(
                "chart-422",
                "原图表参数错误为detail列表",
                base + "/cgb/chart",
                params={**gov, "interval": "1m"},
                status=422,
            )
            await capture("panel-normal", "用户摘要正常", base + "/cgb/panel-summary", params=gov)
            await capture(
                "panel-zero",
                "真实0不显示成缺失",
                base + "/cgb/panel-summary",
                params=gov,
                mode="zero",
            )
            customer_query = {**gov, "source_mode": "customer"}
            customer_query.pop("snapshot_key")
            await capture(
                "panel-customer-partial",
                "客户完整覆盖未知",
                base + "/cgb/panel-summary",
                params=customer_query,
            )
            for outcome in (
                "not_configured",
                "timeout",
                "unauthorized",
                "missing_fields",
                "invalid_data",
            ):
                await capture(
                    "panel-" + outcome,
                    "中文状态、缺失条件和下一步",
                    base + "/cgb/panel-summary",
                    params=customer_query,
                    customer_state=outcome,
                )
            await capture(
                "panel-disabled",
                "资产隔离保留中文状态",
                base + "/cgb/panel-summary",
                params=gov,
                asset_disabled=True,
            )
            await capture(
                "panel-404",
                "摘要目标不存在",
                base + "/cgb/panel-summary",
                params={**gov, "selector": "4Y"},
                status=404,
            )
            await capture(
                "panel-422",
                "摘要参数错误为固定中文字符串",
                base + "/cgb/panel-summary",
                params={**gov, "start": "invalid"},
                status=422,
            )
            await capture(
                "coverage", "16标的单次快照覆盖", base + "/market-data/coverage", params=query
            )
            await capture(
                "coverage-contract",
                "期货显式选择合约",
                base + "/market-data/coverage",
                params={**query, "contract": "T2703"},
            )
            await capture(
                "coverage-disabled",
                "全局隔离的中文错误",
                base + "/market-data/coverage",
                params=query,
                status=503,
                feature_disabled=True,
            )
            preview = await capture(
                "source-preview",
                "读取研究内容版本",
                base + "/source-research/data-preview",
                method="POST",
                body=source,
            )
            version = preview["data"]["source_binding"]["data_version"]
            pinned = {**source, "expected_data_version": version}
            await capture(
                "source-409",
                "修订时中止旧版本链",
                base + "/source-research/data-preview",
                method="POST",
                body=pinned,
                mode="revised",
                status=409,
            )
            customer_source = {**source, "source_mode": "customer", "snapshot_key": None}
            await capture(
                "source-unavailable",
                "来源失败不生成新版本",
                base + "/source-research/data-preview",
                method="POST",
                body=customer_source,
                customer_state="timeout",
                status=503,
            )
            calendar = TradingCalendar(
                asset_scope="cgb",
                timezone="Asia/Shanghai",
                marks=sorted(
                    {
                        r.observed_at
                        for r in synthetic_snapshot().records
                        if r.asset_scope == "cn_gov_bond"
                    }
                ),
                source="b06-synthetic-calendar",
                source_version="b06-calendar-v1",
                source_urls=["https://fixture.invalid/calendar"],
                valuation_time_verified=False,
            )
            plan = StudyPlan(
                application_ids=[1],
                validation_cutoff_at=AS_OF,
                expected_server_uuid="b06-fixture-no-server",
                snapshot_key=SNAPSHOT_KEY,
                calendars={"cgb": calendar},
            ).model_dump(mode="json")
            for stage in ("event-study", "factor-study", "forecast-admission"):
                params = (
                    {"factor_id": 1}
                    if stage == "factor-study"
                    else {"target_key": "cn_gov_bond:CN_GB_10Y:yield:1D:direction"}
                    if stage == "forecast-admission"
                    else None
                )
                await capture(
                    "gate-" + stage,
                    "无服务端凭证继续受阻",
                    base + "/source-research/" + stage,
                    method="POST",
                    params=params,
                    body={"source": pinned, "plan": plan},
                    status=422,
                    note="场景注入：缺少已核验P3/P4服务端凭证；不代表数据库或正式资格验收",
                )
            await capture(
                "forecast-source",
                "方向数据集仅作探索",
                API_PREFIX + "/forecast/dataset-preview/source",
                method="POST",
                body={"target_key": "cn_gov_bond:CN_GB_10Y:yield:1D:direction", "source": pinned},
            )
            contract = PortfolioPositionsContract.model_validate(synthetic_portfolio().model_dump())
            risk = {
                "portfolio_contract": contract.model_dump(mode="json"),
                "valuation_as_of": AS_OF,
                "risk_parameters": [],
                "parameter_snapshot_id": "b06-no-trusted-parameters",
                "market_sources": {"b06-position": pinned},
            }
            await capture(
                "risk-source",
                "缺风险参数保持空值",
                base + "/portfolios/b06-owned-portfolio/risk-calculations",
                method="POST",
                body=risk,
                note="真实P6计算和门控；组合为内存合成合同，保存结果为mock，不写库",
            )
            await capture(
                "risk-nonowner",
                "不可访问的组合先拒绝",
                base + "/portfolios/b06-other-owner/risk-calculations",
                method="POST",
                body={
                    **risk,
                    "portfolio_contract": {
                        **risk["portfolio_contract"],
                        "portfolio": {
                            **risk["portfolio_contract"]["portfolio"],
                            "id": "b06-other-owner",
                        },
                    },
                },
                status=404,
            )
            marks = calendar.marks
            evidence = BacktestEvidence(
                instrument_code="CN_GB_10Y",
                data_snapshot_version=version,
                trade_count=0,
                order_count=0,
                zero_trade_reason="no_signal",
                backtest_started_at=marks[0],
                backtest_ended_at=marks[-1] + timedelta(minutes=30),
            )
            assessment = {
                "instrument_code": "CN_GB_10Y",
                "execution_class": "formal",
                "evidence": evidence.model_dump(mode="json"),
            }
            await capture(
                "backtest-legacy",
                "旧评估请求仍受原门控",
                base + "/strategies/backtest-results/assess",
                method="POST",
                body=assessment,
            )
            await capture(
                "backtest-source",
                "绑定版本不能代替执行凭证",
                base + "/strategies/backtest-results/assess",
                method="POST",
                body={**assessment, "market_source": pinned},
            )
            await capture(
                "auth-401",
                "匿名POST需登录",
                base + "/source-research/data-preview",
                method="POST",
                body=source,
                identity="visitor",
                status=401,
            )
            await capture(
                "auth-403",
                "停用账号不能读摘要",
                base + "/cgb/panel-summary",
                params=gov,
                identity="inactive",
                status=403,
            )
            await capture(
                "admin-403",
                "研究员不能探测客户连接",
                base + "/market-data/connection-test",
                method="POST",
                status=403,
            )
            await capture(
                "visitor-read",
                "匿名GET仍走只读访客规则",
                base + "/cgb/panel-summary",
                params=gov,
                identity="visitor",
            )
            for suffix in ("1", "1/impact-versions", "evidence/1/detail"):
                await capture(
                    "event-" + suffix.replace("/", "-"),
                    "事件证据缺失",
                    API_PREFIX + "/research-events/" + suffix,
                    params={"asset_scope": "cgb"} if "impact" in suffix else None,
                    status=404,
                    note="场景注入：事件仓储无对应记录；不代表真实数据库查询或内容验收",
                )
            await capture("factor-empty", "因子列表为空", API_PREFIX + "/research-factors")
            await capture(
                "factor-missing", "指定因子不存在", API_PREFIX + "/research-factors/r-1", status=404
            )
            target = "cn_gov_bond:CN_GB_10Y:yield:1D:direction"
            await capture(
                "forecast-capabilities",
                "登记不代表已获正式资格",
                API_PREFIX + "/forecast/capabilities",
                params={"asset_scope": "cn_gov_bond", "instrument_id": "CN_GB_10Y"},
            )
            await capture(
                "forecast-capability",
                "单目标资格登记",
                API_PREFIX + "/forecast/capabilities/" + target,
            )
            await capture(
                "forecast-old-preview",
                "原预览仍读取旧数据",
                API_PREFIX + "/forecast/dataset-preview",
                params={"target_key": target, "limit": 30},
            )
            await capture(
                "forecast-history-unavailable",
                "研究历史结构不可用",
                API_PREFIX + "/forecast/research-history",
                note="场景注入：历史仓储返回schema_available=false，不代表真实库部署状态",
            )
            for suffix in ("", "/versions", "/runs"):
                await capture(
                    "portfolio-" + (suffix.strip("/") or "contract"),
                    "组合合同或空版本历史",
                    base + "/portfolios/b06-owned-portfolio" + suffix,
                )
            scenario = ScenarioDefinition.model_validate(
                {
                    "name": "B06合成利率情景",
                    "scenario_type": "user_defined",
                    "parameter_source": "user_assumption",
                    "validation_state": "confirmed",
                    "effective_from": START,
                    "shocks": [
                        {
                            "risk_factor": "cny.government_yield",
                            "shock_value": 1,
                            "shock_unit": "bp",
                        }
                    ],
                }
            )
            await capture(
                "scenario-missing-risk",
                "无风险结果不推演损益",
                base + "/portfolios/b06-owned-portfolio/scenario-runs",
                method="POST",
                status=404,
                body={
                    "portfolio_version": 1,
                    "valuation_as_of": AS_OF,
                    "scenario": scenario.model_dump(mode="json"),
                    "risk_run_id": "b06-missing-risk",
                    "risk_parameter_snapshot_id": "b06-no-risk-parameters",
                },
            )
            await capture(
                "strategy-capabilities", "实际策略能力登记", base + "/strategies/capabilities"
            )
            await capture(
                "strategy-capability",
                "收益率期限点不等于交易工具",
                base + "/strategies/capabilities/UST_10Y",
            )
            await capture(
                "strategy-preflight",
                "连续研究序列仍无正式回测资格",
                base + "/strategies/preflight",
                method="POST",
                body={"instrument_code": "FCT_T_MAIN", "execution_class": "formal"},
            )
    return {
        "synthetic": True,
        "fixture_clock": FIXTURE_CLOCK,
        "notice": "全部合成样本；无真实JWT校验、数据库/客户服务、页面或生产资格验收",
        "cases": cases,
    }


async def artifacts():
    from backend.config.config import API_PREFIX

    schema = exported_schema(build_contract_app())
    mocks = await generate_cases(build_contract_app())
    matrix = error_matrix(schema, mocks)
    untyped = []
    for path, verbs in schema["paths"].items():
        for method, operation in verbs.items():
            response = (
                operation.get("responses", {})
                .get("200", {})
                .get("content", {})
                .get("application/json", {})
                .get("schema", {})
            )
            if not response or response.get("additionalProperties") is True:
                untyped.append(
                    {
                        "method": method.upper(),
                        "path": path,
                        "schema": response,
                        "note": "服务端未声明完整响应模型；使用实际样例，勿推定字段穷尽",
                    }
                )
    source_paths = {
        ROOT / "backend/app.py",
        ROOT / "backend/auth/dependencies.py",
        ROOT / "backend/common/api_response.py",
        ROOT / "backend/config/config.py",
        ROOT / "frontend/src/api/client.ts",
        ROOT / "frontend/src/api/researchMarket.ts",
        ROOT / "frontend/src/features/market/utils/researchContext.ts",
        ROOT / "frontend/vite.config.ts",
        Path(__file__).resolve(),
        ROOT / "scripts/multi_asset_handoff_fixtures.py",
    }
    for directory in (
        "backend/research",
        "backend/market_data",
        "backend/portfolio",
        "backend/strategy",
    ):
        source_paths.update((ROOT / directory).rglob("*.py"))
    for name in (
        "market_data",
        "research_market",
        "research_summary",
        "source_research",
        "forecast",
        "portfolio_research",
        "strategy_research",
        "research_events",
        "research_factors",
    ):
        source_paths.add(ROOT / f"backend/routers/{name}.py")
    for name in (
        "event_study",
        "forecast_admission",
        "market_history",
        "market_snapshot",
        "portfolio_research",
    ):
        source_paths.add(ROOT / f"backend/repositories/{name}_repository.py")
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    manifest = {
        "api_prefix": API_PREFIX,
        "baseline_commit": head,
        "scope": "B01–B05实际路由的限定导出，不是全应用OpenAPI",
        "input_hashes": {
            str(p.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(
                p.read_text(encoding="utf-8").encode("utf-8")
            ).hexdigest()
            for p in sorted(source_paths)
        },
        "operations": sum(len(v) for v in schema["paths"].values()),
        "mock_cases": len(mocks["cases"]),
        "response_schema_gaps": untyped,
        "runtime_error_schema_differences": [
            r["case_id"] for r in matrix["rows"] if r["schema_caveat"]
        ],
        "operations_without_mocks": [
            {"method": method.upper(), "path": path}
            for path, verbs in schema["paths"].items()
            for method in verbs
            if not any(
                r["method"] == method.upper() and r["path_template"] == path for r in matrix["rows"]
            )
        ],
        "middleware": "OpenAPI未声明认证及所有运行错误；真实中间件行为另见错误矩阵和联调说明",
        "tool_versions": {
            name: importlib.metadata.version(name) for name in ("fastapi", "pydantic", "httpx")
        },
        "page_acceptance": {"status": "pending_frontend", "screenshots": [], "browsers_tested": []},
        "production_acceptance": "not_performed",
    }
    return {
        "openapi.json": json_text(schema),
        "mock-cases.json": json_text(mocks),
        "error-matrix.json": json_text(matrix),
        "manifest.json": json_text(manifest),
    }


def operation_for(schema, method, path):
    concrete = path.split("/")
    for template, verbs in schema["paths"].items():
        pieces = template.split("/")
        if (
            len(pieces) == len(concrete)
            and all(
                p == c or p.startswith("{") and p.endswith("}") for p, c in zip(pieces, concrete)
            )
            and method.lower() in verbs
        ):
            return template, verbs[method.lower()]
    raise AssertionError(f"mock没有对应的真实schema操作: {method} {path}")


def error_matrix(schema, mocks):
    rows = []
    for case in mocks["cases"]:
        request, response = case["request"], case["response"]
        template, operation = operation_for(schema, request["method"], request["path"])
        declared = operation.get("responses", {}).get(str(response["status"]))
        detail = response["body"].get("detail")
        shape = (
            "array" if isinstance(detail, list) else "string" if isinstance(detail, str) else None
        )
        caveat = None
        if declared is None:
            caveat = "该HTTP状态由运行校验或中间件产生，实际OpenAPI未声明"
        elif shape:
            model = declared.get("content", {}).get("application/json", {}).get("schema", {})
            if "$ref" in model:
                model = resolve_ref(schema, model["$ref"])
            detail_type = model.get("properties", {}).get("detail", {}).get("type")
            if detail_type and detail_type != shape:
                caveat = "真实detail形态与自动OpenAPI默认错误模型不同；按运行样例兼容解析"
        data = response["body"].get("data", {})
        business = None
        if isinstance(data, dict):
            for field in ("state", "status", "result_state", "formal_status", "formal_eligible"):
                if field in data:
                    business = {"path": "data." + field, "value": data[field]}
                    break
            if isinstance(data.get("market"), dict):
                business = {"path": "data.market.status", "value": data["market"]["status"]}
        rows.append(
            {
                "case_id": case["id"],
                "method": request["method"],
                "path_template": template,
                "http_status": response["status"],
                "business_status": business,
                "detail_shape": shape,
                "status_declared_in_openapi": declared is not None,
                "schema_caveat": caveat,
            }
        )
    return {
        "notice": "以真实HTTP样例为准；200不等于数据或资格可用，接口通过不等于页面完成",
        "rows": rows,
    }


def write_or_check(files, directory, *, check=False):
    different = []
    for name, text in files.items():
        path = directory / name
        if not path.exists():
            different.append(name)
            continue
        stored = path.read_text(encoding="utf-8")
        if name == "manifest.json":
            # 提交会改变HEAD；检查源码内容hash，而不是下一个提交的hash。
            current, expected = json.loads(stored), json.loads(text)
            current.pop("baseline_commit", None)
            expected.pop("baseline_commit", None)
            same = current == expected
        else:
            same = stored == text
        if not same:
            different.append(name)
    if check:
        return different
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (directory / name).write_text(text, encoding="utf-8", newline="\n")
    return []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--check", action="store_true", help="仅核对已导出文件，不覆盖")
    args = parser.parse_args()
    different = write_or_check(asyncio.run(artifacts()), args.output, check=args.check)
    if different:
        print("B06交接文件已漂移或缺失: " + ", ".join(different))
        return 1
    print("B06交接文件核对通过" if args.check else f"B06交接文件已生成: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
