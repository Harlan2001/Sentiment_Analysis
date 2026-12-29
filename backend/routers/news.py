from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import pymysql
from fastapi import APIRouter, HTTPException, Query

from backend.common.api_response import ok
from backend.common.database import build_in_placeholders, execute_query, get_db_connection
from backend.common.db_analysis import AnalysisQueries
from backend.common.db_operations import DBOperations
from backend.common.vector_store import get_faiss_store
from backend.common.yield_db import get_yield_window_by_news_id
from backend.config.config import (
    ANALYSIS_MODEL_PRIORITY,
    API_PREFIX,
    NEWS_SOURCES,
    get_default_analysis_model_name,
    mask_news_source,
)
from backend.repositories.event_analysis_repository import EventAnalysisRepository

router = APIRouter(prefix=API_PREFIX, tags=["news"])

logger = logging.getLogger(__name__)


def _is_missing_table_error(exc: Exception) -> bool:
    """MySQL 1146 表示增量研究表尚未部署，而不是接口自身故障。"""

    return (
        isinstance(exc, pymysql.err.ProgrammingError)
        and bool(exc.args)
        and exc.args[0] == 1146
    )


def _parse_analysis_process(raw: Any) -> Optional[Dict[str, Any]]:
    """解析三阶段过程 JSON；历史 NULL 或损坏数据均降级为不展示。"""
    if not raw:
        return None
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        logger.warning("analysis.process_json 无法解析，已降级为 None")
        return None
    return parsed if isinstance(parsed, dict) else None


def _select_detail_analysis(
    rows: List[tuple], requested_model: Optional[str]
) -> tuple[Optional[str], Dict[str, Any], Dict[str, Dict[str, Any]]]:
    """选择新闻详情分析；缺记录必须保持未分析，不能用中性补值。"""

    analyses_by_model: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        process_raw = row[4] if len(row) > 4 else None
        analyses_by_model[row[3]] = {
            "direction": row[0],
            "horizon": row[1],
            "reason": row[2],
            "model": row[3],
            "analysis_process": _parse_analysis_process(process_raw),
        }

    selected_model = requested_model
    if not selected_model:
        for model_name in ANALYSIS_MODEL_PRIORITY:
            if model_name in analyses_by_model:
                selected_model = model_name
                break
    if not selected_model and analyses_by_model:
        selected_model = next(iter(analyses_by_model))

    selected = analyses_by_model.get(selected_model) if selected_model else None
    if selected is None:
        selected = {
            "direction": None,
            "horizon": None,
            "reason": "待分析",
            "model": selected_model,
            "analysis_process": None,
        }
    return selected_model, selected, analyses_by_model


def _legacy_cgb_impact(item: Dict[str, Any]) -> Dict[str, Any] | None:
    """把确有旧分析的中国国债结论映射为只读 P2 视图，不回写旧表。"""
    direction = str(item.get("direction") or "").strip().lower()
    reason = str(item.get("reason") or "").strip()
    if not direction or reason in {"", "待分析"}:
        return None
    positive = direction in {"positive", "bullish", "利多", "看涨"}
    negative = direction in {"negative", "bearish", "利空", "看跌"}
    neutral = direction in {"neutral", "中性"}
    if not (positive or negative or neutral):
        return None
    return {
        "id": None,
        "asset_scope": "cgb",
        "instrument_id": "ALL",
        "target_metric": "yield",
        "target_direction": "down" if positive else "up" if negative else "flat",
        "market_effect": "bullish" if positive else "bearish" if negative else "neutral",
        "analysis_state": "impact_identified" if not neutral else "no_significant_impact",
        "horizon": item.get("horizon"),
        "reason": reason,
        "model_name": item.get("model"),
        "prompt_version": "legacy-analysis-adapter-v1",
        "legacy_adapter": True,
    }


def _attach_asset_impacts(items: List[Dict[str, Any]], *, model=None) -> List[Dict[str, Any]]:
    """批量附加真实 P2 记录；迁移未执行时旧新闻接口仍保持可用。"""
    if not items:
        return items
    from backend.event_analysis.policy import news_eligible
    from backend.repositories.news_research_repository import NewsResearchRepository

    new_ids = [int(item["id"]) for item in items if news_eligible({
        "pub_time": item.get("publish_time") or item.get("pub_time"),
    })]
    if new_ids:
        current = NewsResearchRepository.from_environment().project_news_many(new_ids, asset_scope="cgb", model=model)
        for item in items:
            if int(item["id"]) in current:
                item.update(current[int(item["id"])], analysis_process=None, analyses=[],
                            selected_model=current[int(item["id"])]["model"])
                item["source"] = current[int(item["id"])]["source_name"]
    historical = [item for item in items if int(item["id"]) not in new_ids]
    if not historical:
        return items
    try:
        impact_map = EventAnalysisRepository.from_environment().list_impacts_by_news_ids(
            [int(item["id"]) for item in historical]
        )
    except Exception as exc:
        if _is_missing_table_error(exc):
            logger.info("P2 事件影响表尚未部署，新闻接口降级为旧分析视图")
        else:
            logger.warning("P2 事件影响读取失败，新闻接口降级为旧分析视图", exc_info=True)
        impact_map = {}
    for item in historical:
        impacts = list(impact_map.get(int(item["id"]), []))
        if not any(impact.get("asset_scope") == "cgb" for impact in impacts):
            legacy = _legacy_cgb_impact(item)
            if legacy:
                impacts.insert(0, legacy)
        item["asset_impacts"] = impacts
    return items


def _priority_cases() -> str:
    """模型优先级 SQL CASE 片段（来源唯一：db_analysis.AnalysisQueries）。"""
    return AnalysisQueries.priority_case_sql()


def _serialize_news_item(
    r: Dict[str, Any],
    *,
    include_content: bool = False,
    selected: Optional[Dict[str, Any]] = None,
    analyses: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """把 news 行（DictCursor）序列化为前端新闻项。

    single/best 视图在 SQL 中已联结 analysis（row 自带 direction/horizon/reason/model），
    传入 ``selected=None`` 直接取行内列；all 视图在 Python 侧选最佳分析，传入
    ``selected``（含 direction/horizon/reason/model）与 ``analyses``（全量模型列表）。
    """
    sel = selected if selected is not None else r
    return {
        "id": r["id"],
        "title": r["title"],
        "publish_time": r["pub_time"],
        "source": mask_news_source(r["source"]),
        "source_key": r["source"],
        "source_url": r["url"],
        "global_uid": r["global_uid"],
        "author": r["author"],
        "source_news_id": r["source_news_id"],
        "direction": sel.get("direction"),
        "horizon": sel.get("horizon"),
        "reason": sel.get("reason"),
        "model": sel.get("model"),
        "selected_model": sel.get("model"),
        "analyses": analyses if analyses is not None else [],
        **({"content": r["content"]} if include_content else {}),
    }


def _keyword_like_filter(keywords: List[str]) -> tuple[str, List[str]]:
    """构造标题/正文关键词过滤片段（逗号分词，命中任意一个即返回）。

    返回 (SQL片段, 参数)。SQL 片段以 AND 开头，依赖表别名 n。
    """
    if not keywords:
        return "", []

    conds = " OR ".join(
        "(n.title LIKE %s OR n.content LIKE %s)" for _ in keywords
    )
    params = [f"%{kw}%" for kw in keywords for _ in (0, 1)]
    return f"AND ({conds})", params


def _attach_best_analysis(
    news_rows: List[tuple], model: Optional[str] = None
) -> Dict[int, Dict[str, Any]]:
    """为 (id, title, pub_time, source_key) 行附加优先级最高的 analysis。

    返回 {news_id: {id, title, publish_time, source, direction, horizon, reason,
                    model, selected_model}}，不保证输入顺序。
    """
    if not news_rows:
        return {}

    news_ids = [r[0] for r in news_rows]
    placeholders = build_in_placeholders(news_ids)
    analysis_sql = (
        "SELECT news_id, direction, horizon, reason, model FROM analysis "
        f"WHERE news_id IN ({placeholders})"
    )
    analysis_params: List[Any] = list(news_ids)
    if model:
        analysis_sql += " AND model = %s"
        analysis_params.append(model)

    analysis_rows = execute_query(
        analysis_sql, tuple(analysis_params), one=False
    )

    analyses_by_news: Dict[int, List[Dict[str, Any]]] = {}
    for news_id, direction, horizon, reason, model_name in analysis_rows:
        analyses_by_news.setdefault(news_id, []).append(
            {
                "direction": direction or "中性",
                "horizon": horizon or "短期",
                "reason": reason or "待分析",
                "model": model_name,
            }
        )

    priority_rank = {m: i for i, m in enumerate(ANALYSIS_MODEL_PRIORITY)}
    out: Dict[int, Dict[str, Any]] = {}
    for row in news_rows:
        nid, title, pub_time, source_key = row
        current_analyses = analyses_by_news.get(nid, [])
        if current_analyses:
            selected = sorted(
                current_analyses, key=lambda x: priority_rank.get(x["model"], 999)
            )[0]
        else:
            selected = {
                "direction": "中性",
                "horizon": "短期",
                "reason": "待分析",
                "model": model or "default",
            }
        out[nid] = {
            "id": nid,
            "title": title,
            "publish_time": pub_time,
            "source": mask_news_source(source_key),
            "direction": selected["direction"],
            "horizon": selected["horizon"],
            "reason": selected["reason"],
            "model": selected["model"],
            "selected_model": selected["model"],
        }
    return out


@router.get("/yields")
def get_yields(start: str, end: str, type: str = Query("10年")):
    try:
        return ok(DBOperations.get_yield_series_by_period(start, end, type))
    except Exception as exc:
        logger.exception("yield 序列查询失败")
        raise HTTPException(
            status_code=500,
            detail=(
                "数据库表不存在或数据未初始化: "
                f"{exc}. 请运行 python init_yield_db.py 初始化数据库"
            ),
        ) from exc


def query_news(
    *,
    date: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    source: Optional[str] = None,
    keyword: Optional[str] = None,
    model: Optional[str] = None,
    view: str = "best",
    include_content: bool = False,
    limit: Optional[int] = None,
    offset: int = 0,
    asset_scope: Optional[str] = None,
    instrument_id: Optional[str] = None,
    horizon: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Spec: 纯 Python 新闻列表查询（供 HTTP 路由与后台服务层共用）
    1. 接口: query_news(...) -> List[Dict[str, Any]]，返回原始列表（不含 ok() 外壳）。
    2. 参数与返回值: 所有参数均为原生 Python 类型，禁止出现 FastAPI Query/Depends 默认对象；
       返回每条新闻序列化字典并附加资产影响（_attach_asset_impacts）。
    3. 核心行为: 按 date > (start_date, end_date) > 最近 7 天筛选日期，支持 source/keyword 逗号分隔过滤
       及 best / single / all 三种视图，按 pub_time DESC 排序。
    4. 边界条件: 非法 view 回退为 "best"；single 视图未传 model 时回退默认分析模型；无匹配返回 []。
    5. 不变量: 只读查询，不修改任何数据库状态；同一查询口径与 /sapi/news 路由保持一致。
    """
    if asset_scope is not None:
        from backend.repositories.news_research_repository import NewsResearchRepository

        if asset_scope not in {"cgb", "credit", "futures", "ust"}:
            raise ValueError("无效资产范围")
        first = date or start_date
        last = date or end_date
        end_value = datetime.fromisoformat(last) + timedelta(days=1) - timedelta(microseconds=1) if last else None
        current = NewsResearchRepository.from_environment().news_window(
            start=first, end=end_value, days=None if first else 7, source=source, keyword=keyword,
            asset_scope=asset_scope, instrument_id=instrument_id, horizon=horizon,
            include_content=include_content, model=model,
        )
        current.sort(key=lambda n: (str(n["pub_time"]), n["id"]), reverse=True)
        return current[offset:offset + limit] if limit is not None else current[offset:]
    params: List[Any] = []
    date_filter = ""

    if date:
        date_filter = "DATE(n.pub_time) = %s"
        params = [date]
    elif start_date and end_date:
        date_filter = "DATE(n.pub_time) BETWEEN %s AND %s"
        params = [start_date, end_date]
    else:
        default_end = datetime.now().strftime("%Y-%m-%d")
        default_start = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        date_filter = "DATE(n.pub_time) BETWEEN %s AND %s"
        params = [default_start, default_end]

    source_filter = ""
    if source:
        sources = [s.strip() for s in source.split(",") if s.strip()]
        if sources:
            placeholders = build_in_placeholders(sources)
            source_filter = f"AND n.source IN ({placeholders})"
            params.extend(sources)

    keyword_filter = ""
    if keyword:
        kw_list = [k.strip() for k in keyword.split(",") if k.strip()]
        if kw_list:
            keyword_filter, kw_params = _keyword_like_filter(kw_list)
            params.extend(kw_params)

    # 对外开放：可选返回正文 + 可选分页（只在显式给 limit 时生效，保持原默认行为）
    content_col = ", n.content" if include_content else ""
    pagination_clause = ""
    if limit is not None:
        pagination_clause = " LIMIT %s OFFSET %s"
        params.extend([limit, offset])

    effective_view = view if view in ("best", "single", "all") else "best"
    if effective_view == "single" and not model:
        model = get_default_analysis_model_name()

    with get_db_connection() as conn:
        cur = conn.cursor(pymysql.cursors.DictCursor)

        if effective_view == "single":
            cur.execute(
                f"""
                SELECT n.id, n.title, n.pub_time, n.source, n.url, n.global_uid,
                       n.author, n.source_news_id{content_col},
                       COALESCE(a.direction, '中性') as direction,
                       COALESCE(a.horizon, '短期') as horizon,
                       COALESCE(a.reason, '待分析') as reason,
                       COALESCE(a.model, %s) as model
                FROM news n
                LEFT JOIN analysis a ON a.news_id = n.id AND a.model = %s
                WHERE {date_filter} {source_filter} {keyword_filter}
                ORDER BY n.pub_time DESC
                {pagination_clause}
                """,
                [model, model] + params,
            )
            rows = cur.fetchall()
            return _attach_asset_impacts(
                [_serialize_news_item(r, include_content=include_content) for r in rows], model=model,
            )

        if effective_view == "best":
            cur.execute(
                f"""
                SELECT n.id, n.title, n.pub_time, n.source, n.url, n.global_uid,
                       n.author, n.source_news_id{content_col},
                       COALESCE(a.direction, '中性') as direction,
                       COALESCE(a.horizon, '短期') as horizon,
                       COALESCE(a.reason, '待分析') as reason,
                       COALESCE(a.model, 'default') as model
                FROM news n
                {AnalysisQueries.best_analysis_join()}
                WHERE {date_filter} {source_filter} {keyword_filter}
                ORDER BY n.pub_time DESC
                {pagination_clause}
                """,
                params,
            )
            rows = cur.fetchall()
            return _attach_asset_impacts(
                [_serialize_news_item(r, include_content=include_content) for r in rows]
            )

        cur.execute(
            f"""
            SELECT n.id, n.title, n.pub_time, n.source, n.url, n.global_uid,
                   n.author, n.source_news_id{content_col}
            FROM news n
            WHERE {date_filter} {source_filter} {keyword_filter}
            ORDER BY n.pub_time DESC
            {pagination_clause}
            """,
            params,
        )
        news_rows = cur.fetchall()
        if not news_rows:
            return []

        news_ids = [r["id"] for r in news_rows]
        placeholders = build_in_placeholders(news_ids)
        analysis_sql = f"""
            SELECT news_id, direction, horizon, reason, model
            FROM analysis
            WHERE news_id IN ({placeholders})
        """
        analysis_params: List[Any] = list(news_ids)
        if model:
            analysis_sql += " AND model = %s"
            analysis_params.append(model)

        cur.execute(analysis_sql, analysis_params)
        analysis_rows = cur.fetchall()

    analyses_by_news: Dict[int, List[Dict[str, Any]]] = {}
    for a in analysis_rows:
        analyses_by_news.setdefault(a["news_id"], []).append(
            {
                "direction": a["direction"] or "中性",
                "horizon": a["horizon"] or "短期",
                "reason": a["reason"] or "待分析",
                "model": a["model"],
            }
        )

    priority_rank = {m: i for i, m in enumerate(ANALYSIS_MODEL_PRIORITY)}
    result: List[Dict[str, Any]] = []

    for row in news_rows:
        current_analyses = analyses_by_news.get(row["id"], [])
        if current_analyses:
            selected = sorted(
                current_analyses, key=lambda x: priority_rank.get(x["model"], 999)
            )[0]
        else:
            selected = {
                "direction": "中性",
                "horizon": "短期",
                "reason": "待分析",
                "model": model or "default",
            }

        result.append(
            _serialize_news_item(
                row,
                include_content=include_content,
                selected=selected,
                analyses=current_analyses,
            )
        )

    return _attach_asset_impacts(result)


@router.get("/news")
def get_news(
    date: Optional[str] = Query(None, description="单个日期查询，格式 YYYY-MM-DD"),
    start_date: Optional[str] = Query(
        None, description="时间段开始日期，格式 YYYY-MM-DD"
    ),
    end_date: Optional[str] = Query(
        None, description="时间段结束日期，格式 YYYY-MM-DD"
    ),
    source: Optional[str] = Query(
        None, description="新闻源过滤，多个用逗号分隔，如 wallstreetcn,yicai"
    ),
    keyword: Optional[str] = Query(
        None, description="关键词检索，多个用逗号分隔，命中标题或正文任意一个即可"
    ),
    model: Optional[str] = Query(
        None, description="模型短名，用于 single/all 视图过滤"
    ),
    view: str = Query("best", description="best | single | all"),
    include_content: bool = Query(
        False, description="是否在列表返回新闻正文（content），供外部批量消费"
    ),
    limit: Optional[int] = Query(
        None,
        ge=1,
        le=5000,
        description="可选：返回条数上限，缺省返回全部匹配项；配合 offset 分页",
    ),
    offset: int = Query(0, ge=0, description="可选：配合 limit 使用的跳过条数"),
    asset_scope: str | None = None,
    instrument_id: str | None = None,
    horizon: str | None = None,
):
    return ok(
        query_news(
            date=date,
            start_date=start_date,
            end_date=end_date,
            source=source,
            keyword=keyword,
            model=model,
            view=view,
            include_content=include_content,
            limit=limit,
            offset=offset,
            asset_scope=asset_scope, instrument_id=instrument_id, horizon=horizon,
        )
    )


@router.get("/news/sources")
def get_news_sources():
    return ok({
        "sources": [
            {"key": key, "name": mask_news_source(key), "enabled": True}
            for key in NEWS_SOURCES
        ]
    })


@router.get("/news/latest-trading-day")
def get_latest_publish_day():
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT MAX(DATE(pub_time))
                FROM news
                WHERE pub_time IS NOT NULL
                """)
            result = cursor.fetchone()
            latest_date = (
                result[0]
                if result and result[0]
                else datetime.now().strftime("%Y-%m-%d")
            )
    return ok({"latest_date": latest_date})


@router.get("/news/similar")
def similar_news(news_id: int, top_k: int = 5):
    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT content FROM news WHERE id=%s", (news_id,))
        row = cur.fetchone()
        if not row:
            return ok([])
        content = row[0]
        store = get_faiss_store()
        query_emb = store.model.encode(
            [content], normalize_embeddings=True, convert_to_numpy=True
        ).astype("float32")
        results = store.search_by_vector(query_emb, top_k + 1)

        out = []
        for item in results:
            nid = item["news_id"]
            score = item["score"]
            if nid == news_id:
                continue
            cur.execute("SELECT title FROM news WHERE id=%s", (nid,))
            row = cur.fetchone()
            if row:
                out.append({"news_id": nid, "score": round(score, 3), "title": row[0]})
            if len(out) >= top_k:
                break
    return ok(out)


@router.get("/news/search")
def search_news(
    q: str = Query(..., description="检索关键词，逗号分隔多个（命中任意一个即满足）"),
    start_date: Optional[str] = Query(None, description="开始日期 YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD"),
    top_k: int = Query(30, ge=1, le=200),
    model: Optional[str] = Query(None, description="模型短名，用于 best 分析回填"),
):
    """新闻检索：先精确关键词匹配（标题/正文 LIKE），再 FAISS 语义联想兜底。

    返回按相关度排序的新闻列表，每条附带命中关键词与语义相似度。
    """
    keywords = [k.strip() for k in q.split(",") if k.strip()]
    if not keywords:
        return ok({"query": {"q": q, "keywords": keywords}, "total": 0, "items": []})

    # 日期过滤（可选）
    date_filter = ""
    date_params: List[Any] = []
    if start_date and end_date:
        date_filter = "AND DATE(n.pub_time) BETWEEN %s AND %s"
        date_params = [start_date, end_date]
    elif start_date:
        date_filter = "AND DATE(n.pub_time) >= %s"
        date_params = [start_date]
    elif end_date:
        date_filter = "AND DATE(n.pub_time) <= %s"
        date_params = [end_date]

    # 1. 精确关键词匹配（命中关键词数越多越靠前；SELECT 段占位符在 WHERE 段之前）
    like_conds = " OR ".join(
        "(n.title LIKE %s OR n.content LIKE %s)" for _ in keywords
    )
    match_cases = " + ".join(
        "(CASE WHEN n.title LIKE %s OR n.content LIKE %s THEN 1 ELSE 0 END)"
        for _ in keywords
    )
    case_params = [f"%{k}%" for k in keywords for _ in (0, 1)]
    like_params = [f"%{k}%" for k in keywords for _ in (0, 1)]
    exact_rows: List[tuple] = []
    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            f"""
            SELECT n.id, n.title, n.pub_time, n.source, n.url, n.global_uid,
                   n.author, n.source_news_id, {match_cases} AS matched_count
            FROM news n
            WHERE ({like_conds}) {date_filter}
            ORDER BY matched_count DESC, n.pub_time DESC
            LIMIT %s
            """,
            case_params + like_params + date_params + [top_k],
        )
        exact_rows = cur.fetchall()

    # 2. 语义召回（FAISS 向量：无字面命中也能召回相关新闻）
    semantic_map: Dict[int, float] = {}
    semantic_rows: List[tuple] = []
    try:
        store = get_faiss_store()
        results = store.search(" ".join(keywords), top_k=max(top_k * 3, 50))
        semantic_map = {item["news_id"]: item["score"] for item in results}
        exact_ids = {r[0] for r in exact_rows}
        sem_ids = [nid for nid in semantic_map if nid not in exact_ids]
        if sem_ids:
            placeholders = build_in_placeholders(sem_ids)
            with get_db_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    f"""
                    SELECT n.id, n.title, n.pub_time, n.source, n.url, n.global_uid,
                           n.author, n.source_news_id, 0 AS matched_count
                    FROM news n
                    WHERE n.id IN ({placeholders}) {date_filter}
                    """,
                    sem_ids + date_params,
                )
                semantic_rows = cur.fetchall()
    except Exception:
        logger.exception("news/search 语义检索失败，降级为关键词精确匹配")

    all_rows = exact_rows + semantic_rows
    if not all_rows:
        return ok({
            "query": {"q": q, "keywords": keywords},
            "total": 0,
            "items": [],
        })

    # 3. 读取正文用于计算每个关键词的命中情况（前端可据此高亮）
    content_map: Dict[int, str] = {}
    all_ids = list({r[0] for r in all_rows})
    content_rows = execute_query(
        f"SELECT id, content FROM news WHERE id IN ({','.join(['%s'] * len(all_ids))})",
        tuple(all_ids),
        one=False,
    )
    for cid, content in content_rows:
        content_map[cid] = content or ""

    merged: List[Dict[str, Any]] = []
    for r in all_rows:
        nid, title, pub_time, source_key, url, gid, author, src_nid, _sql_count = r
        text = f"{title or ''} {content_map.get(nid, '')}"
        matched_keywords = [k for k in keywords if k in text]
        merged.append(
            {
                "id": nid,
                "title": title,
                "publish_time": pub_time,
                "_source_key": source_key,
                "source_key": source_key,
                "source_url": url,
                "global_uid": gid,
                "author": author,
                "source_news_id": src_nid,
                "matched_count": len(matched_keywords),
                "matched_keywords": matched_keywords,
                "semantic_score": semantic_map.get(nid),
            }
        )

    merged.sort(
        key=lambda x: (
            x["matched_count"],
            x["semantic_score"] if x["semantic_score"] is not None else 0,
            x["publish_time"].timestamp() if x["publish_time"] else 0,
        ),
        reverse=True,
    )
    merged = merged[:top_k]

    # 4. 回填 best 分析方向/原因
    best_map = _attach_best_analysis(
        [
            (x["id"], x["title"], x["publish_time"], x["_source_key"])
            for x in merged
        ],
        model=model,
    )
    items = []
    for x in merged:
        item = best_map.get(x["id"]) or {}
        item = dict(item)
        item.update(
            {
                "matched_keywords": x["matched_keywords"],
                "matched_count": x["matched_count"],
                "semantic_score": x["semantic_score"],
            }
        )
        for extra in ("source_key", "source_url", "global_uid", "author", "source_news_id"):
            item[extra] = x.get(extra)
        items.append(item)

    items = _attach_asset_impacts(items, model=model)
    return ok({
        "query": {"q": q, "keywords": keywords},
        "total": len(items),
        "items": items,
    })


@router.get("/news/{news_id}")
def get_news_detail(
    news_id: int,
    model: Optional[str] = Query(None, description="模型短名，不传则按优先级取 best"),
    include_all_models: bool = Query(False, description="是否返回多模型结果"),
):
    news_row = execute_query(
        """
        SELECT id, title, pub_time, content, source, url, global_uid, author, source_news_id
        FROM news
        WHERE id = %s
        """,
        (news_id,),
        one=True,
    )
    if not news_row:
        raise HTTPException(status_code=404, detail="新闻不存在")

    content_block_rows = execute_query(
        """
        SELECT id, news_id, block_type, block_order, content,
               heading_level, image_url, image_alt, image_width,
               table_caption, table_unit, table_headers, table_rows, created_at
        FROM news_content_blocks
        WHERE news_id = %s
        ORDER BY block_order ASC
        """,
        (news_id,),
        one=False,
    )

    content_blocks = []
    for block_row in content_block_rows:
        block = {
            "id": block_row[0],
            "news_id": block_row[1],
            "block_type": block_row[2],
            "block_order": block_row[3],
            "content": block_row[4],
            "heading_level": block_row[5],
            "image_url": block_row[6],
            "image_alt": block_row[7],
            "image_width": block_row[8],
            "table_caption": block_row[9],
            "table_unit": block_row[10],
            "table_headers": None,
            "table_rows": None,
            "created_at": block_row[13],
        }
        if block_row[11]:
            try:
                block["table_headers"] = json.loads(block_row[11])
            except (json.JSONDecodeError, ValueError):
                pass
        if block_row[12]:
            try:
                block["table_rows"] = json.loads(block_row[12])
            except (json.JSONDecodeError, ValueError):
                pass
        content_blocks.append(block)

    from backend.event_analysis.policy import news_eligible

    if news_eligible({"pub_time": news_row[2]}):
        from backend.repositories.news_research_repository import NewsResearchRepository

        projected = NewsResearchRepository.from_environment().project_news_many(
            [news_id], asset_scope="cgb", model=model, include_content=True, include_all_factors=True,
        ).get(news_id, {})
        payload = {"id": news_row[0], "title": news_row[1],
                   "publish_time": str(news_row[2]), "content": news_row[3],
                   "source_url": news_row[5], "global_uid": news_row[6], "content_blocks": content_blocks,
                   "author": news_row[7], "source_news_id": news_row[8], **projected}
        payload.update(source=mask_news_source(news_row[4]), selected_model=payload.get("model"),
                       analysis_process=None, analyses=[], factors=[])
        return ok(payload)

    all_analysis_rows = execute_query(
        """
        SELECT direction, horizon, reason, model, process_json
        FROM analysis
        WHERE news_id = %s
        """,
        (news_id,),
        one=False,
    )

    selected_model, selected_analysis, analyses_by_model = _select_detail_analysis(
        all_analysis_rows, model
    )

    def _query_factors_for_model(model_name: str) -> List[Dict[str, Any]]:
        factor_rows = execute_query(
            """
            SELECT f.code, f.name, f.category, nf.direction, nf.driver
            FROM news_factor nf
            JOIN factor f ON nf.factor_id = f.id
            WHERE nf.news_id = %s AND nf.model = %s
            ORDER BY f.code ASC
            """,
            (news_id, model_name),
            one=False,
        )
        return [
            {
                "code": r[0],
                "name": r[1] or r[0],
                "category": r[2],
                "direction": r[3],
                "driver": r[4],
            }
            for r in factor_rows
        ]

    selected_factors = _query_factors_for_model(selected_model) if selected_model else []
    analyses_payload: List[Dict[str, Any]] = []
    if include_all_models:
        for model_name, analysis_data in analyses_by_model.items():
            analyses_payload.append(
                {**analysis_data, "factors": _query_factors_for_model(model_name)}
            )

    source_key = news_row[4] if news_row[4] else ""
    source_display = mask_news_source(source_key)
    payload = {
        "id": news_row[0],
        "title": news_row[1],
        "publish_time": news_row[2],
        "content": news_row[3],
        "content_blocks": content_blocks,
        "source": source_display,
        "source_key": source_key,
        "source_url": news_row[5],
        "global_uid": news_row[6],
        "author": news_row[7],
        "source_news_id": news_row[8],
        "direction": selected_analysis["direction"],
        "horizon": selected_analysis["horizon"],
        "reason": selected_analysis["reason"],
        "model": selected_analysis["model"],
        "analysis_process": selected_analysis.get("analysis_process"),
        "selected_model": selected_model,
        "factors": selected_factors,
        "analyses": analyses_payload,
    }
    payload.update(public_event=None, asset_impacts=[], research_factors=[],
                   factor_analysis={"status": "not_started"}, multi_asset_synthesis=None,
                   synthesis_analysis={"status": "not_started"})
    legacy = _legacy_cgb_impact(payload)
    if legacy:
        payload["asset_impacts"].append(legacy)
    from backend.repositories.news_research_repository import score_payload

    saved = execute_query("SELECT importance_score,signals_json,top_category,score_version FROM news_importance_score WHERE news_id=%s AND score_version='v1'", (news_id,), one=True)
    row = dict(zip(("importance_score", "signals_json", "top_category", "score_version"), saved)) if saved else None
    payload.update(score_payload({"pub_time": news_row[2]}, row))

    return ok(payload)


@router.get("/factor/{factor_code}/news")
def get_news_by_factor(
    factor_code: str,
    model: Optional[str] = Query(None, description="模型短名，不传则按优先级返回 best"),
):
    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, name, category, factor_type FROM factor WHERE code = %s",
            (factor_code,),
        )
        factor_row = cur.fetchone()
        if not factor_row:
            raise HTTPException(status_code=404, detail="因子不存在")

        factor_id = factor_row[0]
        factor_name = factor_row[1] or factor_code
        factor_category = factor_row[2]
        priority_cases = _priority_cases()

        if model:
            cur.execute(
                """
                SELECT DISTINCT n.id, n.title, n.pub_time, DATE(n.pub_time) as publish_date,
                       n.url, n.global_uid, n.source,
                       COALESCE(a.direction, '中性') as direction,
                       COALESCE(a.horizon, '短期') as horizon,
                       nf.direction as factor_direction,
                       nf.model as model
                FROM news_factor nf
                JOIN news n ON nf.news_id = n.id
                LEFT JOIN analysis a ON a.news_id = n.id AND a.model = nf.model
                WHERE nf.factor_id = %s AND nf.model = %s
                ORDER BY DATE(n.pub_time) DESC, n.pub_time DESC
                """,
                (factor_id, model),
            )
        else:
            cur.execute(
                f"""
                SELECT DISTINCT n.id, n.title, n.pub_time, DATE(n.pub_time) as publish_date,
                       n.url, n.global_uid, n.source,
                       COALESCE(a.direction, '中性') as direction,
                       COALESCE(a.horizon, '短期') as horizon,
                       nf.direction as factor_direction,
                       nf.model as model
                FROM news_factor nf
                JOIN news n ON nf.news_id = n.id
                LEFT JOIN analysis a ON a.news_id = n.id AND a.model = nf.model
                WHERE nf.factor_id = %s
                  AND nf.model = (
                      SELECT nf2.model
                      FROM news_factor nf2
                      WHERE nf2.news_id = n.id AND nf2.factor_id = nf.factor_id
                      ORDER BY CASE nf2.model
                          {priority_cases}
                          ELSE 999
                      END
                      LIMIT 1
                  )
                ORDER BY DATE(n.pub_time) DESC, n.pub_time DESC
                """,
                (factor_id,),
            )
        rows = cur.fetchall()

    news_list = [
        {
            "id": r[0],
            "title": r[1],
            "publish_time": r[2],
            "publish_date": r[3],
            "source": r[6] or "",
            "source_url": r[4] or "",
            "global_uid": r[5],
            "direction": r[7],
            "horizon": r[8],
            "factor_direction": r[9],
            "model": r[10],
        }
        for r in rows
    ]

    return ok({
        "factor": {
            "code": factor_code,
            "name": factor_name,
            "category": factor_category,
        },
        "news": news_list,
        "count": len(news_list),
    })


@router.get("/news/{news_id}/yield")
def get_news_yield_data(
    news_id: int,
    period: str = Query("10年"),
    window_before: int = Query(10),
    window_after: int = Query(10),
):
    data, window_start, window_end = get_yield_window_by_news_id(
        news_id=news_id,
        window_before=window_before,
        window_after=window_after,
        period=period,
    )

    if not data:
        raise HTTPException(status_code=404, detail="新闻不存在或无法获取收益率数据")

    news_info = DBOperations.get_news_by_id(news_id)
    publish_date_str = news_info.get("publish_date") if news_info else None

    base_value = None
    relative_changes = []
    if publish_date_str:
        for item in data:
            if item["date"] == publish_date_str:
                base_value = item["value"]
                break
    if base_value is None and data:
        base_value = data[0]["value"]

    if base_value is not None:
        relative_changes = [
            {
                "date": item["date"],
                "change": round((item["value"] - base_value) / base_value * 100, 4),
            }
            for item in data
        ]

    return ok({
        "news_id": news_id,
        "period": period,
        "publish_date": publish_date_str,
        "data": data,
        "relative_changes": relative_changes,
        "window_before": window_before,
        "window_after": window_after,
        "window_start": window_start,
        "window_end": window_end,
    })
