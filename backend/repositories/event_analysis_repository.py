"""公共事件、证据、多资产影响与分析任务仓储。"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from backend.common.task_logging import add_task_event, finish_task_run
from backend.repositories.base import BaseRepository, ExecutionLeaseError, serialize_row


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


class EventAnalysisRepository(BaseRepository):
    def get_news(self, news_id: int) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT id, title, content, pub_time, source, url, global_uid,
                              author, source_news_id
                         FROM news WHERE id = %s LIMIT 1""",
                    (news_id,),
                )
                row = cursor.fetchone()
        return serialize_row(row)

    def ensure_task(
        self,
        news_id: int,
        owner_username: str,
        *,
        requested_model: str,
        prompt_version: str,
    ) -> dict[str, Any]:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_event_analysis_task
                           (news_id, owner_username, status, requested_model, prompt_version)
                       VALUES (%s, %s, 'draft', %s, %s)
                       ON DUPLICATE KEY UPDATE
                           owner_username = VALUES(owner_username),
                           requested_model = VALUES(requested_model),
                           prompt_version = VALUES(prompt_version)""",
                    (news_id, owner_username, requested_model, prompt_version),
                )
                cursor.execute(
                    "SELECT * FROM research_event_analysis_task WHERE news_id = %s",
                    (news_id,),
                )
                row = cursor.fetchone()
            conn.commit()
        return serialize_row(row) or {}

    def get_task(self, task_id: int) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM research_event_analysis_task WHERE id = %s",
                    (task_id,),
                )
                row = cursor.fetchone()
        return serialize_row(row)

    def upsert_news_evidence(self, news: dict[str, Any]) -> dict[str, Any]:
        raw_content = str(news.get("content") or "")
        content = raw_content.strip()
        excerpt = content[:12000] or str(news.get("title") or "")
        import hashlib

        content_hash = hashlib.sha256(
            f"{news.get('title') or ''}\n{raw_content}".encode("utf-8")
        ).hexdigest()
        source_version = content_hash[:32]
        available_at = news.get("pub_time") or datetime.now()
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_evidence_item
                           (evidence_type, source_table, source_id, source_version,
                            source_name, source_url, content_nature, title, excerpt,
                           published_at, available_at, content_hash, authorization_scope)
                       VALUES ('news', 'news', %s, %s, %s, %s, 'reported_material',
                               %s, %s, %s, %s, %s, 'public')
                       ON DUPLICATE KEY UPDATE
                           source_name=VALUES(source_name), source_url=VALUES(source_url),
                           title=VALUES(title), excerpt=VALUES(excerpt),
                           published_at=VALUES(published_at), available_at=VALUES(available_at)""",
                    (
                        str(news["id"]),
                        source_version,
                        news.get("source"),
                        news.get("url"),
                        news.get("title"),
                        excerpt,
                        news.get("pub_time"),
                        available_at,
                        content_hash,
                    ),
                )
                cursor.execute(
                    """SELECT * FROM research_evidence_item
                         WHERE source_table='news' AND source_id=%s AND source_version=%s""",
                    (str(news["id"]), source_version),
                )
                row = cursor.fetchone()
            conn.commit()
        return serialize_row(row) or {}

    def upsert_event(
        self,
        *,
        event_key: str,
        family_key: str,
        canonical_title: str,
        family_title: str,
        event_type: str,
        fact_state: str,
        summary: str,
        event_time: datetime | None,
        event_time_precision: str,
        published_at: datetime | str | None,
        available_at: datetime | str,
        dedup_version: str,
        is_material_update: bool = False,
    ) -> dict[str, Any]:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_event_family (canonical_key, title)
                       VALUES (%s, %s)
                       ON DUPLICATE KEY UPDATE title=VALUES(title)""",
                    (family_key, family_title),
                )
                cursor.execute(
                    "SELECT id FROM research_event_family WHERE canonical_key=%s",
                    (family_key,),
                )
                family_id = int(cursor.fetchone()["id"])
                parent_event_id = None
                if is_material_update:
                    cursor.execute(
                        """SELECT id FROM research_public_event
                            WHERE family_id=%s AND canonical_key<>%s
                            ORDER BY COALESCE(event_time,published_at,created_at) DESC,id DESC LIMIT 1""",
                        (family_id, event_key),
                    )
                    parent = cursor.fetchone()
                    parent_event_id = int(parent["id"]) if parent else None
                cursor.execute(
                    """INSERT INTO research_public_event
                           (family_id, parent_event_id, canonical_key, canonical_title, event_type, fact_state,
                            summary, event_time, event_time_precision, published_at,
                            available_at, dedup_version)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON DUPLICATE KEY UPDATE
                           family_id=VALUES(family_id), summary=VALUES(summary),
                           fact_state=VALUES(fact_state),
                           available_at=LEAST(available_at, VALUES(available_at))""",
                    (
                        family_id,
                        parent_event_id,
                        event_key,
                        canonical_title,
                        event_type,
                        fact_state,
                        summary,
                        event_time,
                        event_time_precision,
                        published_at,
                        available_at,
                        dedup_version,
                    ),
                )
                cursor.execute(
                    "SELECT * FROM research_public_event WHERE canonical_key=%s",
                    (event_key,),
                )
                row = cursor.fetchone()
            conn.commit()
        return serialize_row(row) or {}

    def link_evidence(
        self, event_id: int, evidence_id: int, *, quote_text: str | None = None
    ) -> None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_event_evidence_link
                           (event_id, evidence_id, relationship, quote_text)
                       VALUES (%s, %s, 'supports', %s)
                       ON DUPLICATE KEY UPDATE quote_text=VALUES(quote_text)""",
                    (event_id, evidence_id, quote_text),
                )
            conn.commit()

    def complete_task(
        self,
        task_id: int,
        *,
        event_id: int,
        impacts: list[dict[str, Any]],
        model_name: str,
        provider_model: str,
        data_cutoff_at: datetime | str,
        lease_token: str,
        run_id: int,
        task_status: str = "completed",
    ) -> None:
        if task_status not in {"completed", "failed"}:
            raise ValueError("无效事件任务终态")
        with self._connection() as conn:
            with conn.cursor() as cursor:
                for asset_scope in {item["asset_scope"] for item in impacts}:
                    cursor.execute(
                        """UPDATE research_event_impact SET is_current=0
                            WHERE event_id=%s AND asset_scope=%s AND model_name=%s
                              AND is_current=1""",
                        (event_id, asset_scope, model_name),
                    )
                for impact in impacts:
                    cursor.execute(
                        """INSERT INTO research_event_impact
                               (event_id, asset_scope, instrument_id, target_metric,
                                target_direction, market_effect, analysis_state, horizon,
                                strength, confidence, reason, transmission_path_json,
                                decomposition_json, invalidations_json, evidence_ids_json,
                                model_name, provider_model, prompt_version, task_run_id,
                                data_cutoff_at, is_current)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1)
                           ON DUPLICATE KEY UPDATE
                                target_direction=VALUES(target_direction),
                                market_effect=VALUES(market_effect),
                                analysis_state=VALUES(analysis_state), horizon=VALUES(horizon),
                                strength=VALUES(strength), confidence=VALUES(confidence),
                                reason=VALUES(reason),
                                transmission_path_json=VALUES(transmission_path_json),
                                decomposition_json=VALUES(decomposition_json),
                                invalidations_json=VALUES(invalidations_json),
                                evidence_ids_json=VALUES(evidence_ids_json),
                                provider_model=VALUES(provider_model),
                                data_cutoff_at=VALUES(data_cutoff_at),
                                task_run_id=VALUES(task_run_id), is_current=1,
                                generated_at=CURRENT_TIMESTAMP(6)""",
                        (
                            event_id,
                            impact["asset_scope"],
                            impact["instrument_id"],
                            impact["target_metric"],
                            impact.get("target_direction"),
                            impact.get("market_effect"),
                            impact["analysis_state"],
                            impact.get("horizon"),
                            impact.get("strength"),
                            impact.get("confidence"),
                            impact.get("reason"),
                            _json(impact.get("transmission_path", [])),
                            _json(impact.get("decomposition", {})),
                            _json(impact.get("invalidations", [])),
                            _json(impact.get("evidence_ids", [])),
                            model_name,
                            provider_model,
                            impact["prompt_version"],
                            run_id,
                            data_cutoff_at,
                        ),
                    )
                affected = cursor.execute(
                    """UPDATE research_event_analysis_task
                          SET event_id=%s, status=%s, stage=%s,
                              error_message=%s, lease_token=NULL, lease_expires_at=NULL,
                              active_run_id=NULL, completed_at=CURRENT_TIMESTAMP(6)
                        WHERE id=%s AND status='analyzing' AND lease_token=%s
                          AND active_run_id=%s AND lease_expires_at>NOW(6)""",
                    (event_id, task_status, "succeeded" if task_status == "completed" else "failed",
                     None if task_status == "completed" else "部分或全部资产失败；已保留阶段结果",
                     task_id, lease_token, run_id),
                )
                if affected != 1:
                    conn.rollback()
                    raise ExecutionLeaseError("事件分析租约已失效，未写入结果")
                finish_task_run(
                    conn,
                    run_id,
                    "succeeded" if task_status == "completed" else "failed",
                    processed_count=len(impacts),
                    result={"event_id": event_id, "impact_count": len(impacts)},
                )
                add_task_event(conn, run_id,
                    "succeeded" if task_status == "completed" else "failed",
                    "公共事件及资产状态已保存",
                    status="succeeded" if task_status == "completed" else "failed")
            conn.commit()

    def list_impacts_by_news_ids(self, news_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
        if not news_ids:
            return {}
        placeholders = ",".join(["%s"] * len(news_ids))
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""SELECT t.news_id, i.*
                          FROM research_event_analysis_task t
                          JOIN research_event_impact i ON i.event_id=t.event_id
                         WHERE t.news_id IN ({placeholders}) AND t.status='completed'
                           AND i.is_current=1
                         ORDER BY i.asset_scope, i.instrument_id""",
                    tuple(news_ids),
                )
                rows = cursor.fetchall()
        result: dict[int, list[dict[str, Any]]] = {}
        for row in rows:
            item = serialize_row(row) or {}
            result.setdefault(int(item.pop("news_id")), []).append(item)
        return result

    def get_event_detail(
        self, event_id: int, *, include_internal_evidence: bool = False
    ) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM research_public_event WHERE id=%s", (event_id,))
                event = serialize_row(cursor.fetchone())
                if not event:
                    return None
                cursor.execute(
                    "SELECT * FROM research_event_impact WHERE event_id=%s AND is_current=1 ORDER BY asset_scope,instrument_id",
                    (event_id,),
                )
                impacts = [serialize_row(row) or {} for row in cursor.fetchall()]
                scope_sql = "" if include_internal_evidence else " AND e.authorization_scope='public'"
                cursor.execute(
                    f"""SELECT e.*, l.relationship, l.quote_text, l.location_json
                         FROM research_event_evidence_link l
                         JOIN research_evidence_item e ON e.id=l.evidence_id
                        WHERE l.event_id=%s{scope_sql} ORDER BY e.available_at,e.id""",
                    (event_id,),
                )
                evidence = [serialize_row(row) or {} for row in cursor.fetchall()]
        return {**event, "asset_impacts": impacts, "evidence": evidence}

    def list_impact_versions(
        self, event_id: int, asset_scope: str, instrument_id: str | None = None
    ) -> list[dict[str, Any]]:
        where = "event_id=%s AND asset_scope=%s"
        params: list[Any] = [event_id, asset_scope]
        if instrument_id:
            where += " AND instrument_id=%s"
            params.append(instrument_id)
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""SELECT * FROM research_event_impact WHERE {where}
                         ORDER BY generated_at DESC,id DESC""",
                    tuple(params),
                )
                rows = cursor.fetchall()
        return [serialize_row(row) or {} for row in rows]

    def get_news_event_detail(self, news_id: int) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT event_id FROM research_event_analysis_task
                        WHERE news_id=%s AND event_id IS NOT NULL LIMIT 1""",
                    (news_id,),
                )
                row = cursor.fetchone()
        return self.get_event_detail(int(row["event_id"])) if row else None

    def get_evidence(self, evidence_id: int) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM research_evidence_item WHERE id=%s", (evidence_id,))
                row = cursor.fetchone()
        return serialize_row(row)
