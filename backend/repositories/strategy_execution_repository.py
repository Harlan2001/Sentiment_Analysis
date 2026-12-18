"""Atomic, test-only execution of the bounded P7 signal interpreter."""

from __future__ import annotations

import json
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

import pymysql

from backend.repositories.base import json_default, serialize_row
from backend.repositories.strategy_research_repository import StrategyResearchRepository
from backend.strategy.p7_contracts import ExecutionClass, StrategyRequirement
from backend.strategy.p7_evidence import assess_execution, evidence_digest
from backend.strategy.p7_sandbox import (
    PROFILE,
    DevelopmentRunRequest,
    input_digest,
    run_signal_experiment,
)
from backend.strategy.p7_service import content_hash, get_capability


class StrategyExecutionRepository(StrategyResearchRepository):
    def run_development(
        self,
        owner: str,
        version_id: str,
        request: DevelopmentRunRequest,
    ) -> dict[str, Any]:
        """No jobs or external side effects. Crash rolls the whole transaction back.

        The version lock serializes concurrent attempts. The full frozen input is
        persisted with the result, and its digest is also bound to sandbox_profile.
        """
        try:
            return self._run_development(owner, version_id, request)
        except pymysql.IntegrityError as exc:
            raise ValueError("idempotency_key_conflict") from exc

    def _run_development(self, owner, version_id, request):
        with self._connection() as conn:
            with conn.cursor() as cursor:
                self._guard_usage(cursor, "development_test")
                cursor.execute(
                    """SELECT v.*,r.requirement_json,r.instrument_code FROM research_strategy_versions v
                       JOIN research_strategy_requirements r ON r.id=v.requirement_id
                       WHERE v.id=%s AND v.owner_username=%s AND r.owner_username=%s FOR UPDATE""",
                    (version_id, owner, owner),
                )
                version = serialize_row(cursor.fetchone())
                if not version:
                    raise LookupError("strategy version not found")
                requirement = StrategyRequirement.model_validate(version["requirement_json"])
                if requirement.usage != "development_test":
                    raise ValueError("only_development_test_requirements_can_use_this_executor")
                if (
                    version["lifecycle_state"] != "confirmed"
                    or version["code_review_state"] != "passed"
                ):
                    raise ValueError("confirmed_reviewed_version_required")
                if requirement.asset_scope != "china_government_bond_futures":
                    raise ValueError("development_accounting_only_supports_futures")
                if requirement.max_abs_contracts != request.snapshot.max_position:
                    raise ValueError("missing_or_mismatched_structured_position_limit")
                if request.snapshot.instrument_code != version["instrument_code"]:
                    raise ValueError("snapshot_instrument_mismatch")
                if (
                    requirement.capital_currency != "CNY"
                    or Decimal(str(requirement.capital_amount)) != request.snapshot.initial_capital
                    or requirement.direction != request.snapshot.allowed_direction
                ):
                    raise ValueError("snapshot_capital_currency_or_direction_mismatch")
                if any(
                    not date.fromisoformat(requirement.start_date)
                    <= q.observed_at.date()
                    <= date.fromisoformat(requirement.end_date)
                    for q in request.snapshot.quotes
                ):
                    raise ValueError("snapshot_outside_requirement_dates")
                family = {
                    "FCT_T_MAIN": "T",
                    "100040": "T",
                    "FCT_TS_MAIN": "TS",
                    "FCT_TL_MAIN": "TL",
                }.get(requirement.instrument_code)
                if not family or request.snapshot.execution_instrument[:-4] != family:
                    raise ValueError("unverified_execution_instrument_mapping")
                expected = content_hash(
                    requirement, version["intelligence_package_version"], version["code"]
                )
                if expected != version["content_hash"]:
                    raise ValueError("frozen_strategy_content_hash_mismatch")
                fingerprint = input_digest(expected, request)
                profile = PROFILE + "@" + fingerprint
                cursor.execute(
                    """SELECT * FROM research_strategy_execution_attempts
                       WHERE owner_username=%s AND idempotency_key=%s FOR UPDATE""",
                    (owner, request.idempotency_key),
                )
                existing = cursor.fetchone()
                if existing:
                    if (
                        existing["strategy_version_id"] != version_id
                        or existing["sandbox_profile"] != profile
                    ):
                        raise ValueError("idempotency_key_conflict")
                    cursor.execute(
                        "SELECT * FROM research_formal_backtest_results WHERE attempt_id=%s AND owner_username=%s",
                        (existing["id"], owner),
                    )
                    stored = serialize_row(cursor.fetchone())
                    if stored:
                        return {
                            "attempt": serialize_row(existing),
                            "result": stored,
                            "replayed": True,
                        }
                    raise ValueError("incomplete_attempt_requires_operator_recovery")
                cursor.execute(
                    "SELECT COALESCE(MAX(attempt_no),0)+1 AS n FROM research_strategy_execution_attempts WHERE strategy_version_id=%s",
                    (version_id,),
                )
                attempt_no = int(cursor.fetchone()["n"])
                attempt_id = str(uuid.uuid4())
                cursor.execute(
                    """INSERT INTO research_strategy_execution_attempts
                       (id,owner_username,strategy_version_id,attempt_no,execution_class,idempotency_key,
                        sandbox_profile,network_policy,timeout_seconds,memory_limit_mb,status)
                       VALUES (%s,%s,%s,%s,'experimental',%s,%s,'deny_all',%s,64,'running')""",
                    (
                        attempt_id,
                        owner,
                        version_id,
                        attempt_no,
                        request.idempotency_key,
                        profile,
                        request.timeout_seconds,
                    ),
                )
                stages, evidence = run_signal_experiment(version["code"], expected, request)
                assessment = assess_execution(
                    get_capability(version["instrument_code"]),
                    ExecutionClass.EXPERIMENTAL,
                    evidence,
                    verified_receipts=frozenset({evidence_digest(evidence)}),
                    stages=stages,
                )
                status = (
                    "timed_out"
                    if stages.sandbox == "timed_out"
                    else "failed"
                    if stages.sandbox == "failed"
                    else "rejected"
                    if stages.code_review == "rejected"
                    else "succeeded"
                )
                result_id = str(uuid.uuid4())
                cursor.execute(
                    """INSERT INTO research_formal_backtest_results
                       (id,owner_username,attempt_id,evidence_json,assessment_json,formal_result)
                       VALUES (%s,%s,%s,%s,%s,0)""",
                    (
                        result_id,
                        owner,
                        attempt_id,
                        json.dumps(evidence.model_dump(mode="json"), default=json_default),
                        json.dumps(assessment.model_dump(mode="json")),
                    ),
                )
                cursor.execute(
                    """UPDATE research_strategy_execution_attempts
                       SET status=%s,failure_reason=%s,finished_at=CURRENT_TIMESTAMP(6)
                       WHERE id=%s AND owner_username=%s AND status='running'""",
                    (
                        status,
                        None
                        if status == "succeeded"
                        else ",".join(evidence.evidence_references)[:1000],
                        attempt_id,
                        owner,
                    ),
                )
                cursor.execute(
                    "SELECT * FROM research_strategy_execution_attempts WHERE id=%s", (attempt_id,)
                )
                attempt = serialize_row(cursor.fetchone())
            conn.commit()
        return {
            "attempt": attempt,
            "replayed": False,
            "result": {
                "id": result_id,
                "attempt_id": attempt_id,
                "formal_result": False,
                "evidence_json": evidence.model_dump(mode="json"),
                "assessment_json": assessment.model_dump(mode="json"),
            },
        }
