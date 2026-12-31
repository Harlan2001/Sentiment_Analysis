"""依据当前事件研究版本，在同一事务中保存测试用预测数据集、准入结果和模型。"""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from backend.repositories.analysis_batch_repository import decode
from backend.repositories.event_study_repository import EventStudyRepository, StudyPlan
from backend.research.event_study import dataset_hash
from backend.research.forecast.admission import (
    ASSETS,
    FLOOR,
    MINIMUM,
    VERSION,
    qualify_target,
    samples_for_target,
)
from backend.research.forecast.registry import REGISTRY_VERSION, ForecastCapabilityRegistry


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


class ForecastAdmissionRepository(EventStudyRepository):
    def targets(self):
        return ForecastCapabilityRegistry().list()

    def run(self, plan: StudyPlan, *, execute=False):
        """预览和发布共用准入检查，仅在执行模式中提交数据集和模型记录。"""
        if execute:
            with self.locked("p3-catalog-publication") as (conn, _):
                result = self._admit(conn, plan, execute=True)
                conn.commit()
                return result
        with self._connection() as conn:
            conn.rollback()
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
            result = self._admit(conn, plan, execute=False)
            conn.rollback()
            return result

    def _admit(self, conn, plan, *, execute):
        """核对持久化的事件研究凭据，按目标构建数据集和准入记录，已处理的输入直接重放。"""
        signals, marks, _, snapshot_sha = self.inputs(conn, plan, lock=execute)
        p4 = EventStudyRepository._run(self, conn, plan, execute=False)
        if not p4.get("replayed"):
            raise ValueError("P5 必须引用已持久化且 current 的 P4 凭证，不能使用临时统计")
        targets = self.targets()
        fp = dataset_hash(
            {
                "version": VERSION,
                "p4": p4["fingerprint"],
                "snapshot": snapshot_sha,
                "registry": [t.model_dump(mode="json") for t in targets],
                "minimum": MINIMUM,
                "embargo_days": 1,
            }
        )
        key = "p5-admission:" + fp
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id,result_json FROM task_runs WHERE task_name='forecast_admission' AND idempotency_key=%s",
                (key,),
            )
            old = cur.fetchone()
            if old:
                return {
                    **decode(old["result_json"]),
                    "run_id": old["id"],
                    "writes": 0,
                    "dry_run": not execute,
                    "replayed": True,
                }
        versions = []
        datasets = []
        for target in targets:
            samples, diagnostics = samples_for_target(
                target,
                signals,
                marks,
                plan.calendars[ASSETS[target.asset_scope]],
                plan.validation_cutoff_at,
                p4,
            )
            version_fp = dataset_hash({"batch": fp, "target": target.target_key})
            result = qualify_target(
                target,
                samples,
                diagnostics,
                cutoff=plan.validation_cutoff_at,
                fingerprint=version_fp,
            )
            result["generated_at"] = datetime.now(ZoneInfo("UTC")).isoformat()
            versions.append(result)
            datasets.append(
                {
                    "version": result["dataset_version"],
                    "target_key": target.target_key,
                    "samples": [s.model_dump(mode="json") for s in samples],
                }
            )
        output = {
            "version": VERSION,
            "registry_version": REGISTRY_VERSION,
            "fingerprint": fp,
            "p4_fingerprint": p4["fingerprint"],
            "news_start_at": FLOOR.isoformat(),
            "validation_cutoff_at": plan.validation_cutoff_at.isoformat(),
            "target_count": len(targets),
            "instrument_count": len({t.instrument_id for t in targets}),
            "trained_models": sum(r["model"] is not None for r in versions),
            "versions": versions,
            "writes": 0,
            "dry_run": not execute,
            "llm_requests": 0,
            "tokens": 0,
            "cost_cny": "0",
        }
        if not execute:
            return output
        stamp = plan.validation_cutoff_at.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        with conn.cursor() as cur:
            for result, dataset in zip(versions, datasets, strict=True):
                q = result["qualification"]
                cur.execute(
                    "INSERT INTO research_forecast_dataset (dataset_version,target_key,qualification,builder_version,data_cutoff_at,sample_count,excluded_count,config_json,limitations_json) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        dataset["version"],
                        dataset["target_key"],
                        "ineligible" if result["model"] is None else "development_test",
                        VERSION,
                        stamp,
                        q["eligible_count"],
                        q["candidate_count"] - q["eligible_count"],
                        encoded(
                            {
                                "p5_fingerprint": fp,
                                "qualification": q,
                                "samples": dataset["samples"],
                            }
                        ),
                        encoded(["Fixed recent snapshot; not a formal model assessment"]),
                    ),
                )
                if result["model"]:
                    model = result["model"]
                    cur.execute(
                        "INSERT INTO research_forecast_model (model_version,target_key,dataset_version,model_type,environment,status,config_json,metrics_json,trained_at) VALUES (%s,%s,%s,%s,'development_test','test_only',%s,'{}',%s)",
                        (
                            model["model_version"],
                            model["target_key"],
                            model["dataset_version"],
                            model["model_type"],
                            encoded(model),
                            datetime.fromisoformat(model["trained_at"])
                            .astimezone(ZoneInfo("UTC"))
                            .replace(tzinfo=None),
                        ),
                    )
                columns = [
                    "forecast_version",
                    "target_key",
                    "asset_scope",
                    "instrument_id",
                    "target_metric",
                    "forecast_horizon",
                    "forecast_type",
                    "result_state",
                    "target_direction",
                    "generated_at",
                    "data_cutoff_at",
                    "dataset_version",
                    "model_version",
                    "environment",
                    "provenance",
                    "evidence_json",
                    "limitations_json",
                ]
                values = [result[k] for k in columns[:9]] + [
                    datetime.fromisoformat(result["generated_at"]).replace(tzinfo=None),
                    stamp,
                    result["dataset_version"],
                    result["model_version"],
                    "development_test",
                    "back_simulated",
                    encoded(
                        [
                            {
                                "p5_fingerprint": fp,
                                "p4_fingerprint": p4["fingerprint"],
                                "registry_version": REGISTRY_VERSION,
                                "qualification": q,
                                "reason": result["reason"],
                                "recovery_conditions": result["recovery_conditions"],
                                "diagnostics": result["diagnostics"],
                            }
                        ]
                    ),
                    encoded(
                        [
                            "Test/replayed research only; no calibrated numerical forecast",
                            "No formal accuracy claim or P6/P7 qualification",
                        ]
                    ),
                ]
                cur.execute(
                    "INSERT INTO research_forecast_run ("
                    + ",".join(columns)
                    + ") VALUES ("
                    + ",".join(["%s"] * len(values))
                    + ")",
                    tuple(values),
                )
            output["writes"] = len(versions) * 2 + output["trained_models"] + 1
            cur.execute(
                "INSERT INTO task_runs (task_name,task_type,idempotency_key,status,total_count,processed_count,payload_json,result_json,finished_at) VALUES ('forecast_admission','p5_test',%s,'completed',%s,%s,%s,%s,NOW())",
                (
                    key,
                    len(versions),
                    len(versions),
                    encoded({"p4_plan": plan.model_dump(mode="json")}),
                    encoded(output),
                ),
            )
            output["run_id"] = cur.lastrowid
        return output
