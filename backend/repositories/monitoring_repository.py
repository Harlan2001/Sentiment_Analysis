"""版本化监测规则、评价事实和站内研究提醒持久化。"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from backend.monitoring.contracts import (
    MonitoringDecision,
    MonitoringObservation,
    MonitoringRuleSpec,
)
from backend.monitoring.service import alert_disposition
from backend.repositories.base import serialize_row
from backend.repositories.workbench_repository import (
    WorkbenchNotFoundError,
    WorkbenchRepository,
)


def _serialize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [serialize_row(row) or {} for row in rows]


class MonitoringRepository(WorkbenchRepository):
    """所有查询都以 ``owner_username`` 隔离账号数据。"""

    @staticmethod
    def _version_values(spec: MonitoringRuleSpec) -> tuple[Any, ...]:
        """按监控规则版本表的列顺序展开条件、数据时效和通知冷却参数。"""
        return (
            spec.asset_type,
            spec.instrument_id,
            spec.metric_key,
            spec.condition_type.value,
            spec.operator.value if spec.operator else None,
            spec.threshold_value,
            spec.threshold_unit,
            spec.data_source,
            spec.source_frequency_seconds,
            spec.check_frequency_seconds,
            spec.maximum_data_age_seconds,
            spec.user_timezone,
            spec.cooldown_seconds,
            spec.enabled,
        )

    def list_rules(self, username: str, *, enabled: bool | None = None) -> list[dict[str, Any]]:
        """按用户和可选筛选条件读取当前有效的监测规则。"""
        enabled_clause = "" if enabled is None else " AND v.enabled = %s"
        params: tuple[Any, ...] = (username,) if enabled is None else (username, enabled)
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""SELECT r.id, r.watchlist_item_id, r.current_version, r.created_at, r.updated_at,
                               v.asset_type, v.instrument_id, v.metric_key, v.condition_type,
                               v.operator, v.threshold_value, v.threshold_unit, v.data_source,
                               v.source_frequency_seconds, v.check_frequency_seconds,
                               v.maximum_data_age_seconds, v.user_timezone, v.cooldown_seconds,
                               v.enabled, v.created_at AS version_created_at
                        FROM workbench_monitoring_rules r
                        INNER JOIN workbench_monitoring_rule_versions v
                          ON v.rule_id = r.id AND v.version = r.current_version
                        WHERE r.owner_username = %s AND r.deleted_at IS NULL{enabled_clause}
                        ORDER BY r.updated_at DESC, r.id DESC""",  # noqa: S608 -- 可选条件来自固定 SQL 片段
                    params,
                )
                rows = cursor.fetchall()
        return _serialize_rows(rows)

    def get_rule(self, username: str, rule_id: str) -> dict[str, Any]:
        """查询用户可见的指定监测规则，读取当前规则版本及参数。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT r.id, r.watchlist_item_id, r.current_version, r.created_at, r.updated_at,
                              v.asset_type, v.instrument_id, v.metric_key, v.condition_type,
                              v.operator, v.threshold_value, v.threshold_unit, v.data_source,
                              v.source_frequency_seconds, v.check_frequency_seconds,
                              v.maximum_data_age_seconds, v.user_timezone, v.cooldown_seconds,
                              v.enabled, v.created_at AS version_created_at
                       FROM workbench_monitoring_rules r
                       INNER JOIN workbench_monitoring_rule_versions v
                         ON v.rule_id = r.id AND v.version = r.current_version
                       WHERE r.id = %s AND r.owner_username = %s AND r.deleted_at IS NULL""",
                    (rule_id, username),
                )
                row = cursor.fetchone()
        if not row:
            raise WorkbenchNotFoundError("监测规则不存在或无权操作")
        return serialize_row(row) or {}

    def create_rule(
        self,
        username: str,
        watchlist_item_id: str,
        spec: MonitoringRuleSpec,
    ) -> dict[str, Any]:
        """先锁定并核对关注项归属，再保存规则和初始版本。"""
        rule_id = str(uuid.uuid4())
        version_id = str(uuid.uuid4())
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT id FROM workbench_watchlist_items
                       WHERE id = %s AND owner_username = %s AND deleted_at IS NULL FOR UPDATE""",
                    (watchlist_item_id, username),
                )
                if not cursor.fetchone():
                    raise WorkbenchNotFoundError("关注项不存在或无权操作")
                cursor.execute(
                    """INSERT INTO workbench_monitoring_rules
                         (id, owner_username, watchlist_item_id, current_version)
                       VALUES (%s, %s, %s, 1)""",
                    (rule_id, username, watchlist_item_id),
                )
                cursor.execute(
                    """INSERT INTO workbench_monitoring_rule_versions
                         (id, rule_id, version, asset_type, instrument_id, metric_key,
                          condition_type, operator, threshold_value, threshold_unit, data_source,
                          source_frequency_seconds, check_frequency_seconds, maximum_data_age_seconds,
                          user_timezone, cooldown_seconds, enabled)
                       VALUES (%s, %s, 1, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (version_id, rule_id, *self._version_values(spec)),
                )
            conn.commit()
        return self.get_rule(username, rule_id)

    def revise_rule(self, username: str, rule_id: str, spec: MonitoringRuleSpec) -> dict[str, Any]:
        """修改前锁定现行规则，保存新版本并保留已有评价对应的历史配置。"""
        version_id = str(uuid.uuid4())
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT current_version FROM workbench_monitoring_rules
                       WHERE id = %s AND owner_username = %s AND deleted_at IS NULL FOR UPDATE""",
                    (rule_id, username),
                )
                row = cursor.fetchone()
                if not row:
                    raise WorkbenchNotFoundError("监测规则不存在或无权操作")
                version = int(row["current_version"]) + 1
                cursor.execute(
                    """INSERT INTO workbench_monitoring_rule_versions
                         (id, rule_id, version, asset_type, instrument_id, metric_key,
                          condition_type, operator, threshold_value, threshold_unit, data_source,
                          source_frequency_seconds, check_frequency_seconds, maximum_data_age_seconds,
                          user_timezone, cooldown_seconds, enabled)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (version_id, rule_id, version, *self._version_values(spec)),
                )
                cursor.execute(
                    """UPDATE workbench_monitoring_rules
                       SET current_version = %s, updated_at = CURRENT_TIMESTAMP(6)
                       WHERE id = %s""",
                    (version, rule_id),
                )
            conn.commit()
        return self.get_rule(username, rule_id)

    def record_evaluation(
        self,
        username: str,
        rule: dict[str, Any],
        observation: MonitoringObservation,
        decision: MonitoringDecision,
    ) -> dict[str, Any]:
        """锁定规则并核对版本，在同一事务中记录评价、处理重复触发并生成提醒。"""
        evaluation_id = str(uuid.uuid4())
        alert_id: str | None = None
        disposition = decision.status
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT current_version FROM workbench_monitoring_rules
                       WHERE id = %s AND owner_username = %s AND deleted_at IS NULL FOR UPDATE""",
                    (rule["id"], username),
                )
                current = cursor.fetchone()
                if not current:
                    raise WorkbenchNotFoundError("监测规则不存在或无权操作")
                if int(current["current_version"]) != int(rule["current_version"]):
                    raise WorkbenchNotFoundError("规则版本已变化，请按最新版本重新评价")
                duplicate = None
                latest = None
                if decision.matched:
                    cursor.execute(
                        """SELECT id FROM workbench_research_alerts
                           WHERE owner_username = %s AND rule_id = %s AND dedupe_key = %s""",
                        (username, rule["id"], decision.dedupe_key),
                    )
                    duplicate = cursor.fetchone()
                    if duplicate:
                        alert_id = duplicate["id"]
                    elif int(rule["cooldown_seconds"]) > 0:
                        cursor.execute(
                            """SELECT id, triggered_at FROM workbench_research_alerts
                               WHERE owner_username = %s AND rule_id = %s
                               ORDER BY triggered_at DESC LIMIT 1""",
                            (username, rule["id"]),
                        )
                        latest = cursor.fetchone()
                disposition = alert_disposition(
                    decision,
                    duplicate_exists=duplicate is not None,
                    latest_triggered_at=latest["triggered_at"] if latest else None,
                    evaluated_at=observation.evaluated_at,
                    cooldown_seconds=int(rule["cooldown_seconds"]),
                )
                cursor.execute(
                    """INSERT INTO workbench_monitoring_evaluations
                         (id, owner_username, rule_id, rule_version, dedupe_key, eligible, matched,
                          disposition, observed_value, comparison_value, data_at, acquired_at,
                          evaluated_at, source_record_id, reason)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (
                        evaluation_id, username, rule["id"], rule["current_version"],
                        decision.dedupe_key, decision.eligible, decision.matched, disposition,
                        observation.observed_value, decision.comparison_value,
                        observation.data_at, observation.acquired_at, observation.evaluated_at,
                        observation.source_record_id, decision.reason,
                    ),
                )
                if decision.matched and disposition == "matched":
                    alert_id = str(uuid.uuid4())
                    cursor.execute(
                        """INSERT INTO workbench_research_alerts
                             (id, owner_username, rule_id, rule_version, evaluation_id, dedupe_key,
                              observed_value, comparison_value, data_source, data_at, acquired_at,
                              evaluated_at, triggered_at, source_record_id, status, detail_url)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'unread', %s)""",
                        (
                            alert_id, username, rule["id"], rule["current_version"], evaluation_id,
                            decision.dedupe_key, observation.observed_value, decision.comparison_value,
                            rule["data_source"], observation.data_at, observation.acquired_at,
                            observation.evaluated_at, observation.evaluated_at,
                            observation.source_record_id, f"/watchlist?rule_id={rule['id']}",
                        ),
                    )
            conn.commit()
        return {
            "evaluation_id": evaluation_id,
            "alert_id": alert_id,
            "disposition": disposition,
            "decision": decision.model_dump(mode="json"),
        }

    def list_alerts(self, username: str, *, status: str | None = None) -> list[dict[str, Any]]:
        """按用户和筛选条件列出提醒，按触发时间及编号倒序排列。"""
        status_clause = "" if status is None else " AND a.status = %s"
        params: tuple[Any, ...] = (username,) if status is None else (username, status)
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""SELECT a.*, v.asset_type, v.instrument_id, v.metric_key,
                               v.condition_type, v.operator, v.threshold_value, v.threshold_unit
                        FROM workbench_research_alerts a
                        INNER JOIN workbench_monitoring_rule_versions v
                          ON v.rule_id = a.rule_id AND v.version = a.rule_version
                        WHERE a.owner_username = %s{status_clause}
                        ORDER BY a.triggered_at DESC, a.id DESC""",  # noqa: S608 -- 可选条件来自固定 SQL 片段
                    params,
                )
                rows = cursor.fetchall()
        return _serialize_rows(rows)

    def mark_alert_read(self, username: str, alert_id: str) -> dict[str, Any]:
        """只更新当前用户对应提醒的已读状态。"""
        read_at = datetime.now(timezone.utc)
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """UPDATE workbench_research_alerts SET status = 'read', read_at = %s
                       WHERE id = %s AND owner_username = %s""",
                    (read_at, alert_id, username),
                )
                if cursor.rowcount != 1:
                    raise WorkbenchNotFoundError("研究提醒不存在或无权操作")
            conn.commit()
        return {"id": alert_id, "status": "read", "read_at": read_at.isoformat()}
