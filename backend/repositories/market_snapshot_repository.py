"""Immutable validation manifests in the existing task ledger; no schema change."""
from __future__ import annotations

import hashlib
import json

from backend.market_data.contracts import ValidationSnapshot
from backend.repositories.analysis_batch_repository import AnalysisBatchRepository
from backend.repositories.base import BaseRepository


class MarketSnapshotRepository(BaseRepository):
    def get(self, key: str) -> ValidationSnapshot | None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT result_json FROM task_runs WHERE task_name='market_validation_snapshot' AND idempotency_key=%s AND status='completed'",
                        ("market-snapshot:" + key,))
            row = cur.fetchone()
        return ValidationSnapshot.model_validate_json(row["result_json"]) if row else None

    def save_test_snapshot(self, snapshot: ValidationSnapshot) -> int:
        raw = snapshot.model_dump_json()
        digest = hashlib.sha256(raw.encode()).hexdigest()
        with self._connection() as conn:
            AnalysisBatchRepository.require_test(conn)
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO task_runs
                    (task_name,task_type,idempotency_key,status,total_count,processed_count,payload_json,result_json,finished_at)
                    VALUES ('market_validation_snapshot','fixed_snapshot',%s,'completed',%s,%s,%s,%s,NOW())
                    ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
                    ("market-snapshot:" + snapshot.snapshot_key, len(snapshot.records), len(snapshot.records),
                     json.dumps({"sha256": digest, "purpose": snapshot.purpose}), raw))
                cur.execute("SELECT id,task_name,payload_json FROM task_runs WHERE idempotency_key=%s",
                            ("market-snapshot:" + snapshot.snapshot_key,))
                row = cur.fetchone()
                if row["task_name"] != "market_validation_snapshot" or json.loads(row["payload_json"])["sha256"] != digest:
                    raise ValueError("快照键已绑定其他内容，禁止覆盖验收证据")
            conn.commit()
            return int(row["id"])
