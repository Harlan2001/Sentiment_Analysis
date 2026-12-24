"""P4 test-only publication from server-verified P3 receipts, never caller observations."""

from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.factor.pipeline_contracts import snapshot_hash
from backend.repositories.analysis_batch_repository import decode
from backend.repositories.factor_pipeline_repository import FactorPipelineRepository
from backend.research.event_study import (
    VERSION,
    MarketMark,
    StudySignal,
    TradingCalendar,
    aware,
    dataset_hash,
    study_application,
)

FLOOR = datetime(2026, 9, 14, tzinfo=ZoneInfo("Asia/Shanghai"))


class StudyPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_ids: list[int] = Field(min_length=1, max_length=32)
    validation_cutoff_at: datetime
    expected_server_uuid: str = Field(min_length=1)
    snapshot_key: str = Field(min_length=1)
    calendars: dict[str, TradingCalendar]

    _cutoff = field_validator("validation_cutoff_at")(aware)

    @model_validator(mode="after")
    def validate_plan(self):
        if len(set(self.application_ids)) != len(self.application_ids):
            raise ValueError("应用 ID 不得重复")
        if any(i <= 0 for i in self.application_ids) or self.validation_cutoff_at < FLOOR:
            raise ValueError("应用 ID 或验收截止时间无效")
        for key, calendar in self.calendars.items():
            if key != calendar.asset_scope:
                raise ValueError("日历键与资产不匹配")
        return self


def local_time(value, timezone):
    result = datetime.fromisoformat(str(value))
    return result.replace(tzinfo=ZoneInfo(timezone)) if result.tzinfo is None else result


def snapshot_marks(snapshot):
    """Preserve snapshot quality, date precision and first-seen provenance; no upgrades."""
    assets = {
        "cn_gov_bond": "cgb",
        "credit_bond": "credit",
        "cn_treasury_futures": "futures",
        "us_treasury": "ust",
    }
    result = []
    for row in snapshot["records"]:
        asset = assets.get(row["asset_scope"])
        if asset is None:
            raise ValueError("未知快照资产")
        metric = row["metric"]
        if metric not in {"yield", "close"}:
            continue  # OHLC/volume/holdings never masquerade as settlement/price observations.
        instrument = row["instrument_id"]
        if asset == "ust":
            instrument = instrument.removeprefix("UST_")
        elif asset == "cgb":
            instrument = instrument.removeprefix("CN_GB_")
        result.append(
            MarketMark(
                asset_scope=asset,
                instrument_id=instrument,
                metric="futures_price" if metric == "close" else metric,
                value=row["value"],
                unit="price_per_100_face" if metric == "close" else row["unit"],
                observed_at=row["observed_at"],
                available_at=row["available_at"],
                retrieved_at=row["retrieved_at"],
                available_at_basis=row["available_at_basis"],
                observed_at_precision=row["observed_at_precision"],
                source=row["source"],
                source_version=row["source_version"],
                quality_status=row["quality_status"],
                quality_issues=row["quality_issues"],
                row_reference=row.get("row_reference"),
                contract=row.get("contract"),
                curve_id=row.get("curve_type"),
            )
        )
    return result


class EventStudyRepository(FactorPipelineRepository):
    task_name = "point_in_time_event_study"

    def inputs(self, conn, plan: StudyPlan, *, lock=False):
        self.require_test(conn)
        suffix = " FOR UPDATE" if lock else ""
        with conn.cursor() as cur:
            cur.execute("SELECT @@server_uuid AS uuid")
            if cur.fetchone()["uuid"] != plan.expected_server_uuid:
                raise ValueError("P4 测试服务器身份不匹配")
            marks, market_version = self.market_inputs(cur, plan, suffix)
            cur.execute(
                "SELECT id,idempotency_key,result_json FROM task_runs "
                "WHERE task_name='factor_event_publication' AND status='completed' ORDER BY id"
                + suffix
            )
            publications = cur.fetchall()
            signals = []
            receipts = []
            for app_id in plan.application_ids:
                cur.execute(
                    "SELECT a.*,d.status AS definition_status,d.valid_to FROM research_factor_application a "
                    "JOIN research_factor_definition d ON d.id=a.factor_id WHERE a.id=%s" + suffix,
                    (app_id,),
                )
                app = cur.fetchone()
                if (
                    not app
                    or app["application_status"] != "eligible"
                    or not app["research_eligible"]
                    or app["definition_status"] != "active"
                    or app["valid_to"]
                ):
                    raise ValueError("仅允许有效、审核通过的 research factor_application")
                app_signals = []
                for publication in publications:
                    result = decode(publication["result_json"])
                    records = [
                        r for r in result.get("records", []) if r.get("application_id") == app_id
                    ]
                    for record in records:
                        if record.get("outcome") != "approved" or not record.get("checks", {}).get(
                            "passed"
                        ):
                            raise ValueError("P3 发布凭证双门未通过")
                        cur.execute(
                            "SELECT f.*,r.id AS review_id,r.review_status,r.program_checks_json,UNIX_TIMESTAMP(r.created_at) AS reviewed_epoch "
                            "FROM research_factor_event f JOIN research_factor_review_run r ON r.extraction_id=f.id "
                            "WHERE f.id=%s ORDER BY r.id DESC LIMIT 1" + suffix,
                            (record["extraction_id"],),
                        )
                        event = cur.fetchone()
                        if event and event["review_id"] != record["review_id"]:
                            continue  # Superseded review is not a current authorization receipt.
                        if (
                            not event
                            or event["review_status"] != "approved"
                            or not decode(event["program_checks_json"]).get("passed")
                        ):
                            raise ValueError("独立 reviewer 最新审核或程序凭证失效")
                        fields = (
                            "factor_id",
                            "asset_scope",
                            "instrument_id",
                            "target_metric",
                            "horizon",
                        )
                        if (
                            any(event[k] != app[k] for k in fields)
                            or event["event_id"] != result["event_id"]
                        ):
                            raise ValueError("审核对象与应用不一致")
                        cur.execute(
                            "SELECT n.id,n.pub_time,p.family_id,p.source_timezone FROM news n "
                            "JOIN research_event_analysis_task t ON t.news_id=n.id "
                            "JOIN research_public_event p ON p.id=t.event_id WHERE t.event_id=%s "
                            "AND t.status='completed' ORDER BY n.pub_time DESC,n.id DESC" + suffix,
                            (event["event_id"],),
                        )
                        sources = cur.fetchall()
                        sources = [
                            s
                            for s in sources
                            if FLOOR
                            <= local_time(s["pub_time"], "Asia/Shanghai")
                            <= plan.validation_cutoff_at
                        ]
                        if not sources:
                            continue  # Never widen the news window to recover sample size.
                        source = sources[0]
                        policy = SimpleNamespace(
                            news_ids=(source["id"],),
                            start_time=FLOOR.replace(tzinfo=None),
                            end_time=plan.validation_cutoff_at.astimezone(
                                ZoneInfo("Asia/Shanghai")
                            ).replace(tzinfo=None),
                        )
                        contexts = self.contexts(policy, conn=conn, lock=lock)
                        if (
                            len(contexts) != 1
                            or snapshot_hash(contexts[0]) != result["context_sha256"]
                        ):
                            raise ValueError("P2 current 事件、证据或影响发生变化")
                        context = contexts[0]
                        impact = next(
                            (
                                i
                                for i in context["impacts"]
                                if i["id"] == event["impact_assessment_id"]
                            ),
                            None,
                        )
                        if not impact or any(
                            impact[k] != event[k]
                            for k in [
                                "asset_scope",
                                "instrument_id",
                                "target_metric",
                                "target_direction",
                                "horizon",
                            ]
                        ):
                            raise ValueError("因子提取与 current 影响身份、方向或周期不一致")
                        evidence_ids = decode(event["evidence_ids_json"])
                        evidence = [e for e in context["evidence"] if e["id"] in evidence_ids]
                        if not evidence or len(evidence) != len(set(evidence_ids)):
                            raise ValueError("审核证据不完整")
                        timezone = source["source_timezone"]
                        available = max(
                            local_time(v, timezone)
                            for v in [
                                event["available_at"],
                                context["event"]["available_at"],
                                *[e["available_at"] for e in evidence],
                            ]
                        )
                        signal = StudySignal(
                            sample_id=f"p3:{publication['id']}:{record['review_id']}",
                            application_id=app_id,
                            factor_id=app["factor_id"],
                            event_id=event["event_id"],
                            family_id=source["family_id"],
                            news_id=source["id"],
                            pub_time=str(source["pub_time"]),
                            available_at=available,
                            approval_at=datetime.fromtimestamp(
                                float(event["reviewed_epoch"]), ZoneInfo("UTC")
                            ),
                            asset_scope=app["asset_scope"],
                            instrument_id=app["instrument_id"],
                            target_metric=app["target_metric"],
                            horizon=app["horizon"],
                            expected_direction=event["target_direction"],
                            approved=True,
                            source_fingerprint=result["context_sha256"],
                            available_at_verified=False,
                        )
                        # Current source schema has no verified historical-availability assertion.
                        # Keep this false; a later client PIT adapter needs an explicit, audited field.
                        app_signals.append(signal)
                        receipts.append(
                            {
                                "application": app,
                                "review_id": event["review_id"],
                                "context_sha256": snapshot_hash(context),
                            }
                        )
                if not app_signals:
                    raise ValueError(f"应用 {app_id} 在最近三个月没有有效 P3 发布凭证")
                signals.extend(app_signals)
        return signals, marks, receipts, market_version

    def market_inputs(self, cur, plan, suffix):
        cur.execute(
            "SELECT result_json FROM task_runs WHERE task_name='market_validation_snapshot' "
            "AND idempotency_key=%s AND status='completed'" + suffix,
            ("market-snapshot:" + plan.snapshot_key,),
        )
        snapshot_row = cur.fetchone()
        if not snapshot_row:
            raise ValueError("可追溯行情快照不存在")
        snapshot = decode(snapshot_row["result_json"])
        if (
            datetime.fromisoformat(snapshot["validation_cutoff_at"].replace("Z", "+00:00"))
            > plan.validation_cutoff_at
        ):
            raise ValueError("行情快照超过验收截止时间")
        return snapshot_marks(snapshot), dataset_hash(snapshot)

    def run(self, plan: StudyPlan, *, execute=False):
        # Same lock as P3 publication; re-read and row-lock inputs in the publishing transaction.
        if execute:
            with self.locked("p3-catalog-publication") as (conn, _):
                result = self._run(conn, plan, execute=True)
                conn.commit()
                return result
        with self._connection() as conn:
            conn.rollback()
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
            result = self._run(conn, plan, execute=False)
            conn.rollback()
            return result

    def _run(self, conn, plan, *, execute):
        signals, marks, receipts, snapshot_sha = self.inputs(conn, plan, lock=execute)
        fingerprint = dataset_hash(
            {
                "version": VERSION,
                "plan": plan.model_dump(mode="json"),
                "receipts": receipts,
                "snapshot_sha256": snapshot_sha,
            }
        )
        key = "p4-study:" + fingerprint
        with conn.cursor() as cur:
            cur.execute("SELECT id,result_json FROM task_runs WHERE idempotency_key=%s", (key,))
            previous = cur.fetchone()
            if previous:
                return {
                    **decode(previous["result_json"]),
                    "run_id": previous["id"],
                    "replayed": True,
                    "writes": 0,
                }
        applications = [
            study_application(
                [s for s in signals if s.application_id == app_id],
                marks,
                plan.calendars[next(s.asset_scope for s in signals if s.application_id == app_id)],
                plan.validation_cutoff_at,
            )
            for app_id in plan.application_ids
        ]
        result = {
            "calculation_version": VERSION,
            "fingerprint": fingerprint,
            "idempotency_key": key,
            "news_start_at": FLOOR.isoformat(),
            "validation_cutoff_at": plan.validation_cutoff_at.isoformat(),
            "applications": applications,
            "unique_source_events": len({s.event_id for s in signals}),
            "application_count": len(applications),
            "llm_requests": 0,
            "tokens": 0,
            "cost_cny": "0",
            "writes": 0,
            "dry_run": not execute,
            "snapshot_sha256": snapshot_sha,
        }
        if not execute:
            return result
        inserted = 0
        with conn.cursor() as cur:
            for app in applications:
                # Horizons remain P3-approved free text. Four diagnostic windows live in metadata;
                # top-level statistics stay NULL: never average different windows together.
                cur.execute(
                    "SELECT id,metadata_json FROM research_signal_evaluation WHERE asset_scope=%s AND instrument_id=%s "
                    "AND factor_id=%s AND target_metric=%s AND horizon=%s AND sample_end=%s FOR UPDATE",
                    (
                        app["asset_scope"],
                        app["instrument_id"],
                        app["factor_id"],
                        app["target_metric"],
                        app["application_horizon"],
                        plan.validation_cutoff_at.astimezone(ZoneInfo("UTC")).replace(tzinfo=None),
                    ),
                )
                old = cur.fetchone()
                if old and decode(old["metadata_json"]).get("p4_fingerprint") != fingerprint:
                    raise ValueError("同一验收截止点已绑定其他输入，禁止覆盖 P4 证据")
                if not old:
                    ids = set.intersection(*[set(w["sample_ids"]) for w in app["windows"].values()])
                    cur.execute(
                        "INSERT INTO research_signal_evaluation "
                        "(asset_scope,instrument_id,factor_id,target_metric,horizon,sample_start,sample_end,sample_count,"
                        "uncertainty_json,eligibility_state,calculation_version,metadata_json) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            app["asset_scope"],
                            app["instrument_id"],
                            app["factor_id"],
                            app["target_metric"],
                            app["application_horizon"],
                            FLOOR.astimezone(ZoneInfo("UTC")).replace(tzinfo=None),
                            plan.validation_cutoff_at.astimezone(ZoneInfo("UTC")).replace(
                                tzinfo=None
                            ),
                            len(ids),
                            json.dumps({"per_window_only": True, "no_qualification_granted": True}),
                            app["eligibility_state"],
                            VERSION,
                            json.dumps({"p4_fingerprint": fingerprint, **app}, ensure_ascii=False),
                        ),
                    )
                    inserted += 1
            result["writes"] = inserted + 1
            cur.execute(
                "INSERT INTO task_runs (task_name,task_type,idempotency_key,status,total_count,processed_count,payload_json,result_json,finished_at) "
                "VALUES (%s,'p4_event_study',%s,'completed',%s,%s,%s,%s,NOW())",
                (
                    self.task_name,
                    key,
                    len(applications),
                    len(applications),
                    json.dumps({"plan": plan.model_dump(mode="json")}),
                    json.dumps(result, ensure_ascii=False),
                ),
            )
            result["run_id"] = cur.lastrowid
        return result
