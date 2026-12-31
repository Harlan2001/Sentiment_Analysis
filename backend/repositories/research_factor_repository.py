"""管理多资产因子定义、适用范围和事件关联，记录复核与版本变更。"""

from __future__ import annotations

import json
import logging
from typing import Any

import pymysql

from backend.common.database import build_in_placeholders, is_missing_table_error
from backend.factor.research_factor import (
    find_direct_conflicts,
    label_hash,
    match_standard_factor,
    validate_namespace,
    validate_transition,
)
from backend.repositories.base import BaseRepository, RepositoryError, serialize_row

logger = logging.getLogger(__name__)


class ResearchFactorNotFound(RepositoryError):
    status_code = 404


class ResearchFactorConflict(RepositoryError):
    status_code = 409


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


class ResearchFactorRepository(BaseRepository):
    def _load_research_factor_rows(self) -> list[dict[str, Any]]:
        """聚合每个研究因子的资产适用范围及状态，用于目录列表。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT d.id, d.stable_key, d.namespace, d.standard_name, d.category,
                              d.factor_type, d.description, d.version, d.status,
                              GROUP_CONCAT(DISTINCT a.asset_scope ORDER BY a.asset_scope) AS asset_scopes,
                              COUNT(DISTINCT fe.event_id) AS activity_365d,
                              COUNT(DISTINCT CASE WHEN fe.available_at >= DATE_SUB(NOW(), INTERVAL 30 DAY)
                                                 THEN fe.event_id END) AS activity_30d,
                              COUNT(DISTINCT CASE WHEN fe.available_at >= DATE_SUB(NOW(), INTERVAL 7 DAY)
                                                 THEN fe.event_id END) AS activity_7d,
                              MAX(fe.available_at) AS latest_event_at
                         FROM research_factor_definition d
                         LEFT JOIN research_factor_application a ON a.factor_id=d.id
                         LEFT JOIN research_factor_event fe ON fe.factor_id=d.id
                        GROUP BY d.id
                        ORDER BY d.category,d.standard_name"""
                )
                return [serialize_row(row) or {} for row in cursor.fetchall()]

    def _load_legacy_factor_rows(self) -> list[dict[str, Any]]:
        """将旧版因子目录映射为统一列表字段，保留其历史来源。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT f.id, f.code, f.name, f.category, f.factor_type,
                              COUNT(DISTINCT nf.news_id) AS activity_365d,
                              COUNT(DISTINCT CASE WHEN nf.pub_time >= DATE_SUB(NOW(), INTERVAL 30 DAY)
                                                 THEN nf.news_id END) AS activity_30d,
                              COUNT(DISTINCT CASE WHEN nf.pub_time >= DATE_SUB(NOW(), INTERVAL 7 DAY)
                                                 THEN nf.news_id END) AS activity_7d,
                              MAX(nf.pub_time) AS latest_event_at,
                              MAX(fs.sample_size) AS historical_sample_count,
                              MAX(fs.hit_rate) AS historical_hit_rate,
                              MAX(fs.majority_base) AS historical_majority_base
                         FROM factor f LEFT JOIN news_factor nf ON nf.factor_id=f.id
                         LEFT JOIN factor_event_study fs ON fs.factor_code=f.code
                              AND fs.holding_days=5 AND fs.period_label='all'
                        GROUP BY f.id ORDER BY f.category,f.code"""
                )
                return [serialize_row(row) or {} for row in cursor.fetchall()]

    def load_matchable_definitions(self) -> list[dict[str, Any]]:
        """读取正式定义及有效别名，供确定性标准化；候选不会参与匹配。"""

        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT id,stable_key,namespace,standard_name,status
                         FROM research_factor_definition WHERE status='active' AND valid_to IS NULL"""
                )
                definitions = [serialize_row(row) or {} for row in cursor.fetchall()]
                if not definitions:
                    return []
                factor_ids = [int(item["id"]) for item in definitions]
                placeholders = build_in_placeholders(factor_ids)
                cursor.execute(
                    f"""SELECT factor_id,alias_text,fact_state_scope
                          FROM research_factor_alias
                         WHERE factor_id IN ({placeholders}) AND valid_to IS NULL AND alias_type='approved'""",
                    tuple(factor_ids),
                )
                aliases_by_factor: dict[int, list[dict[str, Any]]] = {}
                for row in cursor.fetchall():
                    aliases_by_factor.setdefault(int(row["factor_id"]), []).append(
                        serialize_row(row) or {}
                    )
        for definition in definitions:
            definition["aliases"] = aliases_by_factor.get(int(definition["id"]), [])
        return definitions

    def list_factors(
        self,
        *,
        asset_scope: str | None = None,
        scope_type: str | None = None,
        category: str | None = None,
        keyword: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        """统一读取 P3 定义和旧中国国债因子；旧表只读，不迁移 ID。"""

        try:
            research_rows = self._load_research_factor_rows()
        except pymysql.ProgrammingError as exc:
            if not is_missing_table_error(exc):
                raise
            logger.info("P3 因子研究表尚未部署，统一因子列表仅返回旧中国国债因子")
            research_rows = []
        legacy_rows = self._load_legacy_factor_rows()

        items: list[dict[str, Any]] = []
        for row in research_rows:
            assets = [value for value in str(row.pop("asset_scopes") or "").split(",") if value]
            namespace = str(row.get("namespace") or "public")
            items.append(
                {
                    **row,
                    "id": f"r-{row['id']}",
                    "code": row["stable_key"],
                    "name": row["standard_name"],
                    "scope_type": "public" if namespace == "public" else "asset_specific",
                    "asset_scopes": assets,
                    "source": "p3",
                    "historical_effectiveness": {
                        "status": "insufficient_evidence",
                        "sample_count": 0,
                    },
                }
            )
        for row in legacy_rows:
            sample_count = int(row.pop("historical_sample_count") or 0)
            hit_rate = row.pop("historical_hit_rate")
            majority_base = row.pop("historical_majority_base")
            items.append(
                {
                    **row,
                    "id": row["id"],
                    "stable_key": row["code"],
                    "namespace": "public",
                    "standard_name": row["name"],
                    "version": 1,
                    "status": "active",
                    "scope_type": "public",
                    "asset_scopes": ["cgb"],
                    "source": "legacy",
                    "historical_effectiveness": (
                        {
                            "status": "available",
                            "sample_count": sample_count,
                            "hit_rate": float(hit_rate) if hit_rate is not None else None,
                            "majority_base": float(majority_base)
                            if majority_base is not None
                            else None,
                            "asset_scope": "cgb",
                            "target_metric": "yield",
                            "horizon": "5D",
                        }
                        if sample_count
                        else {"status": "insufficient_evidence", "sample_count": 0}
                    ),
                }
            )

        needle = (keyword or "").strip().casefold()
        return [
            item
            for item in items
            if (not asset_scope or asset_scope in item["asset_scopes"])
            and (not scope_type or item["scope_type"] == scope_type)
            and (not category or item.get("category") == category)
            and (not status or item.get("status") == status)
            and (
                not needle
                or needle
                in f"{item.get('name', '')}{item.get('code', '')}{item.get('namespace', '')}".casefold()
            )
        ]

    def get_factor(self, factor_id: int) -> dict[str, Any] | None:
        """按来源解析因子引用，读取定义、适用关系和复核情况。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM research_factor_definition WHERE id=%s", (factor_id,))
                definition = serialize_row(cursor.fetchone())
                if not definition:
                    return None
                cursor.execute(
                    "SELECT * FROM research_factor_alias WHERE factor_id=%s ORDER BY version DESC,id DESC",
                    (factor_id,),
                )
                aliases = [serialize_row(row) or {} for row in cursor.fetchall()]
                cursor.execute(
                    "SELECT * FROM research_factor_application WHERE factor_id=%s ORDER BY asset_scope,instrument_id,target_metric,horizon",
                    (factor_id,),
                )
                applications = [serialize_row(row) or {} for row in cursor.fetchall()]
                cursor.execute(
                    """SELECT fe.*, e.canonical_title, e.summary AS event_summary, e.fact_state,
                              e.event_time, e.available_at AS event_available_at
                         FROM research_factor_event fe
                         JOIN research_public_event e ON e.id=fe.event_id
                        WHERE fe.factor_id=%s ORDER BY fe.available_at DESC,fe.id DESC LIMIT 100""",
                    (factor_id,),
                )
                events = [serialize_row(row) or {} for row in cursor.fetchall()]
                evidence_ids = sorted(
                    {
                        int(evidence_id)
                        for event in events
                        for evidence_id in (event.get("evidence_ids_json") or [])
                    }
                )
                evidence_by_id: dict[int, dict[str, Any]] = {}
                if evidence_ids:
                    placeholders = build_in_placeholders(evidence_ids)
                    cursor.execute(
                        f"SELECT * FROM research_evidence_item WHERE id IN ({placeholders})",
                        tuple(evidence_ids),
                    )
                    evidence_by_id = {
                        int(row["id"]): serialize_row(row) or {} for row in cursor.fetchall()
                    }
                for event in events:
                    event["evidence"] = [
                        evidence_by_id[evidence_id]
                        for evidence_id in (event.get("evidence_ids_json") or [])
                        if evidence_id in evidence_by_id
                    ]
                cursor.execute(
                    "SELECT * FROM research_factor_lifecycle_event WHERE factor_id=%s ORDER BY effective_at DESC,id DESC",
                    (factor_id,),
                )
                lifecycle = [serialize_row(row) or {} for row in cursor.fetchall()]
                cursor.execute(
                    "SELECT * FROM research_signal_evaluation WHERE factor_id=%s ORDER BY computed_at DESC",
                    (factor_id,),
                )
                evaluations = [serialize_row(row) or {} for row in cursor.fetchall()]
                cursor.execute(
                    """SELECT * FROM research_transmission_relation
                        WHERE source_factor_id=%s OR target_factor_id=%s ORDER BY created_at DESC""",
                    (factor_id, factor_id),
                )
                transmissions = [serialize_row(row) or {} for row in cursor.fetchall()]
        return {
            **definition,
            "id": f"r-{definition['id']}",
            "scope_type": "public" if definition["namespace"] == "public" else "asset_specific",
            "aliases": aliases,
            "applications": applications,
            "events": events,
            "direct_conflicts": find_direct_conflicts(events),
            "lifecycle": lifecycle,
            "historical_effectiveness": evaluations,
            "transmissions": transmissions,
        }

    def upsert_signal_evaluation(self, factor_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        """按 P3 应用键幂等写入 P4 事件研究结果。

        中位数、排除原因、样本与快照引用保存在 ``metadata_json``，复用 P3 已建
        接入表，不为当前可确定字段额外扩表。未经验证的模型样本禁止写入。
        """

        result_type = str(payload.get("result_type") or "")
        if result_type != "event_study":
            raise ResearchFactorConflict("research_signal_evaluation 只保存事件研究结果")
        metadata = dict(payload.get("metadata") or {})
        if metadata.get("contains_unverified_model_output"):
            raise ResearchFactorConflict("未经验证的模型输出不能进入历史有效性统计")
        application_key = (
            payload["asset_scope"],
            payload["instrument_id"],
            payload["target_metric"],
            payload["horizon"],
        )
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT research_eligible,validation_eligible
                         FROM research_factor_application
                        WHERE factor_id=%s AND asset_scope=%s AND instrument_id=%s
                          AND target_metric=%s AND horizon=%s FOR UPDATE""",
                    (factor_id, *application_key),
                )
                application = cursor.fetchone()
                if not application or not application["research_eligible"]:
                    raise ResearchFactorConflict("因子应用键不存在或不允许历史研究")
                state = str(payload["eligibility_state"])
                if state == "formal_validation" and not application["validation_eligible"]:
                    raise ResearchFactorConflict("因子应用尚未开放正式验证")
                metadata.update(
                    result_type=result_type,
                    median_move=payload.get("median_move"),
                    hit_rate_denominator=int(payload.get("hit_rate_denominator") or 0),
                    exclusion_reasons=payload.get("exclusion_reasons") or {},
                    sample_ids=payload.get("sample_ids") or [],
                    data_snapshot_ids=payload.get("data_snapshot_ids") or [],
                    limitations=payload.get("limitations") or [],
                )
                cursor.execute(
                    """INSERT INTO research_signal_evaluation
                           (asset_scope,instrument_id,factor_id,target_metric,horizon,sample_start,
                            sample_end,sample_count,avg_move,hit_rate,majority_base,volatility,
                            uncertainty_json,market_regime,eligibility_state,calculation_version,
                            metadata_json)
                       VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON DUPLICATE KEY UPDATE
                            id=LAST_INSERT_ID(id),sample_start=VALUES(sample_start),
                            sample_count=VALUES(sample_count),avg_move=VALUES(avg_move),
                            hit_rate=VALUES(hit_rate),majority_base=VALUES(majority_base),
                            volatility=VALUES(volatility),uncertainty_json=VALUES(uncertainty_json),
                            market_regime=VALUES(market_regime),eligibility_state=VALUES(eligibility_state),
                            calculation_version=VALUES(calculation_version),metadata_json=VALUES(metadata_json),
                            computed_at=CURRENT_TIMESTAMP(6)""",
                    (
                        *application_key[:2],
                        factor_id,
                        *application_key[2:],
                        payload.get("sample_start"),
                        payload["sample_end"],
                        int(payload.get("sample_count") or 0),
                        payload.get("average_move"),
                        payload.get("hit_rate"),
                        payload.get("majority_base"),
                        payload.get("volatility"),
                        _json(payload.get("uncertainty") or {}),
                        payload.get("market_regime"),
                        state,
                        payload["calculation_version"],
                        _json(metadata),
                    ),
                )
                evaluation_id = int(cursor.lastrowid)
                cursor.execute(
                    "SELECT * FROM research_signal_evaluation WHERE id=%s", (evaluation_id,)
                )
                result = serialize_row(cursor.fetchone()) or {}
            conn.commit()
        return result

    def create_candidate_from_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        """幂等保存原始标签；未知标签创建 candidate，绝不直接发布。"""

        payload = dict(payload)
        raw_label = str(payload["raw_factor_label"]).strip()
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT fact_state,event_time,available_at FROM research_public_event WHERE id=%s",
                    (payload["event_id"],),
                )
                event = cursor.fetchone()
                if not event:
                    raise ResearchFactorNotFound("公共事件不存在")
                payload["fact_state"] = event["fact_state"]
                payload["event_time"] = event["event_time"]
                payload["available_at"] = event["available_at"]
                if payload.get("impact_assessment_id") is not None:
                    cursor.execute(
                        """SELECT asset_scope,instrument_id,target_metric,target_direction,market_effect,
                                  horizon,strength,confidence,reason,evidence_ids_json
                             FROM research_event_impact WHERE id=%s AND event_id=%s AND is_current=1""",
                        (payload["impact_assessment_id"], payload["event_id"]),
                    )
                    impact = serialize_row(cursor.fetchone())
                    if not impact:
                        raise ResearchFactorConflict("资产影响不存在、已过期或不属于该公共事件")
                    payload.update(
                        asset_scope=impact["asset_scope"],
                        instrument_id=impact["instrument_id"],
                        target_metric=impact["target_metric"],
                        target_direction=impact["target_direction"],
                        market_effect=impact["market_effect"],
                        horizon=impact["horizon"],
                        strength=impact["strength"],
                        confidence=impact["confidence"],
                        driver=impact["reason"],
                        evidence_ids=impact.get("evidence_ids_json") or [],
                    )
                evidence_ids = [int(item) for item in payload.get("evidence_ids", [])]
                if evidence_ids:
                    placeholders = build_in_placeholders(evidence_ids)
                    cursor.execute(
                        f"""SELECT COUNT(DISTINCT evidence_id) AS matched
                              FROM research_event_evidence_link
                             WHERE event_id=%s AND evidence_id IN ({placeholders})""",
                        (payload["event_id"], *evidence_ids),
                    )
                    if int(cursor.fetchone()["matched"] or 0) != len(set(evidence_ids)):
                        raise ResearchFactorConflict("因子提取引用了未关联到公共事件的证据")
                from backend.repositories.factor_pipeline_repository import FactorPipelineRepository

                validate_namespace(payload["namespace"], payload["asset_scope"])
                mapping = match_standard_factor(
                    raw_label,
                    fact_state=event["fact_state"],
                    asset_scope=payload["asset_scope"],
                    definitions=FactorPipelineRepository.catalog(conn),
                )
                if mapping.state == "ambiguous":
                    raise ResearchFactorConflict("正式定义或别名存在歧义，不能另建候选")
                payload.update(mapping_state=mapping.state, mapping_basis=mapping.mapping_basis)
                factor_id = mapping.factor_id
                if factor_id is None:
                    stable_key = f"candidate.{label_hash(raw_label)[:24]}"
                    cursor.execute(
                        """INSERT INTO research_factor_definition
                               (stable_key,namespace,standard_name,category,factor_type,description,version,status)
                           VALUES (%s,%s,%s,%s,%s,%s,1,'candidate')
                           ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
                        (
                            stable_key,
                            payload["namespace"],
                            raw_label,
                            payload["raw_category"],
                            payload.get("factor_type", "conceptual"),
                            payload.get("driver"),
                        ),
                    )
                    factor_id = int(cursor.lastrowid)
                cursor.execute(
                    """INSERT INTO research_factor_event
                           (event_id,impact_assessment_id,factor_id,raw_factor_label,raw_label_hash,
                            raw_category,fact_state,mapping_state,mapping_basis,mapping_version,
                            asset_scope,instrument_id,target_metric,target_direction,market_effect,horizon,
                            strength,confidence,driver,model_name,prompt_version,evidence_ids_json,
                            event_time,available_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id), mapping_basis=VALUES(mapping_basis)""",
                    (
                        payload["event_id"],
                        payload.get("impact_assessment_id"),
                        factor_id,
                        raw_label,
                        label_hash(raw_label),
                        payload["raw_category"],
                        payload["fact_state"],
                        payload.get("mapping_state", "candidate"),
                        payload["mapping_basis"],
                        payload.get("mapping_version", "p3-v1"),
                        payload["asset_scope"],
                        payload.get("instrument_id", "ALL"),
                        payload["target_metric"],
                        payload.get("target_direction"),
                        payload.get("market_effect"),
                        payload["horizon"],
                        payload.get("strength"),
                        payload.get("confidence"),
                        payload.get("driver"),
                        payload["model_name"],
                        payload["prompt_version"],
                        _json(payload.get("evidence_ids", [])),
                        payload.get("event_time"),
                        payload["available_at"],
                    ),
                )
                extraction_id = int(cursor.lastrowid)
                cursor.execute("SELECT * FROM research_factor_event WHERE id=%s", (extraction_id,))
                row = cursor.fetchone()
            conn.commit()
        return serialize_row(row) or {}

    def save_review(
        self,
        factor_id: int,
        extraction_id: int,
        *,
        isolated_input: dict[str, Any],
        decision: dict[str, Any],
        program_checks: dict[str, Any],
        reviewer_model: str,
        prompt_version: str,
    ) -> dict[str, Any]:
        """核对复核意见对应的提取结果和因子，保存意见供后续独立校验。"""
        # 此处仅记录提交的意见，发布由服务端独立复核并在事务中核对当前事件分析版本。
        from backend.factor.research_factor import validate_review_decision

        valid, errors = validate_review_decision(decision)
        if not valid:
            raise ResearchFactorConflict("; ".join(errors))
        checks = {
            "passed": False,
            "errors": ["submitted review is audit-only; server pipeline required"],
        }
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id FROM research_factor_event WHERE id=%s AND factor_id=%s",
                    (extraction_id, factor_id),
                )
                if not cursor.fetchone():
                    raise ResearchFactorConflict("审核与提取/因子不对应")
                cursor.execute(
                    """INSERT INTO research_factor_review_run
                    (factor_id,extraction_id,review_status,isolated_input_json,decision_json,
                     evidence_ids_json,conflict_json,program_checks_json,reviewer_model,prompt_version)
                    VALUES (%s,%s,%s,%s,%s,%s,'[]',%s,%s,%s)""",
                    (
                        factor_id,
                        extraction_id,
                        decision["outcome"],
                        _json(isolated_input),
                        _json(decision),
                        _json(decision.get("evidence_ids", [])),
                        _json(checks),
                        reviewer_model,
                        prompt_version,
                    ),
                )
                cursor.execute(
                    "SELECT * FROM research_factor_review_run WHERE id=%s", (cursor.lastrowid,)
                )
                row = cursor.fetchone()
            conn.commit()
        return serialize_row(row) or {}

    def change_status(
        self,
        factor_id: int,
        target: str,
        *,
        reason: str,
        evidence_ids: list[int],
        actor: str,
        merged_into_factor_id: int | None = None,
    ) -> dict[str, Any]:
        """锁定当前因子并验证允许的状态变更，同时保存变更依据。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT status,version FROM research_factor_definition WHERE id=%s FOR UPDATE",
                    (factor_id,),
                )
                current = cursor.fetchone()
                if not current:
                    raise ResearchFactorNotFound("因子不存在")
                validate_transition(
                    current["status"], target, merged_into_factor_id=merged_into_factor_id
                )
                cursor.execute(
                    """UPDATE research_factor_definition
                          SET status=%s,merged_into_factor_id=%s,version=version+1 WHERE id=%s""",
                    (target, merged_into_factor_id, factor_id),
                )
                cursor.execute(
                    """INSERT INTO research_factor_lifecycle_event
                           (factor_id,from_status,to_status,reason,evidence_ids_json,effective_at,version,actor,impact_scope_json)
                       VALUES (%s,%s,%s,%s,%s,NOW(6),%s,%s,%s)""",
                    (
                        factor_id,
                        current["status"],
                        target,
                        reason,
                        _json(evidence_ids),
                        int(current["version"]) + 1,
                        actor,
                        _json({"merged_into_factor_id": merged_into_factor_id}),
                    ),
                )
            conn.commit()
        result = self.get_factor(factor_id)
        if not result:
            raise ResearchFactorNotFound("状态变更后未找到因子")
        return result

    def upsert_application(self, factor_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        """校验因子与资产的适用关系。研究登记阶段不授予预测、策略或正式验证资格。"""
        if any(
            payload.get(key)
            for key in ["validation_eligible", "forecast_eligible", "strategy_eligible"]
        ):
            raise ResearchFactorConflict("P3 不授予验证、预测或策略资格；必须经后续正式门控")
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT id,research_eligible,updated_by FROM research_factor_application
                    WHERE factor_id=%s AND asset_scope=%s AND instrument_id=%s AND target_metric=%s AND horizon=%s
                    FOR UPDATE""",
                    (
                        factor_id,
                        payload["asset_scope"],
                        payload.get("instrument_id", "ALL"),
                        payload["target_metric"],
                        payload["horizon"],
                    ),
                )
                existing = cursor.fetchone()
                if not existing or not str(existing["updated_by"]).startswith("p3-pipeline:"):
                    raise ResearchFactorConflict(
                        "应用只能由独立 reviewer 与程序双门通过的流水线生成"
                    )
                if payload.get("research_eligible", True) and not existing["research_eligible"]:
                    raise ResearchFactorConflict("恢复研究资格需要重新运行独立流水线")
                marker = "p3-event:" + existing["updated_by"][len("p3-pipeline:") :]
                cursor.execute(
                    "SELECT result_json FROM task_runs WHERE task_name='factor_event_publication' AND status='completed' AND idempotency_key=%s",
                    (marker,),
                )
                proof = cursor.fetchone()
                records = json.loads(proof["result_json"]).get("records", []) if proof else []
                if not any(
                    r.get("application_id") == existing["id"]
                    and r.get("outcome") == "approved"
                    and r.get("checks", {}).get("passed")
                    for r in records
                ):
                    raise ResearchFactorConflict("找不到服务端双门发布证明")
                cursor.execute(
                    "SELECT status FROM research_factor_definition WHERE id=%s", (factor_id,)
                )
                factor = cursor.fetchone()
                if not factor:
                    raise ResearchFactorNotFound("因子不存在")
                if factor["status"] not in {"active", "dormant", "watch", "paused"}:
                    raise ResearchFactorConflict(
                        "候选、拒绝、合并或退休因子不能获得正式资产应用资格"
                    )
                cursor.execute(
                    """INSERT INTO research_factor_application
                           (factor_id,asset_scope,instrument_id,target_metric,horizon,application_status,
                            research_eligible,validation_eligible,forecast_eligible,strategy_eligible,
                            limitations_json,evidence_ids_json,updated_by)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id),application_status=VALUES(application_status),
                            research_eligible=VALUES(research_eligible),validation_eligible=VALUES(validation_eligible),
                            forecast_eligible=VALUES(forecast_eligible),strategy_eligible=VALUES(strategy_eligible),
                            limitations_json=VALUES(limitations_json),evidence_ids_json=VALUES(evidence_ids_json),
                            updated_by=VALUES(updated_by)""",
                    (
                        factor_id,
                        payload["asset_scope"],
                        payload.get("instrument_id", "ALL"),
                        payload["target_metric"],
                        payload["horizon"],
                        payload["application_status"],
                        payload.get("research_eligible", True),
                        payload.get("validation_eligible", False),
                        payload.get("forecast_eligible", False),
                        payload.get("strategy_eligible", False),
                        _json(payload.get("limitations", [])),
                        _json(payload.get("evidence_ids", [])),
                        existing["updated_by"],
                    ),
                )
                app_id = int(cursor.lastrowid)
                cursor.execute("SELECT * FROM research_factor_application WHERE id=%s", (app_id,))
                row = cursor.fetchone()
            conn.commit()
        return serialize_row(row) or {}

    def add_transmission(self, factor_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        """核对因子和跨资产传导规则，保存关系类型、推断方式及验证状态。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id FROM research_factor_definition WHERE id=%s", (factor_id,)
                )
                if not cursor.fetchone():
                    raise ResearchFactorNotFound("因子不存在")
                cursor.execute(
                    """INSERT INTO research_transmission_relation
                           (event_id,source_factor_id,target_factor_id,source_asset_scope,source_metric,
                            target_asset_scope,target_metric,relation_type,inference_type,mechanism,horizon,
                            conditions_json,evidence_ids_json,uncertainty,validation_status)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (
                        payload.get("event_id"),
                        factor_id,
                        payload.get("target_factor_id"),
                        payload["source_asset_scope"],
                        payload["source_metric"],
                        payload["target_asset_scope"],
                        payload["target_metric"],
                        payload["relation_type"],
                        payload["inference_type"],
                        payload["mechanism"],
                        payload["horizon"],
                        _json(payload.get("conditions", [])),
                        _json(payload.get("evidence_ids", [])),
                        payload.get("uncertainty"),
                        payload["validation_status"],
                    ),
                )
                relation_id = int(cursor.lastrowid)
                cursor.execute(
                    "SELECT * FROM research_transmission_relation WHERE id=%s", (relation_id,)
                )
                row = cursor.fetchone()
            conn.commit()
        return serialize_row(row) or {}
