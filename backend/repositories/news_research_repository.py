"""批量读取新闻关联的当前事件、因子、资产方向和评分，供列表、详情和榜单共用。"""

from contextlib import nullcontext

from backend.common.database import build_in_placeholders
from backend.common.datetime_util import local_datetime, local_now
from backend.config.config import MULTI_ASSET_SCORE_VERSION, RECOMMEND_SCORE_VERSION
from backend.event_analysis.contracts import ASSET_SCOPES
from backend.event_analysis.policy import NEWS_START, news_eligible
from backend.recommend.importance import (
    MultiAssetImportanceInput,
    apply_decay,
    asset_direction,
    parse_score_signals,
    score_input_digest,
)
from backend.repositories.base import BaseRepository, serialize_row
from backend.repositories.factor_analysis_task_repository import FactorAnalysisTaskRepository
from backend.repositories.factor_pipeline_repository import FactorPipelineRepository

IMPACT_COLUMNS = """id,event_id,asset_scope,instrument_id,target_metric,target_direction,
    market_effect,analysis_state,horizon,strength,confidence,reason,transmission_path_json,
    decomposition_json,invalidations_json,evidence_ids_json,model_name,provider_model,prompt_version,
    data_cutoff_at,is_current,task_run_id"""


def grouped(rows, key):
    result = {}
    for row in rows:
        result.setdefault(row[key], []).append(row)
    return result


def empty_source():
    return {"task": None, "context": None, "publication": None, "research_factors": [],
            "factor_analysis": {"status": "not_started"}}


def score_input(news, source, synthesis_task):
    """将当前新闻、资产影响、因子和研判结果组合成评分输入。"""
    return MultiAssetImportanceInput(
        news_id=news["id"], title=news["title"] or "", source=news.get("source"),
        impacts=source["context"]["impacts"], factors=source["research_factors"],
        provenance={"synthesis_task_id": synthesis_task["id"],
                    "task_key": synthesis_task["task_key"],
                    "context_sha256": synthesis_task["context_sha256"]},
        has_image=bool(news.get("img_cnt")), has_table=bool(news.get("table_cnt")),
        heading_count=int(news.get("heading_cnt") or 0),
    )


def score_payload(news, row, data=None, *, now=None):
    """核对评分版本和输入摘要，缺失或已失效的分数按待计算处理。"""
    legacy = not news_eligible(news)
    empty = {"importance_score": None, "final_score": None, "score_signals": None,
             "top_category": None, "score_details": None,
             "score_version": RECOMMEND_SCORE_VERSION if legacy else MULTI_ASSET_SCORE_VERSION,
             "score_status": "pending"}
    if row is None:
        return empty
    signals = parse_score_signals(row.get("signals_json")) or {}
    if not legacy and (data is None or signals.get("source", {}).get("score_input_sha256") !=
                       score_input_digest(data)):
        return {**empty, "score_status": "outdated"}
    importance = float(row["importance_score"])
    return {"importance_score": importance,
            "final_score": apply_decay(importance, local_datetime(news["pub_time"]), now or local_now()),
            "score_status": "completed", "score_version": row["score_version"],
            "top_category": row.get("top_category"),
            "score_signals": signals if legacy else signals["components"],
            "score_details": None if legacy else {k: signals[k] for k in (
                "raw", "asset_components", "weights",
            )}}


class NewsResearchRepository(BaseRepository):
    def _rows(self, conn, sql, params=()):
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return [serialize_row(row) for row in cur.fetchall()]

    def load_current_many(self, news_ids, *, connection=None, lock=False, now=None):
        """批量读取当前研究结果和评分，可借用调用方事务并锁定重算所需的输入。"""
        if not news_ids:
            return {}
        with nullcontext(connection) if connection is not None else self._connection() as conn:
            ph = build_in_placeholders(news_ids)
            news = self._rows(conn, f"""SELECT n.*,t.event_id,t.requested_model,t.status AS p2_status
                FROM news n LEFT JOIN research_event_analysis_task t ON t.news_id=n.id
                WHERE n.id IN ({ph}) ORDER BY n.id""", tuple(news_ids))
            blocks = self._rows(conn, f"""SELECT news_id,
                SUM(block_type='image') AS img_cnt,SUM(block_type='table') AS table_cnt,
                SUM(block_type='heading') AS heading_cnt FROM news_content_blocks
                WHERE news_id IN ({ph}) GROUP BY news_id""", tuple(news_ids))
            thumbnails = self._rows(conn, f"""SELECT news_id,image_url FROM news_content_blocks
                WHERE news_id IN ({ph}) AND block_type='image' ORDER BY news_id,block_order""", tuple(news_ids))
            thumb_map = {}
            for row in thumbnails:
                thumb_map.setdefault(row["news_id"], row["image_url"])
            block_map = {b["news_id"]: b for b in blocks}
            for n in news:
                n.update(block_map.get(n["id"], {}), thumbnail=thumb_map.get(n["id"]))
            eligible = [n for n in news if news_eligible(n) and n["event_id"] is not None]
            sources, p2_contexts = self._sources(conn, eligible, lock=lock)
            syntheses = self._syntheses(conn, sources)
            scores = self._rows(conn, f"""SELECT * FROM news_importance_score WHERE news_id IN ({ph})
                AND score_version IN (%s,%s)""", (*news_ids, RECOMMEND_SCORE_VERSION, MULTI_ASSET_SCORE_VERSION))
            score_map = {(s["news_id"], s["score_version"]): s for s in scores}
            legacy = self._legacy(conn, [n["id"] for n in news if not news_eligible(n)])
            result = {}
            now = now or local_now()
            for n in news:
                nid = n["id"]
                source = sources.get(nid, empty_source())
                task = syntheses.get(nid)
                data = score_input(n, source, task) if task and task["status"] == "completed" else None
                version = MULTI_ASSET_SCORE_VERSION if news_eligible(n) else RECOMMEND_SCORE_VERSION
                result[nid] = {"news": n, "source": source, "synthesis_task": task, "score_input": data,
                               "p2_context": p2_contexts.get(nid), "legacy": legacy.get(nid, {}),
                               "score": score_payload(n, score_map.get((nid, version)), data, now=now)}
            waiting = {nid: item for nid, item in result.items() if item["score_input"] is not None
                       and item["score"]["score_status"] != "completed"}
            if waiting:
                failures = self._rows(conn, """SELECT payload_json,error_message FROM task_runs
                    WHERE task_name='news_importance_scoring' AND status='failed'
                    AND CAST(JSON_UNQUOTE(JSON_EXTRACT(payload_json,'$.news_id')) AS UNSIGNED) IN ("""
                    + build_in_placeholders(waiting) + ") ORDER BY id DESC", tuple(waiting))
                for failure in failures:
                    payload = failure["payload_json"]
                    item = waiting.get(payload["news_id"])
                    if item and payload.get("input_sha256") == score_input_digest(item["score_input"]):
                        item["score"].update(score_status="failed", score_error=failure["error_message"])
            return result

    def _sources(self, conn, news, *, lock=False):
        """批量加载事件、证据和影响记录，按当前分析轮次还原每条新闻的研究来源。"""
        if not news:
            return {}, {}
        event_ids = sorted({n["event_id"] for n in news})
        ph = build_in_placeholders(event_ids)
        tasks = self._rows(conn, f"SELECT * FROM research_factor_analysis_task WHERE event_id IN ({ph}) ORDER BY id DESC", event_ids)
        p2 = self._rows(conn, f"""SELECT n.id AS news_id,n.pub_time,t.id AS p2_task_id,t.event_id,
            t.requested_model,t.owner_username FROM news n JOIN research_event_analysis_task t ON t.news_id=n.id
            WHERE t.event_id IN ({ph}) AND t.status='completed' AND n.pub_time>=%s""", (*event_ids, NEWS_START))
        events = {e["id"]: e for e in self._rows(conn, f"""SELECT id,canonical_title,event_type,fact_state,
            summary,event_time,published_at,available_at,dedup_version FROM research_public_event
            WHERE id IN ({ph})""", event_ids)}
        evidence = self._rows(conn, f"""SELECT l.event_id AS linked_event_id,e.id,e.source_table,e.source_id,
            e.source_version,e.content_hash,e.title,e.excerpt,e.available_at,e.authorization_scope,e.published_at
            FROM research_evidence_item e JOIN research_event_evidence_link l ON l.evidence_id=e.id
            WHERE l.event_id IN ({ph}) ORDER BY e.id""", event_ids)
        evidence = grouped(evidence, "linked_event_id")
        impacts = self._rows(conn, f"SELECT {IMPACT_COLUMNS} FROM research_event_impact WHERE event_id IN ({ph}) AND is_current=1 ORDER BY id", event_ids)
        for i in impacts:
            for field in ("transmission_path", "decomposition", "invalidations", "evidence_ids"):
                i[field] = i.pop(field + "_json")
        by_event = grouped(impacts, "event_id")
        run_ids = sorted({i["task_run_id"] for i in impacts if i["task_run_id"] is not None})
        runs = self._rows(conn, "SELECT id,task_name,result_json FROM task_runs WHERE status='succeeded' AND id IN ("
                          + build_in_placeholders(run_ids) + ")", run_ids) if run_ids else []
        contexts = {}
        for p in p2:
            for run in runs:
                if run["task_name"] != f"event_analysis:{p['p2_task_id']}":
                    continue
                c = {"news_id": p["news_id"], "pub_time": str(p["pub_time"]), "event": events[p["event_id"]],
                     "evidence": [{k: v for k, v in e.items() if k != "linked_event_id"}
                                  for e in evidence.get(p["event_id"], [])],
                     "impacts": [i for i in by_event.get(p["event_id"], []) if i["model_name"] == p["requested_model"]]}
                c = FactorPipelineRepository.finish_context(c, p, run)
                if c:
                    contexts[(p["news_id"], run["id"])] = c
        sources, p2_contexts = {}, {}
        for n in news:
            candidates = [t for t in tasks if t["event_id"] == n["event_id"] and t["requested_model"] == n["requested_model"]]
            source = empty_source()
            for t in candidates:
                c = contexts.get((t["news_id"], t["p2_run_id"]))
                if not FactorAnalysisTaskRepository.matches_current(t, c):
                    continue
                source.update(task=t, context=c, factor_analysis={"id": t["id"], "status": t["status"],
                              "stage": t["stage"], "reason": t["error_message"], "context_sha256": t["context_sha256"]})
                break
            if source["task"] is None and candidates:
                source["factor_analysis"] = {"status": "outdated"}
            sources[n["id"]] = source
            valid = [c for c in contexts.values() if c["event"]["id"] == n["event_id"] and c["model_name"] == n["requested_model"]]
            if valid:
                p2_contexts[n["id"]] = max(valid, key=lambda c: c["p2_run_id"])
        self._publications(conn, sources, lock=lock)
        return sources, p2_contexts

    def _publications(self, conn, sources, *, lock=False):
        """只为已完成的因子任务关联发布凭据，过滤不再对应当前任务的历史记录。"""
        tasks = {s["task"]["task_key"]: s["task"] for s in sources.values()
                 if s["task"] and s["task"]["status"] == "completed"}
        if not tasks:
            return
        proofs = self._rows(conn, "SELECT id,idempotency_key,result_json FROM task_runs WHERE task_name='factor_event_publication' AND status='completed' AND idempotency_key IN ("
                            + build_in_placeholders(tasks) + ")", tuple(tasks))
        proof_map = {p["idempotency_key"]: {"id": p["id"], "result_json": p["result_json"]} for p in proofs}
        records = [r for p in proofs for r in FactorAnalysisTaskRepository.approved_records(p)]
        items = {}
        if records:
            ids = sorted({r["extraction_id"] for r in records})
            rows = self._rows(conn, """SELECT f.factor_id,d.standard_name AS name,d.category,d.stable_key,
                f.event_id,f.impact_assessment_id AS impact_id,f.asset_scope,f.instrument_id,f.target_metric,
                f.target_direction,f.market_effect,f.horizon,f.driver,r.id AS review_id,r.program_checks_json,
                a.id AS application_id,f.id AS extraction_id,f.evidence_ids_json,d.version AS definition_version,
                a.application_status,a.research_eligible,i.model_name
                FROM research_factor_event f JOIN research_factor_definition d ON d.id=f.factor_id
                JOIN research_factor_review_run r ON r.extraction_id=f.id
                JOIN research_factor_application a ON a.factor_id=f.factor_id AND a.asset_scope=f.asset_scope
                  AND a.instrument_id=f.instrument_id AND a.target_metric=f.target_metric AND a.horizon=f.horizon
                JOIN research_event_impact i ON i.id=f.impact_assessment_id
                WHERE d.status='active' AND d.valid_to IS NULL AND a.application_status='eligible'
                AND a.research_eligible=1 AND r.review_status='approved' AND i.is_current=1 AND f.id IN ("""
                + build_in_placeholders(ids) + ")" + (" FOR UPDATE" if lock else ""), ids)
            items = {(r["extraction_id"], r["review_id"], r["application_id"]): r for r in rows}
        for s in sources.values():
            t = s["task"]
            if not t or t["status"] != "completed":
                continue
            proof = proof_map.get(t["task_key"])
            if proof is None:
                s.update(empty_source(), factor_analysis={"status": "outdated"})
                continue
            s["publication"] = proof
            allowed = {i["id"] for i in s["context"]["impacts"]}
            for r in FactorAnalysisTaskRepository.approved_records(proof):
                row = items.get((r["extraction_id"], r["review_id"], r["application_id"]))
                if row and row["impact_id"] in allowed and row["model_name"] == t["requested_model"]:
                    row = {k: v for k, v in row.items() if k != "model_name"}
                    item = FactorAnalysisTaskRepository.factor_item(row, t["task_key"])
                    if item:
                        s["research_factors"].append(item)

    def _syntheses(self, conn, sources):
        """仅按当前来源和模型生成任务键，批量读取后映射回新闻，避免复用过期研判。"""
        from backend.analysis.synthesis import execution_settings, source_reason, task_key

        keys = {}
        for nid, source in sources.items():
            if source["task"]:
                settings = execution_settings(source["task"]["requested_model"])
                if not source_reason(source, settings):
                    keys[nid] = task_key(source, settings)
        if not keys:
            return {}
        task_keys = tuple(dict.fromkeys(keys.values()))
        rows = self._rows(
            conn,
            f"SELECT * FROM research_event_synthesis_task WHERE task_key IN ({build_in_placeholders(task_keys)})",
            task_keys,
        )
        by_key = {r["task_key"]: r for r in rows}
        return {nid: by_key[key] for nid, key in keys.items() if key in by_key}

    def _legacy(self, conn, ids):
        """批量读取历史新闻的原版债券分析，供旧数据的详情和评分展示。"""
        if not ids:
            return {}
        from backend.common.db_analysis import AnalysisQueries

        ph = build_in_placeholders(ids)
        rows = self._rows(conn, f"""SELECT news_id,direction,horizon,reason,model FROM analysis
            WHERE news_id IN ({ph}) ORDER BY news_id,CASE model {AnalysisQueries.priority_case_sql()} ELSE 999 END""", ids)
        factors = self._rows(conn, f"""SELECT nf.news_id,f.id,f.name,f.category,nf.direction,nf.driver
            FROM news_factor nf JOIN factor f ON f.id=nf.factor_id WHERE nf.news_id IN ({ph}) ORDER BY f.id""", ids)
        result = {}
        for row in rows:
            result.setdefault(row["news_id"], {**row, "factors": []})
        for f in factors:
            item = result.setdefault(f["news_id"], {"factors": []})
            if not any(old["id"] == f["id"] for old in item["factors"]):
                item["factors"].append(f)
        return result

    def project_news_many(self, ids, *, asset_scope=None, instrument_id=None, horizon=None, model=None, now=None, include_content=False, include_all_factors=False):
        """合并旧版债券分析和当前四资产研究字段，按指定标的与期限解析各资产方向。"""
        from backend.config.config import mask_news_source
        from backend.recommend.importance import normalize_direction

        current = self.load_current_many(ids, now=now)
        output = {}
        for nid, item in current.items():
            n, source, task = item["news"], item["source"], item["synthesis_task"]
            new = news_eligible(n)
            context = item["p2_context"]
            impacts = context["impacts"] if context else []
            if new and model is not None and model != n.get("requested_model"):
                impacts, source, task = [], empty_source(), None
                item["score"] = score_payload(n, None)
            directions = {scope: dict(zip(("direction", "state"), asset_direction(
                [i for i in impacts if i["asset_scope"] == scope], instrument_id=instrument_id, horizon=horizon,
            ))) for scope in ASSET_SCOPES}
            legacy = item["legacy"]
            if not new:
                directions["cgb"] = {"direction": normalize_direction(legacy.get("direction")), "state": "legacy"}
            scope_direction = directions[asset_scope] if asset_scope else {"direction": None, "state": "not_selected"}
            synthesis_result = task["result_json"] if task and task["status"] == "completed" else None
            reason = synthesis_result["overall_summary"] if synthesis_result else ""
            if asset_scope and synthesis_result:
                reason = "；".join(a["reason"] for a in synthesis_result["assessments"] if
                                 a["asset_scope"] == asset_scope and (instrument_id is None or
                                 a["instrument_id"] == instrument_id) and (horizon is None or a["horizon"] == horizon))
            factors = source["research_factors"]
            factors = [f for f in factors if (include_all_factors or asset_scope is None or f["asset_scope"] == asset_scope)
                       and (instrument_id is None or f["instrument_id"] == instrument_id)
                       and (horizon is None or f["horizon"] == horizon)]
            synth_state = {"status": task["status"], "id": task["id"], "reason": task["error_message"]} if task else {
                "status": "waiting_p3" if source["factor_analysis"]["status"] in {"queued", "analyzing"} else
                          "upstream_failed" if source["factor_analysis"]["status"] == "failed" else
                          "outdated" if source["factor_analysis"]["status"] == "outdated" else "not_started"}
            output[nid] = {**{k: n.get(k) for k in ("id", "title", "pub_time", "source", "url",
                           "global_uid", "author", "source_news_id", "thumbnail")},
                "publish_time": n["pub_time"], "source_key": n["source"], "source_url": n.get("url"),
                "source_name": mask_news_source(n["source"]),
                "direction": scope_direction["direction"] if new else normalize_direction(legacy.get("direction")),
                "direction_state": scope_direction["state"] if new else "legacy",
                "direction_asset_scope": asset_scope if new else "cgb", "asset_directions": directions,
                "reason": reason if new else legacy.get("reason", ""),
                "horizon": None if new else legacy.get("horizon"),
                "model": n.get("requested_model") if new else legacy.get("model"),
                "factors": [] if new else legacy.get("factors", []), "research_factors": factors,
                "asset_impacts": impacts, "public_event": {**context["event"], "asset_impacts": impacts,
                    "evidence": context["evidence"]} if context else None,
                "factor_analysis": source["factor_analysis"], "multi_asset_synthesis": synthesis_result,
                "synthesis_analysis": synth_state, **item["score"],
                "related_assets": [scope for scope in ASSET_SCOPES if any(i["asset_scope"] == scope
                    and i["analysis_state"] == "impact_identified"
                    and (instrument_id is None or i["instrument_id"] == instrument_id)
                    and (horizon is None or i["horizon"] == horizon) for i in impacts)]}
            if not new:
                output[nid]["related_assets"] = ["cgb"] if legacy.get("direction") else []
            if include_content:
                output[nid]["content"] = n.get("content") or ""
        return output

    def candidate_ids(self, *, start=None, end=None, days=None, source=None, keyword=None):
        """按排序键逐页读完指定窗口内的新闻，展示窗口不限制总处理量。"""
        cutoff = local_now()
        start_value = local_datetime(start) if start else None
        if days is not None and start_value is None:
            from datetime import timedelta

            start_value = cutoff - timedelta(days=days)
        end_value = local_datetime(end) if end else cutoff
        after = 0
        while True:
            where, params = ["n.id>%s", "n.pub_time<=%s"], [after, end_value]
            if start_value is not None:
                where.append("n.pub_time>=%s")
                params.append(start_value)
            if source:
                values = [v.strip() for v in source.split(",") if v.strip()]
                if values:
                    where.append("n.source IN (" + build_in_placeholders(values) + ")")
                    params.extend(values)
            if keyword:
                words = [w.strip() for w in keyword.split(",") if w.strip()]
                if words:
                    where.append("(" + " OR ".join("(n.title LIKE %s OR n.content LIKE %s)" for _ in words) + ")")
                    params.extend(value for w in words for value in (f"%{w}%", f"%{w}%"))
            with self._connection() as conn:
                rows = self._rows(conn, "SELECT n.id FROM news n WHERE " + " AND ".join(where)
                                  + " ORDER BY n.id LIMIT 500", params)
            if not rows:
                break
            yield [r["id"] for r in rows]
            after = rows[-1]["id"]

    def news_window(self, *, asset_scope=None, instrument_id=None, horizon=None, direction=None,
                    model=None, include_content=False, **filters):
        """将展示时间范围内的候选新闻转换为统一的研究结果，并应用资产筛选。"""
        items = []
        now = local_now()
        filters.setdefault("end", now)
        for ids in self.candidate_ids(**filters):
            for n in self.project_news_many(ids, asset_scope=asset_scope, instrument_id=instrument_id, horizon=horizon,
                                            now=now, model=model, include_content=include_content).values():
                if asset_scope and direction is None and asset_scope not in n["related_assets"]:
                    continue
                if direction is not None and n["direction"] != direction:
                    continue
                items.append(n)
        return items
