"""用公开的真实历史事件，在 ``*_test`` 库执行 P2 端到端分析。

不读取生产数据。案例为 2024-09-18 FOMC 已确认的利率决定，测试文本只包含
公开事实摘要；任务、事件、证据和影响全部写入测试库。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", override=True)

EXPECTED_SHORT_MODEL = "deepseek"
EXPECTED_PROVIDER_MODEL = "deepseek-v4.1-flash-1017"
MAX_REAL_CALLS = 5
MAX_ESTIMATED_COST_CNY = 0.50


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="P2真实事件验证（默认只预检，不调用模型）")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preflight", action="store_true", help="只检查测试库与模型配置，不写库、不调用模型（默认）")
    mode.add_argument("--fixture-model", action="store_true", help="在测试库使用确定性夹具，不调用外部模型")
    mode.add_argument("--real-model", action="store_true", help="使用获批的真实模型")
    parser.add_argument("--confirm-paid-call", action="store_true", help="确认真实调用可能产生费用；仅与 --real-model 同用")
    return parser.parse_args()


def _test_database_name() -> str:
    database = os.getenv("MYSQL_TEST_DATABASE", "Sentiment_analysis_test").strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+_test", database):
        raise SystemExit(f"[拒绝] 写入目标必须是 *_test，当前为 {database!r}")
    return database


def _config(database: str) -> dict:
    return {
        "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER", "root"),
        "password": os.getenv("MYSQL_PASSWORD", ""),
        "database": database,
        "charset": "utf8mb4",
        "cursorclass": pymysql.cursors.DictCursor,
    }


def _preflight(database: str, *, require_real_model: bool) -> bool:
    """No writes and no external calls; never print credentials or service URLs."""
    model_name = os.getenv("ANALYSIS_MODEL_NAME", "glm").strip() or "glm"
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "").strip()
    key_ready = bool(api_key) and api_key not in {"ci-dummy-key", "your_api_key_here"}
    url_ready = bool(base_url) and "ci-dummy" not in base_url and "example.com" not in base_url
    print(f"[preflight] database={database} model={model_name}")
    print(f"[preflight] llm_api_key={'configured' if key_ready else 'missing_or_placeholder'}")
    print(f"[preflight] llm_base_url={'configured' if url_ready else 'missing_or_placeholder'}")
    database_ready = False
    try:
        config = _config(database)
        config.update({"connect_timeout": 3, "read_timeout": 3, "write_timeout": 3})
        with pymysql.connect(**config) as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT COUNT(*) AS count
                     FROM information_schema.tables
                    WHERE table_schema=%s
                      AND table_name IN (
                          'news',
                          'research_public_event',
                          'research_event_analysis_task'
                      )""",
                (database,),
            )
            database_ready = int(cursor.fetchone()["count"]) == 3
        print(f"[preflight] test_database={'ready' if database_ready else 'schema_incomplete'}")
    except pymysql.MySQLError as exc:
        print(f"[preflight] test_database=unavailable error={type(exc).__name__}")
    real_ready = key_ready and url_ready
    if require_real_model:
        if model_name != EXPECTED_SHORT_MODEL:
            print(f"[preflight] model_policy=blocked expected={EXPECTED_SHORT_MODEL}")
            real_ready = False
        print(f"[preflight] real_model_configuration={'ready_unverified' if real_ready else 'blocked'}")
    return database_ready and (real_ready if require_real_model else True)


PUBLIC_EVENT = {
    "source": "federal_reserve",
    "source_news_id": "p2-real-fomc-2024-09-18",
    "title": "FOMC 将联邦基金利率目标区间下调 50 个基点",
    "author": "Federal Open Market Committee",
    "pub_time": "2024-09-18 18:00:00",
    "url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20240918a.htm",
    "content": (
        "2024年9月18日，联邦公开市场委员会决定将联邦基金利率目标区间下调50个基点，"
        "至4.75%—5.00%。委员会表示，通胀已进一步向2%目标取得进展，就业增长有所放缓，"
        "实现就业和通胀目标的风险大致平衡。委员会将继续评估后续数据、不断变化的前景和风险平衡，"
        "并继续缩减美国国债、机构债和机构抵押贷款支持证券持有规模。以上为公开决定的事实摘要。"
    ),
}


def _fixture_llm(messages, **kwargs):
    """仅供数据库联调；严格按同一正式契约返回确定性结果。"""
    call_source = kwargs.get("call_source", "")
    text = "\n".join(message.get("content", "") for message in messages)
    evidence_match = re.search(r"证据(?:ID：|：)?E(\d+)|证据：E(\d+)", text)
    evidence_id = next((part for part in (evidence_match.groups() if evidence_match else ()) if part), "1")
    if call_source == "event_normalization":
        payload = {
            "canonical_title": "FOMC于2024年9月将联邦基金利率目标区间下调50个基点",
            "event_type": "central_bank_decision",
            "fact_state": "fact",
            "summary": "FOMC将目标区间下调至4.75%—5.00%，并表示双重使命风险大致平衡。",
            "event_time": "2024-09-18T18:00:00",
            "event_time_precision": "minute",
            "family_title": "FOMC政策利率决定",
            "is_material_update": True,
        }
        return json.dumps(payload, ensure_ascii=False)
    asset = call_source.removeprefix("event_impact_")
    metric = {"cgb": "yield", "credit": "credit_spread", "futures": "futures_price", "ust": "yield"}[asset]
    if asset == "ust":
        impacts = [
            {
                "instrument_id": tenor, "target_metric": metric,
                "target_direction": "down", "market_effect": "bullish",
                "analysis_state": "impact_identified", "horizon": "short",
                "strength": strength, "confidence": 0.85,
                "reason": "政策利率下调直接压低美元短端利率预期，并通过期限结构传导。",
                "transmission_path": ["FOMC降息", "政策利率预期下移", f"{tenor}美债收益率下行"],
                "decomposition": {}, "invalidations": ["通胀或就业数据显著超预期"],
                "evidence_refs": [f"E{evidence_id}"],
            }
            for tenor, strength in (("2Y", 0.9), ("10Y", 0.7), ("30Y", 0.5))
        ]
    else:
        impacts = [{
            "instrument_id": "ALL", "target_metric": metric,
            "target_direction": None, "market_effect": None,
            "analysis_state": "insufficient_evidence", "horizon": None,
            "strength": None, "confidence": None,
            "reason": "单条美国政策证据不足以独立确认该中国资产方向。",
            "transmission_path": [],
            "decomposition": ({"risk_free_rate": "可能受外溢影响", "credit_spread": "证据不足", "credit_risk": "证据不足", "liquidity": "证据不足", "supply_demand": "证据不足"} if asset == "credit" else {}),
            "invalidations": [], "evidence_refs": [f"E{evidence_id}"],
        }]
    return json.dumps({"impacts": impacts}, ensure_ascii=False)


def main() -> None:
    args = _arguments()
    test_database = _test_database_name()
    preflight_only = args.preflight or not (args.fixture_model or args.real_model)
    if preflight_only:
        raise SystemExit(0 if _preflight(test_database, require_real_model=True) else 2)
    if args.real_model:
        approved = os.getenv("P8_EXTERNAL_LLM_APPROVED", "").strip().lower() in {"1", "true", "yes", "on"}
        if not approved or not args.confirm_paid_call:
            raise SystemExit("[拒绝] 真实模型调用需要 P8_EXTERNAL_LLM_APPROVED=true 且显式传入 --confirm-paid-call")
    if not _preflight(test_database, require_real_model=args.real_model):
        raise SystemExit("[阻断] 预检未通过；未写入测试库，也未调用外部模型")
    source = PUBLIC_EVENT
    source_news_id = source["source_news_id"]
    uid = hashlib.md5(source_news_id.encode("utf-8")).hexdigest()
    with pymysql.connect(**_config(test_database)) as test_conn:
        with test_conn.cursor() as cursor:
            cursor.execute("SELECT COALESCE(MAX(id),0) AS id FROM llm_usage_log")
            before_usage_id = int(cursor.fetchone()["id"])
            cursor.execute(
                """INSERT INTO news
                       (source,source_news_id,title,author,pub_time,url,global_uid,content)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                   ON DUPLICATE KEY UPDATE title=VALUES(title),author=VALUES(author),
                       pub_time=VALUES(pub_time),url=VALUES(url),content=VALUES(content)""",
                (
                    source["source"], source_news_id, source["title"], source["author"],
                    source["pub_time"], source["url"], uid, source["content"],
                ),
            )
            cursor.execute("SELECT id FROM news WHERE global_uid=%s", (uid,))
            test_news_id = int(cursor.fetchone()["id"])
        test_conn.commit()

    from backend.common.database import DatabaseConfig, init_database
    from backend.config.config import get_default_analysis_model_name
    from backend.event_analysis.prompts import PROMPT_BATCH_VERSION
    from backend.event_analysis.service import run_event_analysis
    from backend.repositories.event_analysis_repository import EventAnalysisRepository
    from backend.task_execution.queue import AITaskQueue

    cfg = _config(test_database)
    cfg.pop("cursorclass")
    init_database(DatabaseConfig(**cfg), max_connections=3)
    repository = EventAnalysisRepository.from_environment()
    model_name = get_default_analysis_model_name()
    task = repository.ensure_task(
        test_news_id,
        "admin",
        requested_model=model_name,
        prompt_version=PROMPT_BATCH_VERSION,
    )
    queue = AITaskQueue.from_environment()
    if task["status"] == "analyzing" and task.get("lease_token") and task.get("active_run_id"):
        from backend.task_execution.queue import TaskHandle

        queue.fail(TaskHandle(
            task_type="event_analysis", domain_id=str(task["id"]), owner_username="admin",
            lease_token=str(task["lease_token"]), run_id=int(task["active_run_id"]),
            requested_model=model_name,
        ), "上次测试执行中断")
        task["status"] = "failed"
    if task["status"] not in {"queued", "analyzing"}:
        queue.enqueue(
            "event_analysis",
            int(task["id"]),
            allowed_statuses=("draft", "failed", "completed"),
            requested_model=model_name,
        )
    handle = queue.claim("event_analysis", int(task["id"]), lease_seconds=600)
    if not handle:
        raise SystemExit("测试任务未能领取（可能已有任务正在执行）")
    try:
        analysis_kwargs = {"llm_caller": _fixture_llm} if args.fixture_model else {}
        run_event_analysis(
            int(task["id"]),
            "admin",
            lease_token=handle.lease_token,
            run_id=handle.run_id,
            stage_callback=lambda stage, message: queue.update_stage(handle, stage, message),
            **analysis_kwargs,
        )
    except Exception as exc:
        queue.fail(handle, str(exc) or exc.__class__.__name__)
        raise
    detail = repository.get_news_event_detail(test_news_id) or {}
    states = [
        f"{item['asset_scope']}:{item['instrument_id']}={item['analysis_state']}"
        for item in detail.get("asset_impacts", [])
    ]
    print(f"[real-event] source_id={source_news_id} test_news_id={test_news_id}")
    print(f"[event] id={detail.get('id')} title={detail.get('canonical_title')}")
    print(f"[evidence] count={len(detail.get('evidence', []))}")
    print(f"[impacts] {'; '.join(states)}")
    ust_versions = repository.list_impact_versions(int(detail["id"]), "ust", "2Y")
    print(
        f"[versions] ust-2Y={len(ust_versions)} "
        f"current={sum(1 for item in ust_versions if item.get('is_current'))}"
    )
    if args.real_model:
        with pymysql.connect(**_config(test_database)) as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT provider_model,prompt_tokens,completion_tokens,total_tokens,
                          success,latency_ms
                     FROM llm_usage_log WHERE id>%s ORDER BY id""",
                (before_usage_id,),
            )
            usage = cursor.fetchall()
        if len(usage) != MAX_REAL_CALLS:
            raise SystemExit(f"[阻断] 预期 {MAX_REAL_CALLS} 次调用，实际 {len(usage)} 次")
        if any(not row["success"] for row in usage):
            raise SystemExit("[阻断] P2 五调用中存在失败")
        if any(str(row["provider_model"]) != EXPECTED_PROVIDER_MODEL for row in usage):
            raise SystemExit("[阻断] P2 实际模型不是公司 deepseek-v4.1-flash-1017")
        prompt_tokens = sum(int(row["prompt_tokens"] or 0) for row in usage)
        completion_tokens = sum(int(row["completion_tokens"] or 0) for row in usage)
        estimated_cost = prompt_tokens * 12 / 1_000_000 + completion_tokens * 24 / 1_000_000
        if estimated_cost > MAX_ESTIMATED_COST_CNY:
            raise SystemExit(f"[阻断] P2 冒烟费用超过上限: {estimated_cost:.6f}元")
        print(
            "[usage] "
            f"calls={len(usage)} prompt_tokens={prompt_tokens} "
            f"completion_tokens={completion_tokens} "
            f"avg_latency_ms={round(sum(int(row['latency_ms'] or 0) for row in usage) / len(usage))} "
            f"estimated_cost_cny={estimated_cost:.6f} max_cost_cny={MAX_ESTIMATED_COST_CNY:.2f}"
        )


if __name__ == "__main__":
    main()
