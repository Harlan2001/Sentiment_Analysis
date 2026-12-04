"""Persistence for P7 business strategy versions and technical attempts."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.repositories.base import BaseRepository, json_default, serialize_row
from backend.strategy.p7_contracts import BacktestAssessment, BacktestEvidence, StrategyRequirement


class StrategyResearchRepository(BaseRepository):
    def create_requirement(self, owner: str, requirement: StrategyRequirement) -> dict[str, Any]:
        payload = requirement.model_dump(mode="json")
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_strategy_requirements
                       (owner_username,name,instrument_code,asset_scope,status,current_business_version,requirement_json)
                       VALUES (%s,%s,%s,%s,'draft',0,%s)""",
                    (owner, requirement.name, requirement.instrument_code, requirement.asset_scope,
                     json.dumps(payload, ensure_ascii=False, default=json_default)),
                )
                requirement_id = int(cursor.lastrowid)
            conn.commit()
        return self.get_requirement(owner, requirement_id) or {}

    def get_requirement(self, owner: str, requirement_id: int) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM research_strategy_requirements WHERE id=%s AND owner_username=%s",
                    (requirement_id, owner),
                )
                row = cursor.fetchone()
        return serialize_row(row) if row else None

    def save_intelligence_package(self, owner: str, requirement_id: int, package: dict[str, Any]) -> dict[str, Any]:
        package_id = str(uuid.uuid4())
        data_cutoff = datetime.fromisoformat(str(package["data_cutoff"]).replace("Z", "+00:00"))
        if data_cutoff.tzinfo is not None:
            data_cutoff = data_cutoff.astimezone(timezone.utc).replace(tzinfo=None)
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_strategy_intelligence_packages
                       (id,owner_username,requirement_id,package_version,data_cutoff,package_json)
                       VALUES (%s,%s,%s,%s,%s,%s)""",
                    (package_id, owner, requirement_id, package["package_version"], data_cutoff,
                     json.dumps(package, ensure_ascii=False, default=json_default)),
                )
            conn.commit()
        return {"id": package_id, **package}

    def get_intelligence_package(
        self, owner: str, requirement_id: int, package_version: str
    ) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT * FROM research_strategy_intelligence_packages
                       WHERE owner_username=%s AND requirement_id=%s AND package_version=%s""",
                    (owner, requirement_id, package_version),
                )
                row = cursor.fetchone()
        return serialize_row(row) if row else None

    def list_versions(self, owner: str, requirement_id: int) -> list[dict[str, Any]]:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT * FROM research_strategy_versions
                       WHERE owner_username=%s AND requirement_id=%s
                       ORDER BY business_version DESC""",
                    (owner, requirement_id),
                )
                rows = cursor.fetchall()
        return [serialize_row(row) for row in rows]

    def create_version(
        self,
        owner: str,
        requirement_id: int,
        *,
        package_version: str,
        content_hash: str,
        code: str,
        code_review_state: str,
        code_review_details: list[str],
        confirmed: bool,
    ) -> dict[str, Any]:
        version_id = str(uuid.uuid4())
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT current_business_version FROM research_strategy_requirements
                       WHERE id=%s AND owner_username=%s FOR UPDATE""",
                    (requirement_id, owner),
                )
                row = cursor.fetchone()
                if not row:
                    raise LookupError("strategy requirement not found")
                business_version = int(row["current_business_version"]) + 1
                artifact = {
                    "requirement_id": requirement_id,
                    "package_version": package_version,
                    "business_version": business_version,
                    "content_hash": content_hash,
                    "code_review_state": code_review_state,
                    "code_review_details": code_review_details,
                    "lifecycle_state": "confirmed" if confirmed else "draft",
                }
                cursor.execute(
                    """INSERT INTO research_strategy_versions
                       (id,owner_username,requirement_id,business_version,content_hash,intelligence_package_version,
                        code,code_review_state,artifact_json,lifecycle_state,confirmed_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,IF(%s,CURRENT_TIMESTAMP(6),NULL))""",
                    (version_id, owner, requirement_id, business_version, content_hash, package_version, code,
                     code_review_state, json.dumps(artifact, ensure_ascii=False),
                     "confirmed" if confirmed else "draft", confirmed),
                )
                cursor.execute(
                    """UPDATE research_strategy_requirements SET current_business_version=%s,
                       status=%s,updated_at=CURRENT_TIMESTAMP(6) WHERE id=%s AND owner_username=%s""",
                    (business_version, "confirmed" if confirmed else "draft", requirement_id, owner),
                )
            conn.commit()
        return self.get_version(owner, version_id) or {}

    def get_version(self, owner: str, version_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT v.*,r.instrument_code,r.asset_scope,r.requirement_json
                       FROM research_strategy_versions v JOIN research_strategy_requirements r ON r.id=v.requirement_id
                       WHERE v.id=%s AND v.owner_username=%s""",
                    (version_id, owner),
                )
                row = cursor.fetchone()
        return serialize_row(row) if row else None

    def create_attempt(self, owner: str, version_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT id FROM research_strategy_execution_attempts
                       WHERE owner_username=%s AND idempotency_key=%s""",
                    (owner, payload["idempotency_key"]),
                )
                existing = cursor.fetchone()
                if existing:
                    return self.get_attempt(owner, str(existing["id"])) or {}
                attempt_id = str(uuid.uuid4())
                cursor.execute(
                    """SELECT COALESCE(MAX(attempt_no),0)+1 AS next_no FROM research_strategy_execution_attempts
                       WHERE strategy_version_id=%s AND owner_username=%s""",
                    (version_id, owner),
                )
                attempt_no = int(cursor.fetchone()["next_no"])
                cursor.execute(
                    """INSERT INTO research_strategy_execution_attempts
                       (id,owner_username,strategy_version_id,attempt_no,execution_class,idempotency_key,
                        sandbox_profile,network_policy,timeout_seconds,memory_limit_mb,status,failure_reason)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (attempt_id, owner, version_id, attempt_no, payload["execution_class"], payload["idempotency_key"],
                     payload["sandbox_profile"], payload["network_policy"], payload["timeout_seconds"],
                     payload["memory_limit_mb"], payload["status"], payload.get("failure_reason")),
                )
            conn.commit()
        return self.get_attempt(owner, attempt_id) or {}

    def get_attempt(self, owner: str, attempt_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT a.*,r.instrument_code FROM research_strategy_execution_attempts a
                       JOIN research_strategy_versions v ON v.id=a.strategy_version_id
                       JOIN research_strategy_requirements r ON r.id=v.requirement_id
                       WHERE a.id=%s AND a.owner_username=%s""",
                    (attempt_id, owner),
                )
                row = cursor.fetchone()
        return serialize_row(row) if row else None

    def list_attempts(self, owner: str, version_id: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT * FROM research_strategy_execution_attempts
                       WHERE owner_username=%s AND strategy_version_id=%s
                       ORDER BY attempt_no DESC""",
                    (owner, version_id),
                )
                rows = cursor.fetchall()
        return [serialize_row(row) for row in rows]

    def get_result(self, owner: str, attempt_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT * FROM research_formal_backtest_results
                       WHERE owner_username=%s AND attempt_id=%s""",
                    (owner, attempt_id),
                )
                row = cursor.fetchone()
        return serialize_row(row) if row else None

    def complete_attempt(
        self,
        owner: str,
        attempt_id: str,
        evidence: BacktestEvidence,
        assessment: BacktestAssessment,
    ) -> dict[str, Any]:
        result_id = str(uuid.uuid4())
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT id,evidence_json,assessment_json FROM research_formal_backtest_results
                       WHERE attempt_id=%s AND owner_username=%s""",
                    (attempt_id, owner),
                )
                existing = cursor.fetchone()
                if existing:
                    row = serialize_row(existing)
                    return {
                        "id": row["id"],
                        "attempt_id": attempt_id,
                        "evidence": row["evidence_json"],
                        "assessment": row["assessment_json"],
                    }
                cursor.execute(
                    """INSERT INTO research_formal_backtest_results
                       (id,owner_username,attempt_id,evidence_json,assessment_json,formal_result)
                       VALUES (%s,%s,%s,%s,%s,%s)""",
                    (result_id, owner, attempt_id,
                     json.dumps(evidence.model_dump(mode="json"), ensure_ascii=False),
                     json.dumps(assessment.model_dump(mode="json"), ensure_ascii=False),
                     assessment.formal_result),
                )
                cursor.execute(
                    """UPDATE research_strategy_execution_attempts SET status=%s,finished_at=CURRENT_TIMESTAMP(6)
                       WHERE id=%s AND owner_username=%s""",
                    (assessment.technical_status, attempt_id, owner),
                )
            conn.commit()
        return {"id": result_id, "attempt_id": attempt_id, "evidence": evidence.model_dump(mode="json"),
                "assessment": assessment.model_dump(mode="json")}
