"""保存预测数据集、测试模型、预测结果和到期评价，按版本追溯输入。"""

from __future__ import annotations

import json
from typing import Any

import pymysql

from backend.common.database import is_missing_table_error
from backend.repositories.base import BaseRepository, RepositoryError, serialize_row


class ForecastPersistenceError(RepositoryError):
    status_code = 409


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


class ResearchForecastRepository(BaseRepository):
    def list_runs(
        self,
        *,
        asset_scope: str | None = None,
        target_key: str | None = None,
        limit: int = 100,
    ) -> tuple[list[dict[str, Any]], bool]:
        """分页查询预测运行记录，保留数据集、模型版本和目标信息。"""
        clauses: list[str] = []
        params: list[Any] = []
        if asset_scope:
            clauses.append("asset_scope=%s")
            params.append(asset_scope)
        if target_key:
            clauses.append("target_key=%s")
            params.append(target_key)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        try:
            with self._connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute(
                        f"""SELECT * FROM research_forecast_run {where}
                              ORDER BY generated_at DESC,id DESC LIMIT %s""",
                        (*params, limit),
                    )
                    rows = [serialize_row(row) or {} for row in cursor.fetchall()]
        except pymysql.ProgrammingError as exc:
            if is_missing_table_error(exc):
                return [], False
            raise
        return rows, True

    def save_dataset(self, payload: dict[str, Any]) -> int:
        """保存带版本的数据集，缺少历史可见时间时禁止登记为正式数据集。"""
        qualification = str(payload["qualification"])
        if qualification == "formal" and payload.get("contains_missing_available_at"):
            raise ForecastPersistenceError("缺少历史available_at的数据集不能登记为正式")
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_forecast_dataset
                       (dataset_version,target_key,qualification,builder_version,data_cutoff_at,
                        sample_count,excluded_count,config_json,limitations_json)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
                    (
                        payload["dataset_version"],
                        payload["target_key"],
                        qualification,
                        payload["builder_version"],
                        payload.get("data_cutoff_at"),
                        payload["sample_count"],
                        payload["excluded_count"],
                        _json(payload.get("config", {})),
                        _json(payload.get("limitations", [])),
                    ),
                )
                dataset_id = int(cursor.lastrowid)
            conn.commit()
        return dataset_id

    def save_model(self, payload: dict[str, Any]) -> int:
        """记录模型版本和来源数据集，开发测试模型只能以测试状态保存。"""
        environment = str(payload["environment"])
        status = str(payload["status"])
        if environment == "development_test" and status != "test_only":
            raise ForecastPersistenceError("开发测试模型必须保持test_only状态")
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_forecast_model
                       (model_version,target_key,dataset_version,model_type,environment,status,
                        config_json,metrics_json,trained_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
                    (
                        payload["model_version"],
                        payload["target_key"],
                        payload["dataset_version"],
                        payload["model_type"],
                        environment,
                        status,
                        _json(payload.get("config", {})),
                        _json(payload.get("metrics", {})),
                        payload["trained_at"],
                    ),
                )
                model_id = int(cursor.lastrowid)
            conn.commit()
        return model_id

    def save_run(self, payload: dict[str, Any]) -> int:
        """校验预测资格与输出字段的对应关系，阻止未校准数值或被拒绝的预测进入结果表。"""
        if any(
            payload.get(k) is not None
            for k in ("probability", "expected_move", "prediction_interval")
        ):
            raise ForecastPersistenceError("数值预测尚无独立校准凭证，禁止保存")
        refused = str(payload["result_state"]) in {
            "insufficient_evidence",
            "signal_conflict",
            "target_not_enabled",
            "system_failed",
            "insufficient_samples",
        }
        if refused and any(
            payload.get(key) is not None
            for key in ("target_direction", "probability", "expected_move", "prediction_interval")
        ):
            raise ForecastPersistenceError("拒绝状态不得保存伪预测值")
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_forecast_run
                       (forecast_version,target_key,asset_scope,instrument_id,target_metric,
                        forecast_horizon,forecast_type,result_state,target_direction,
                        probability_json,expected_move,prediction_interval_json,generated_at,
                        data_cutoff_at,forecast_start_at,forecast_end_at,feature_snapshot_id,
                        dataset_version,model_version,prompt_version,environment,provenance,
                        evidence_json,limitations_json)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                               %s,%s,%s,%s,%s,%s)""",
                    (
                        payload["forecast_version"],
                        payload["target_key"],
                        payload["asset_scope"],
                        payload["instrument_id"],
                        payload["target_metric"],
                        payload["forecast_horizon"],
                        payload["forecast_type"],
                        payload["result_state"],
                        payload.get("target_direction"),
                        _json(payload["probability"])
                        if payload.get("probability") is not None
                        else None,
                        payload.get("expected_move"),
                        _json(payload["prediction_interval"])
                        if payload.get("prediction_interval") is not None
                        else None,
                        payload["generated_at"],
                        payload["data_cutoff_at"],
                        payload.get("forecast_start_at"),
                        payload.get("forecast_end_at"),
                        payload.get("feature_snapshot_id"),
                        payload.get("dataset_version"),
                        payload.get("model_version"),
                        payload.get("prompt_version"),
                        payload["environment"],
                        payload["provenance"],
                        _json(payload.get("evidence", [])),
                        _json(payload.get("limitations", [])),
                    ),
                )
                run_id = int(cursor.lastrowid)
            conn.commit()
        return run_id

    def save_evaluation(self, payload: dict[str, Any]) -> int:
        """保存到期评价及其来源，避免将开发测试结果标为真实历史预测。"""
        if payload["environment"] == "development_test" and payload["provenance"] == "real_time":
            raise ForecastPersistenceError("开发测试评价不能伪装为真实历史时点预测")
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_forecast_evaluation
                       (evaluation_version,target_key,model_version,dataset_version,environment,
                        provenance,total_target_count,evaluated_count,refusal_count,metrics_json,
                        denominators_json,limitations_json,evaluated_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
                    (
                        payload["evaluation_version"],
                        payload["target_key"],
                        payload["model_version"],
                        payload["dataset_version"],
                        payload["environment"],
                        payload["provenance"],
                        payload["total_target_count"],
                        payload["evaluated_count"],
                        payload["refusal_count"],
                        _json(payload.get("metrics", {})),
                        _json(payload.get("denominators", {})),
                        _json(payload.get("limitations", [])),
                        payload["evaluated_at"],
                    ),
                )
                evaluation_id = int(cursor.lastrowid)
            conn.commit()
        return evaluation_id
