"""
发现页 API — 单页合并方案（新闻发现 + 市场数据）
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from backend.common.api_response import ok
from backend.common.database import build_in_placeholders, get_db_connection
from backend.common.db_analysis import AnalysisQueries
from backend.common.pagination import paginated_payload
from backend.common.ttl_cache import TTLCache
from backend.config.config import (
    API_PREFIX,
    NEWS_SOURCE_LABELS,
    RECOMMEND_DECAY_LAMBDA,
    RECOMMEND_MAX_WINDOW_DAYS,
    RECOMMEND_SCORE_VERSION,
    RECOMMEND_WINDOW_DAYS,
)
from backend.recommend.importance import (
    DIRECTION_WORDS,
    FINAL_SCORE_EXPR,
    normalize_direction,
    parse_score_signals,
)
from backend.recommend.rankings import build_rankings
from backend.repositories.forecast_report_repository import ForecastReportRepository

logger = logging.getLogger(__name__)
router = APIRouter(prefix=API_PREFIX, tags=["discover"])


def _forecast_repository() -> ForecastReportRepository:
    return ForecastReportRepository.from_environment()


def _date_key(value: Any) -> str:
    """Return an ISO business date without confusing it with response time."""
    return value.strftime("%Y-%m-%d") if hasattr(value, "strftime") else str(value)


def _generated_at() -> str:
    return datetime.now(timezone.utc).isoformat()


def _map_direction(d, default=None):
    """把分析侧方向归一化为前端约定的 positive/negative；无方向/未知返回 default。

    词表收敛到 recommend.importance.DIRECTION_WORDS 单点维护，SQL 筛选与
    Python 映射共用同一份归一化来源。
    """
    return normalize_direction(d) or default
# 按新闻选最高优先级模型的 analysis 的关联子句（discover / returns 共用同一来源）
_BEST_ANALYSIS_JOIN = AnalysisQueries.best_analysis_join()

# 排行榜进程内缓存：TTL 120s，key=(days)，分页新闻流不缓存
_rankings_cache: TTLCache[Dict[str, Any]] = TTLCache(ttl_seconds=120)

_ASSET_SCOPE_LABELS: Dict[str, str] = {
    "cgb": "中国国债",
    "credit": "信用债",
    "futures": "国债期货",
    "ust": "美债",
}
_MARKET_EFFECT_LABELS: Dict[str, str] = {
    "bullish": "利多",
    "bearish": "利空",
    "neutral": "中性",
}


# ── 1. 发现页新闻列表 ──────────────────────────────────────────────────


def _enrich_news_items(news_rows: List[tuple]) -> List[Dict[str, Any]]:
    """对分页主查询结果批量补缩略图/最佳模型分析/因子，并合并打分列。

    两排序模式共用：latest 模式打分四列恒为 NULL，输出可空字段。
    """
    news_ids = [r[0] for r in news_rows]

    # 批量取缩略图
    with get_db_connection() as conn:
        cur = conn.cursor()
        ph = build_in_placeholders(news_ids)
        cur.execute(f"""
            SELECT news_id, image_url FROM news_content_blocks
            WHERE news_id IN ({ph}) AND block_type='image'
            ORDER BY news_id, block_order
        """, news_ids)
        thumb_rows = cur.fetchall()

    thumbs: Dict[int, str] = {}
    for nid, url in thumb_rows:
        if nid not in thumbs:
            thumbs[nid] = url

    # 批量取 analysis
    with get_db_connection() as conn:
        cur = conn.cursor()
        ph = build_in_placeholders(news_ids)
        cur.execute(f"""
            SELECT news_id, direction, reason
            FROM analysis
            WHERE news_id IN ({ph}) AND model IN ('doubao','glm','kimi')
            ORDER BY news_id, CASE model WHEN 'glm' THEN 0 WHEN 'kimi' THEN 1 ELSE 2 END
        """, news_ids)
        analysis_rows = cur.fetchall()

    # 按最佳模型取一条分析（glm 优先，其次 kimi，历史 doubao 兜底）
    analysis_map: Dict[int, tuple] = {}
    for nid, adir, areason in analysis_rows:
        if nid not in analysis_map:
            analysis_map[nid] = (adir, areason)

    # 批量取因子
    with get_db_connection() as conn:
        cur = conn.cursor()
        ph = build_in_placeholders(news_ids)
        cur.execute(f"""
            SELECT nf.news_id, f.id, f.name
            FROM news_factor nf JOIN factor f ON nf.factor_id = f.id
            WHERE nf.news_id IN ({ph})
        """, news_ids)
        factor_rows = cur.fetchall()

    factors_map: Dict[int, List[Dict]] = {}
    for nid, fid, fname in factor_rows:
        factors_map.setdefault(nid, []).append({"id": fid, "name": fname})

    # 批量取已通过分析的四资产事件影响（仅真实存在记录的资讯返回，无记录则为空数组）
    asset_impacts_map: Dict[int, List[Dict[str, Any]]] = {}
    try:
        with get_db_connection() as conn:
            cur = conn.cursor()
            ph = build_in_placeholders(news_ids)
            cur.execute(
                f"""
                SELECT t.news_id, i.asset_scope, i.instrument_id, i.market_effect,
                       i.target_direction, i.horizon
                FROM research_event_analysis_task t
                JOIN research_event_impact i ON i.event_id = t.event_id
                WHERE t.news_id IN ({ph})
                  AND t.status = 'completed'
                  AND i.is_current = 1
                  AND i.analysis_state = 'impact_identified'
                  AND i.market_effect IN ('bullish', 'bearish', 'neutral')
                ORDER BY t.news_id, COALESCE(i.confidence, 0) DESC, i.generated_at DESC
                """,
                news_ids,
            )
            impact_rows = cur.fetchall()
        seen_impacts: set[tuple[int, str, str]] = set()
        for nid, scope, instrument_id, effect, target_dir, horizon in impact_rows:
            if scope not in _ASSET_SCOPE_LABELS:
                continue
            inst = (instrument_id or "ALL").strip() or "ALL"
            dedup_key = (nid, scope, inst)
            if dedup_key in seen_impacts:
                continue
            bucket = asset_impacts_map.setdefault(nid, [])
            if len(bucket) >= 4:
                continue
            seen_impacts.add(dedup_key)
            bucket.append({
                "asset_scope": scope,
                "asset_label": _ASSET_SCOPE_LABELS[scope],
                "instrument_id": inst,
                "market_effect": effect,
                "direction_label": _MARKET_EFFECT_LABELS.get(effect, "中性"),
                "target_direction": target_dir,
                "horizon": horizon,
            })
    except Exception as exc:
        logger.warning("discover/news: 批量查询资产影响降级为空: %s", exc)

    items = []
    for r in news_rows:
        nid, title, pub_time, src, url, gid = r[:6]
        importance, final_score, signals, top_category = r[6:]
        adir, areason = analysis_map.get(nid, (None, ""))
        items.append({
            "id": nid,
            "title": title or "",
            "summary": "",
            "pub_time": pub_time.strftime("%Y-%m-%d %H:%M:%S") if pub_time else "",
            "source": src or "",
            "source_name": NEWS_SOURCE_LABELS.get(src, src or ""),
            "source_url": url or "",
            "global_uid": gid,
            "thumbnail": thumbs.get(nid),
            "direction": adir,
            "reason": areason or "",
            "factors": factors_map.get(nid, []),
            "asset_impacts": asset_impacts_map.get(nid, []),
            "importance_score": float(importance) if importance is not None else None,
            "final_score": round(float(final_score), 4) if final_score is not None else None,
            "score_signals": parse_score_signals(signals),
            "top_category": top_category,
        })

    return items


@router.get("/discover/news")
def discover_news(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    direction: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    sort: Optional[str] = Query("latest"),
    days: Optional[int] = Query(None, ge=1, le=90),
    asset_scope: Optional[str] = Query(None, description="仅筛选已有真实影响记录的 cgb/credit/futures/ust"),
):
    """新闻流。sort=latest 时间倒序（默认）；sort=recommend 按重要性分×时间衰减排序。"""
    sort = sort if sort in ("latest", "recommend") else "latest"
    offset = (page - 1) * page_size

    where_clauses = ["1=1"]
    where_params: List[Any] = []

    dir_join = ""
    if direction in DIRECTION_WORDS:
        # 按最佳模型（glm 优先，历史 doubao 兜底）取方向，SQL 内归一化兼容中英混存
        dir_join = AnalysisQueries.best_analysis_join()
        words = DIRECTION_WORDS[direction]
        where_clauses.append(f"LOWER(a.direction) IN ({build_in_placeholders(words)})")
        where_params.extend(words)
    elif direction:
        logger.info("discover/news: 未知 direction=%s，已忽略该筛选", direction)

    if source:
        where_clauses.append("n.source = %s")
        where_params.append(source)

    impact_join = ""
    impact_params: List[Any] = []
    if asset_scope in {"cgb", "credit", "futures", "ust"}:
        impact_join = """JOIN (
            SELECT DISTINCT t.news_id
              FROM research_event_analysis_task t
              JOIN research_event_impact i ON i.event_id=t.event_id
             WHERE t.status='completed' AND i.asset_scope=%s
        ) impact_filter ON impact_filter.news_id=n.id"""
        impact_params.append(asset_scope)
    elif asset_scope:
        logger.info("discover/news: 未知 asset_scope=%s，已忽略该筛选", asset_scope)

    # recommend 硬窗口：缺省 7 天、上限 30 天；latest 的 days 可选（前端早已在传）
    effective_days = days
    if sort == "recommend":
        effective_days = min(days or RECOMMEND_WINDOW_DAYS, RECOMMEND_MAX_WINDOW_DAYS)
    if effective_days:
        where_clauses.append("n.pub_time >= DATE_SUB(NOW(), INTERVAL %s DAY)")
        where_params.append(effective_days)

    where_sql = " AND ".join(where_clauses)

    if sort == "recommend":
        # LEFT JOIN：未打分新闻 final 折算为 0 沉底，但不会从列表丢失
        score_join = (
            "LEFT JOIN news_importance_score s "
            "ON s.news_id = n.id AND s.score_version = %s"
        )
        select_cols = (
            "n.id, n.title, n.pub_time, n.source, n.url, n.global_uid, "
            f"s.importance_score, {FINAL_SCORE_EXPR} AS final_score, "
            "s.signals_json, s.top_category"
        )
        order_sql = "ORDER BY final_score DESC, n.pub_time DESC, n.id DESC"
        # SELECT 衰减表达式的 %s 最先出现，其次 JOIN 的 version，再是 WHERE 参数
        page_params: List[Any] = [-RECOMMEND_DECAY_LAMBDA, RECOMMEND_SCORE_VERSION, *impact_params, *where_params]
        count_params: List[Any] = [RECOMMEND_SCORE_VERSION, *impact_params, *where_params]
    else:
        score_join = ""
        select_cols = (
            "n.id, n.title, n.pub_time, n.source, n.url, n.global_uid, "
            "NULL AS importance_score, NULL AS final_score, "
            "NULL AS signals_json, NULL AS top_category"
        )
        order_sql = "ORDER BY n.pub_time DESC"
        page_params = [*impact_params, *where_params]
        count_params = [*impact_params, *where_params]

    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(f"""
            SELECT {select_cols}
            FROM news n {dir_join} {score_join} {impact_join}
            WHERE {where_sql}
            {order_sql}
            LIMIT %s OFFSET %s
        """, page_params + [page_size, offset])
        news_rows = cur.fetchall()

        cur.execute(f"""
            SELECT COUNT(*) FROM news n {dir_join} {score_join} {impact_join}
            WHERE {where_sql}
        """, count_params)
        total = (cur.fetchone() or [0])[0]

    logger.info(
        "discover/news: sort=%s days=%s page=%d returned %d rows (total=%d)",
        sort, effective_days, page, len(news_rows), total,
    )

    # 空页直接返回，避免 IN () 语法错误
    if not news_rows:
        return ok(paginated_payload([], total, page, page_size))

    items = _enrich_news_items(news_rows)
    return ok(paginated_payload(items, total, page, page_size))


@router.get("/discover/recommend-rankings")
def recommend_rankings(
    days: int = Query(RECOMMEND_WINDOW_DAYS, ge=1, le=RECOMMEND_MAX_WINDOW_DAYS),
):
    """推荐排行榜四榜合一（新闻/因子/多空/类别分布），进程内 TTL 120s。"""
    payload = _rankings_cache.get_or_set(
        ("recommend-rankings", days), lambda: build_rankings(days)
    )
    return ok(payload)


# ── 2. 市场数据面板 ────────────────────────────────────────────────────


@router.get("/discover/market-panel")
def market_panel():
    periods = ["3M", "6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "30Y"]
    labels = {
        "3M": "3月", "6M": "6月", "1Y": "1年", "2Y": "2年", "3Y": "3年",
        "5Y": "5年", "7Y": "7年", "10Y": "10年", "30Y": "30年",
    }

    # 收益率 + sparkline
    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(f"""
            SELECT period, date, value FROM yield_data
            WHERE period IN ({','.join(['%s'] * len(periods))})
              AND date >= DATE_SUB(CURDATE(), INTERVAL 30 DAY)
            ORDER BY period, date DESC
        """, periods)
        yrows = cur.fetchall()

    yd: Dict[str, List[Dict]] = {}
    for p, d, v in yrows:
        yd.setdefault(p, []).append({"date": d, "value": float(v)})

    yields = []
    for p in periods:
        pts = yd.get(p, [])
        if len(pts) < 2:
            continue
        latest = pts[0]
        prev = pts[1]
        diff = round((latest["value"] - prev["value"]) * 100, 1)
        dir_ = "up" if diff > 0 else ("down" if diff < 0 else "flat")
        spark_pts = sorted(pts, key=lambda x: x["date"])
        yields.append({
            "period": p, "label": labels.get(p, p),
            "value": latest["value"], "diff_bp": diff, "direction": dir_,
            "latest_trade_date": _date_key(latest["date"]),
            "sparkline": {
                "dates": [sp["date"].strftime("%m-%d") if hasattr(sp["date"], "strftime") else str(sp["date"]) for sp in spark_pts],
                "values": [sp["value"] for sp in spark_pts],
            },
        })

    spread = None
    if "10Y" in yd and "2Y" in yd and len(yd["10Y"]) >= 2 and len(yd["2Y"]) >= 2:
        sv = round(yd["10Y"][0]["value"] - yd["2Y"][0]["value"], 4)
        sp = round(yd["10Y"][1]["value"] - yd["2Y"][1]["value"], 4)
        sd = round((sv - sp) * 100, 1)
        spread = {"value": sv, "diff_bp": sd, "direction": "up" if sd > 0 else ("down" if sd < 0 else "flat")}

    # 因子（近7天）
    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute("""
            SELECT f.id, f.name, f.category, COUNT(nf.news_id) AS cnt
            FROM news_factor nf JOIN factor f ON nf.factor_id = f.id
            JOIN news n ON nf.news_id = n.id
            WHERE n.pub_time >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
            GROUP BY f.id, f.name, f.category ORDER BY cnt DESC LIMIT 5
        """)
        fr = cur.fetchall()
    max_c = max((r[3] for r in fr), default=1)
    factors = [{"id": r[0], "name": r[1] or "", "category": r[2] or "", "news_count": r[3], "activity_score": round(r[3] / max_c, 2)} for r in fr]

    # AI 摘要：取 trade_date 最大 + id 最大的行
    ai_summary = None
    try:
        latest_prediction = _forecast_repository().get_latest_prediction()
        logger.info(
            "discover/market-panel ai_summary: trade_date=%s",
            latest_prediction[0] if latest_prediction else "None",
        )

        if latest_prediction and latest_prediction[1]:
            pred = latest_prediction[1]
            if isinstance(pred, dict):
                text = str(pred.get("市场概览") or pred.get("报告摘要") or "")
                drivers: List[str] = []
                overview = str(pred.get("市场概览", ""))
                if overview:
                    raw_drivers = re.findall(r"[1-9]\s*[、.)]\s*(.+?)(?=[\n\r]|$)", overview)
                    # 过滤掉数据统计行（包含 bp、波动率、收益率 等纯数据描述）
                    for d in raw_drivers:
                        d_clean = d.strip()
                        if re.search(r'[\d.]+\s*bp|变动.*bp|波动率[\d.]+$|^\d+\.?\d*%', d_clean):
                            continue
                        drivers.append(d_clean)
                if not drivers:
                    strategy = str(pred.get("策略建议", ""))
                    if strategy:
                        raw_drivers = re.findall(r"[1-9]\s*[、.)]\s*(.+?)(?=[\n\r]|$)", strategy)
                        for d in raw_drivers:
                            d_clean = d.strip()
                            if re.search(r'[\d.]+\s*bp|变动.*bp|波动率[\d.]+$', d_clean):
                                continue
                            drivers.append(d_clean)

                direction = "neutral"
                if text:
                    if any(w in text for w in ["收益率下行", "债市走强", "整体下行", "普遍下行"]):
                        direction = "bullish"
                    elif any(w in text for w in ["收益率上行", "债市走弱", "整体上行", "普遍上行"]):
                        direction = "bearish"

                # 过滤纯数据行（如"1.71%、5日变动+0.00bp..."）
                if text.strip():
                    cleaned_lines = []
                    for line in text.split('\n'):
                        stripped = line.strip()
                        if re.match(r'^[\d.]+%.*[\d.]+bp', stripped):
                            continue
                        cleaned_lines.append(stripped)
                    cleaned_text = '\n'.join(cleaned_lines).strip()
                    if not cleaned_text:
                        cleaned_text = str(pred.get("报告摘要") or "")
                    if cleaned_text:
                        ai_summary = {
                            "date": str(latest_prediction[0]) if latest_prediction[0] else "",
                            "text": cleaned_text[:600],
                            "direction": direction,
                            "drivers": drivers[:3],
                        }
    except Exception as e:
        logger.warning("discover/market-panel ai_summary failed: %s", e)

    # 策略信号（已下线：AI 策略推荐业务整体移除，market-panel 不再返回 strategy_signals）

    data_as_of = max((item["latest_trade_date"] for item in yields), default=None)
    return ok({
        "generated_at": _generated_at(),
        "yields": {
            "items": yields,
            "spread_10y2y": spread,
            "data_as_of": data_as_of,
            # Backward-compatible alias; it now means the real business date.
            "update_date": data_as_of,
        },
        "factors": factors,
        "ai_summary": ai_summary,
    })


# ── 3. 收益率详情 ────────────────────────────────────────────────────

@router.get("/discover/yield-detail")
def yield_detail(period: str = Query("10Y")):
    p_label = {
        "3M": "3月", "6M": "6月", "1Y": "1年", "2Y": "2年", "3Y": "3年",
        "5Y": "5年", "7Y": "7年", "10Y": "10年", "30Y": "30年",
    }.get(period, period)

    with get_db_connection() as conn:
        cur = conn.cursor()
        # 30 天 sparkline
        cur.execute(
            "SELECT date, value FROM yield_data WHERE period=%s AND date >= DATE_SUB(CURDATE(), INTERVAL 30 DAY) ORDER BY date DESC",
            (period,),
        )
        pts = cur.fetchall()
        if not pts:
            raise HTTPException(status_code=404, detail="No data")

        latest = float(pts[0][1])
        prev = float(pts[1][1]) if len(pts) > 1 else latest
        diff = round((latest - prev) * 100, 1)
        direction = "up" if diff > 0 else ("down" if diff < 0 else "flat")
        spark_dates = [p[0].strftime("%m-%d") if hasattr(p[0], "strftime") else str(p[0]) for p in reversed(pts)]
        spark_vals = [float(p[1]) for p in reversed(pts)]

        # 关键指标：债券专用指标
        all_vals = [float(p[1]) for p in pts]
        prev_close = round(all_vals[1], 3) if len(all_vals) > 1 else None
        day_high = round(max(all_vals), 3)
        day_low = round(min(all_vals), 3)
        ma_30 = round(sum(all_vals) / len(all_vals), 3)
        # 30日波动率（标准差 / 均值）
        import math
        mean = ma_30
        variance = sum((v - mean) ** 2 for v in all_vals) / len(all_vals)
        volatility = round(math.sqrt(variance) * 100, 2)  # 以bp表示

        # 52 周高/低
        cur.execute(
            "SELECT MAX(value), MIN(value) FROM yield_data WHERE period=%s AND date >= DATE_SUB(CURDATE(), INTERVAL 365 DAY)",
            (period,),
        )
        w52 = cur.fetchone()
        w52_high = round(float(w52[0]), 3) if w52 and w52[0] else None
        w52_low = round(float(w52[1]), 3) if w52 and w52[1] else None

        key_metrics = []
        if prev_close is not None:
            key_metrics.append({"label": "前一收盘", "value": f"{prev_close:.3f}%"})
        key_metrics.append({"label": "30日均值", "value": f"{ma_30:.3f}%"})
        key_metrics.append({"label": "日内波幅", "value": f"{(day_high - day_low):.3f}%"})
        key_metrics.append({"label": "30日波动率", "value": f"{volatility:.2f}bp"})
        if w52_high is not None:
            key_metrics.append({"label": "52周最高", "value": f"{w52_high:.3f}%"})
        if w52_low is not None:
            key_metrics.append({"label": "52周最低", "value": f"{w52_low:.3f}%"})

        # 显著变动日期：近7天每天bp变化绝对值，取top 5，关联当日方向性新闻
        cur.execute(
            "SELECT date, value FROM yield_data WHERE period=%s AND date >= DATE_SUB(CURDATE(), INTERVAL 14 DAY) ORDER BY date",
            (period,),
        )
        all_pts = cur.fetchall()
        daily_changes = []
        for i in range(1, len(all_pts)):
            d = all_pts[i][0]
            v = float(all_pts[i][1])
            pv = float(all_pts[i - 1][1])
            ch = round((v - pv) * 100, 1)
            daily_changes.append({
                "date": d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d),
                "value": v,
                "diff_bp": ch,
                "direction": "up" if ch > 0 else ("down" if ch < 0 else "flat"),
            })
        daily_changes.sort(key=lambda x: abs(x["diff_bp"]), reverse=True)
        # 过滤掉 0bp 变化，取 top 5
        top_changes = [dc for dc in daily_changes if abs(dc["diff_bp"]) >= 0.1][:5]
        top_changes.sort(key=lambda x: x["date"], reverse=True)

        # 为显著日期关联新闻（含未分析新闻，LEFT JOIN；按最佳模型取方向）
        for tc in top_changes:
            cur.execute(
                f"""SELECT n.id, n.title, a.direction
                   FROM news n {_BEST_ANALYSIS_JOIN}
                   WHERE DATE(n.pub_time) BETWEEN DATE_SUB(%s, INTERVAL 1 DAY) AND DATE_ADD(%s, INTERVAL 1 DAY)
                   ORDER BY n.pub_time DESC LIMIT 5""",
                (tc["date"], tc["date"]),
            )
            news_rows = cur.fetchall()
            # 只保留明确的方向性新闻（过滤掉 neutral / 无方向）并映射为前端约定的 positive/negative
            filtered = []
            for r in news_rows:
                md = _map_direction(r[2])
                if not md:
                    continue
                filtered.append({"id": r[0], "title": r[1] or "", "direction": md})
            tc["news"] = filtered

    latest_trade_date = _date_key(pts[0][0])
    return ok({
        "period": period,
        "label": p_label,
        "value": latest,
        "diff_bp": diff,
        "direction": direction,
        "latest_trade_date": latest_trade_date,
        "generated_at": _generated_at(),
        "sparkline": {"dates": spark_dates, "values": spark_vals},
        "key_metrics": key_metrics,
        "significant_dates": top_changes,
        # Backward-compatible alias with corrected business-date semantics.
        "update_date": latest_trade_date,
    })


# ── 4. 因子详情 ────────────────────────────────────────────────────

@router.get("/discover/factor-detail")
def factor_detail(factor_id: int = Query(...)):
    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, code, name, category, factor_type FROM factor WHERE id=%s",
            (factor_id,),
        )
        fr = cur.fetchone()
        if not fr:
            raise HTTPException(status_code=404, detail="Factor not found")

        fid, fcode, fname, fcat, factor_type = fr

        # Use the factor's latest available news as the detail-window anchor.
        # This keeps historical datasets from rendering an empty detail panel.
        cur.execute(
            """SELECT MAX(DATE(nf.pub_time))
               FROM news_factor nf
               WHERE nf.factor_id=%s""",
            (fid,),
        )
        latest_news_date = cur.fetchone()[0]
        if latest_news_date is None:
            return ok({
                "id": fid,
                "code": fcode or "",
                "name": fname or "",
                "category": fcat or "",
                "factor_type": factor_type or "",
                "news_count": 0,
                "activity_score": 0,
                "activity_7d": 0,
                "activity_30d": 0,
                "activity_365d": 0,
                "activity_change_7d": 0,
                "current_direction": "中性",
                "heat_level": "低",
                "latest_event_at": None,
                "direction_counts": {"positive": 0, "negative": 0, "neutral": 0},
                "trend_series": {"7d": [], "30d": [], "365d": []},
                "insight": "暂无关联事件，暂时无法判断该因子的市场方向。",
                "daily_counts": [],
                "related_news": [],
                "related_factors": [],
            })

        # 7 天逐日新闻计数
        anchor_date = latest_news_date.date() if isinstance(latest_news_date, datetime) else latest_news_date
        if isinstance(anchor_date, str):
            anchor_date = date.fromisoformat(anchor_date[:10])

        cur.execute(
            f"""SELECT COALESCE(n.pub_time, nf.pub_time),
                       COALESCE(a.direction, nf.direction)
                FROM news_factor nf
                LEFT JOIN news n ON nf.news_id = n.id
                {_BEST_ANALYSIS_JOIN}
                WHERE nf.factor_id=%s
                  AND DATE(COALESCE(n.pub_time, nf.pub_time))
                      BETWEEN DATE_SUB(%s, INTERVAL 364 DAY) AND %s
                ORDER BY COALESCE(n.pub_time, nf.pub_time)""",
            (fid, anchor_date, anchor_date),
        )
        events = []
        for event_time, direction in cur.fetchall():
            event_date = event_time.date() if isinstance(event_time, datetime) else event_time
            if isinstance(event_date, str):
                event_date = date.fromisoformat(event_date[:10])
            events.append((event_date, _map_direction(direction, default="neutral")))

        def make_daily_series(days: int):
            start_date = anchor_date - timedelta(days=days - 1)
            buckets = {
                start_date + timedelta(days=offset): {"positive": 0, "negative": 0, "neutral": 0}
                for offset in range(days)
            }
            for event_date, direction in events:
                if event_date in buckets:
                    buckets[event_date][direction] += 1
            return [
                {"date": str(bucket_date), **counts, "total": sum(counts.values())}
                for bucket_date, counts in buckets.items()
            ]

        month_keys = []
        month_year, month_value = anchor_date.year, anchor_date.month
        for _ in range(12):
            month_keys.append(f"{month_year:04d}-{month_value:02d}")
            month_value -= 1
            if month_value == 0:
                month_value = 12
                month_year -= 1
        month_keys.reverse()
        monthly_buckets = {
            key: {"positive": 0, "negative": 0, "neutral": 0} for key in month_keys
        }
        for event_date, direction in events:
            month_key = event_date.strftime("%Y-%m")
            if month_key in monthly_buckets:
                monthly_buckets[month_key][direction] += 1
        yearly_series = [
            {"date": key, **counts, "total": sum(counts.values())}
            for key, counts in monthly_buckets.items()
        ]

        seven_day_series = make_daily_series(7)
        thirty_day_series = make_daily_series(30)
        activity_7d = sum(point["total"] for point in seven_day_series)
        activity_30d = sum(point["total"] for point in thirty_day_series)
        activity_365d = len(events)
        previous_7d_start = anchor_date - timedelta(days=13)
        previous_7d_end = anchor_date - timedelta(days=7)
        previous_7d = sum(
            1 for event_date, _ in events if previous_7d_start <= event_date <= previous_7d_end
        )
        activity_change_7d = (
            round((activity_7d - previous_7d) / previous_7d * 100)
            if previous_7d
            else (None if activity_7d else 0)
        )
        direction_counts = {
            key: sum(point[key] for point in thirty_day_series)
            for key in ("positive", "negative", "neutral")
        }
        if direction_counts["positive"] > direction_counts["negative"]:
            current_direction = "利多"
        elif direction_counts["negative"] > direction_counts["positive"]:
            current_direction = "利空"
        else:
            current_direction = "中性"
        heat_level = "低" if activity_30d == 0 else ("高" if activity_30d >= 5 else "中")
        max_daily = max((point["total"] for point in seven_day_series), default=1)
        activity_score = round(activity_7d / max(max_daily * 7, 1), 2)
        daily = [{"date": point["date"], "count": point["total"]} for point in seven_day_series]

        # 关联新闻（带方向 + 摘要）
        cur.execute(
            f"""SELECT nf.news_id,
                      COALESCE(NULLIF(n.title, ''), NULLIF(nf.driver, ''), CONCAT('关联事件 #', nf.news_id)),
                      COALESCE(n.pub_time, nf.pub_time),
                      COALESCE(a.direction, nf.direction),
                      COALESCE(a.reason, nf.driver)
               FROM news_factor nf
               LEFT JOIN news n ON nf.news_id = n.id
               {_BEST_ANALYSIS_JOIN}
               WHERE nf.factor_id=%s
               ORDER BY nf.pub_time DESC LIMIT 40""",
            (fid,),
        )
        # 映射方向为 front-end 使用的 positive/negative/neutral
        related_news = []
        seen_news_ids = set()
        for r in cur.fetchall():
            if r[0] in seen_news_ids:
                continue
            seen_news_ids.add(r[0])
            related_news.append({
                "id": r[0],
                "title": r[1],
                "pub_time": r[2].strftime("%Y-%m-%d %H:%M:%S") if r[2] else "",
                "direction": _map_direction(r[3], default="neutral"),
                "reason": r[4] or "",
            })
            if len(related_news) == 20:
                break

        # 同类别相关因子
        cur.execute(
            """SELECT f2.id, f2.name, f2.category,
                      COUNT(DISTINCT nf2.news_id) AS shared_count
               FROM news_factor nf1
               JOIN news_factor nf2
                 ON nf1.news_id = nf2.news_id AND nf2.factor_id != nf1.factor_id
               JOIN factor f2 ON f2.id = nf2.factor_id
               WHERE nf1.factor_id=%s
               GROUP BY f2.id, f2.name, f2.category
               ORDER BY shared_count DESC, f2.name
               LIMIT 5""",
            (fid,),
        )
        related_factors = [
            {"id": r[0], "name": r[1], "category": r[2], "shared_count": int(r[3] or 0)}
            for r in cur.fetchall()
        ]

        direction_label = {"利多": "偏利多", "利空": "偏利空", "中性": "以中性影响为主"}[
            current_direction
        ]
        category_label = {
            "MACRO": "宏观经济",
            "POLICY": "政策与监管",
            "MARKET": "市场交易",
            "INDUSTRY": "行业产业",
            "SENTIMENT": "市场情绪",
            "CREDIT": "信用风险",
            "LIQUIDITY": "资金流动性",
            "GLOBAL": "海外市场",
        }.get(fcat, fcat or "综合")
        factor_type_label = "量化" if factor_type == "quantitative" else "概念"
        if activity_change_7d is None:
            change_summary = "近7日开始出现新的活跃事件"
        elif activity_change_7d > 0:
            change_summary = f"近7日事件数较前7日上升 {activity_change_7d}%"
        elif activity_change_7d < 0:
            change_summary = f"近7日事件数较前7日下降 {abs(activity_change_7d)}%"
        else:
            change_summary = "近7日事件数与前7日持平"
        insight = (
            f"{fname}属于{category_label}类{factor_type_label}因子，主要用于跟踪相关政策、"
            f"产业及市场事件，并观察其对债券市场定价的潜在影响。"
            f"近30日共关联 {activity_30d} 条事件，其中利多 {direction_counts['positive']} 条、"
            f"利空 {direction_counts['negative']} 条、中性 {direction_counts['neutral']} 条，"
            f"整体{direction_label}。{change_summary}，最近一次事件更新于"
            f" {anchor_date.strftime('%m月%d日')}。"
        )

    return ok({
        "id": fid,
        "code": fcode or "",
        "name": fname or "",
        "category": fcat or "",
        "factor_type": factor_type or "",
        "news_count": activity_7d,
        "activity_score": activity_score,
        "activity_7d": activity_7d,
        "activity_30d": activity_30d,
        "activity_365d": activity_365d,
        "activity_change_7d": activity_change_7d,
        "current_direction": current_direction,
        "heat_level": heat_level,
        "latest_event_at": str(anchor_date),
        "direction_counts": direction_counts,
        "trend_series": {
            "7d": seven_day_series,
            "30d": thirty_day_series,
            "365d": yearly_series,
        },
        "insight": insight,
        "daily_counts": daily,
        "related_news": related_news,
        "related_factors": related_factors,
    })


_CURVE_PERIODS = ["3M", "6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "30Y"]


@router.get("/discover/yield-curves")
def get_yield_curve_comparison(
    dates: Optional[str] = Query(
        default=None,
        description="逗号分隔的目标日期 YYYY-MM-DD（最多 4 个）；缺省返回当前、1周前、1个月前",
    ),
):
    """中国国债多日期同口径收益率曲线叠加与期限对比表。"""
    requested_items: List[tuple[str, date]] = []
    if dates is not None and dates.strip():
        raw_parts = [part.strip() for part in dates.split(",") if part.strip()]
        if len(raw_parts) > 4:
            raise HTTPException(status_code=400, detail="最多同时比较 4 个日期的收益率曲线")
        seen: set[date] = set()
        for idx, raw in enumerate(raw_parts):
            try:
                parsed = datetime.strptime(raw, "%Y-%m-%d").date()
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"日期格式错误: {raw}，请使用 YYYY-MM-DD") from exc
            if parsed in seen:
                continue
            seen.add(parsed)
            requested_items.append((raw if idx > 0 else f"基准 {raw}", parsed))

    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT MAX(date) FROM yield_data")
        row = cur.fetchone()
        latest_raw = row[0] if row else None
        if not latest_raw:
            return ok({
                "asset": "cn_gov_bond",
                "asset_label": "中国国债",
                "source": "中债国债收益率曲线",
                "unit": "%",
                "diff_unit": "bp",
                "latest_trade_date": None,
                "periods": _CURVE_PERIODS,
                "curves": [],
                "comparison_rows": [],
            })

        latest_date = latest_raw if isinstance(latest_raw, date) else datetime.strptime(str(latest_raw)[:10], "%Y-%m-%d").date()
        if not requested_items:
            requested_items = [
                ("当前", latest_date),
                ("1周前", latest_date - timedelta(days=7)),
                ("1个月前", latest_date - timedelta(days=30)),
            ]

        curves: List[Dict[str, Any]] = []
        for label, req_dt in requested_items:
            cur.execute(
                "SELECT MAX(date) FROM yield_data WHERE date <= %s",
                (req_dt,),
            )
            eff_row = cur.fetchone()
            eff_raw = eff_row[0] if eff_row else None
            if not eff_raw:
                curves.append({
                    "label": label,
                    "requested_date": req_dt.isoformat(),
                    "effective_date": None,
                    "substituted": False,
                    "missing": True,
                    "values": {p: None for p in _CURVE_PERIODS},
                })
                continue
            eff_dt = eff_raw if isinstance(eff_raw, date) else datetime.strptime(str(eff_raw)[:10], "%Y-%m-%d").date()
            cur.execute(
                "SELECT period, value FROM yield_data WHERE date = %s",
                (eff_dt,),
            )
            val_map: Dict[str, Optional[float]] = {p: None for p in _CURVE_PERIODS}
            for period, val in cur.fetchall():
                if period in val_map and val is not None:
                    val_map[period] = round(float(val), 4)
            curves.append({
                "label": label,
                "requested_date": req_dt.isoformat(),
                "effective_date": eff_dt.isoformat(),
                "substituted": eff_dt != req_dt,
                "missing": False,
                "values": val_map,
            })

    comparison_rows: List[Dict[str, Any]] = []
    baseline_values = curves[0]["values"] if curves else {}
    for period in _CURVE_PERIODS:
        base_val = baseline_values.get(period)
        row_values: List[Optional[float]] = []
        row_diffs: List[Optional[float]] = []
        for idx, curve in enumerate(curves):
            val = curve["values"].get(period)
            row_values.append(val)
            if idx == 0 or base_val is None or val is None:
                row_diffs.append(None)
            else:
                row_diffs.append(round((base_val - val) * 100.0, 1))
        comparison_rows.append({
            "period": period,
            "values": row_values,
            "diffs_bp": row_diffs,
        })

    return ok({
        "asset": "cn_gov_bond",
        "asset_label": "中国国债",
        "source": "中债国债收益率曲线",
        "unit": "%",
        "diff_unit": "bp",
        "latest_trade_date": latest_date.isoformat(),
        "periods": _CURVE_PERIODS,
        "curves": curves,
        "comparison_rows": comparison_rows,
    })
