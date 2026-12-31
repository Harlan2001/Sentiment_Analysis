"""汇总七项信号更新新闻重要性评分，在事件研判完成后补算缺失结果。"""

import logging
from datetime import timedelta
from uuid import uuid4

from backend.common.datetime_util import local_datetime, local_now
from backend.common.task_logging import finish_task_run, start_task_run
from backend.config.config import MULTI_ASSET_SCORE_VERSION
from backend.event_analysis.policy import NEWS_START, news_eligible
from backend.recommend.importance import compute_multi_asset_score, score_input_digest
from backend.repositories.news_importance_repository import NewsImportanceRepository
from backend.repositories.news_research_repository import NewsResearchRepository

logger = logging.getLogger(__name__)


def record_score_failure(repo, nid, data, exc):
    """独立保存单条新闻的评分失败记录，便于按输入版本追查和补算。"""
    with repo._connection() as conn:
        run = start_task_run(conn, "news_importance_scoring", "deterministic",
                             "news-score:" + str(uuid4()), payload={
                                 "news_id": nid, "version": MULTI_ASSET_SCORE_VERSION,
                                 "input_sha256": score_input_digest(data) if data else None,
                             })
        finish_task_run(conn, run, "failed", error_message=str(exc))
        conn.commit()


def score_many(news_ids, *, dry_run=False, research_repository=None, repository=None):
    """按事件分组更新新闻评分。加锁后重读输入摘要，跳过期间已变更或已计分的记录。"""
    reader = research_repository or NewsResearchRepository.from_environment()
    writer = repository or NewsImportanceRepository.from_environment()
    report = {"written": 0, "unchanged": 0, "pending": 0, "failed": 0, "eligible": 0}
    ids = list(dict.fromkeys(int(n) for n in news_ids))
    for offset in range(0, len(ids), 500):
        initial = reader.load_current_many(ids[offset:offset + 500])
        groups = {}
        for nid, item in initial.items():
            if not news_eligible(item["news"]) or item["score_input"] is None:
                report["pending"] += 1
            elif item["score"]["score_status"] == "completed":
                report["unchanged"] += 1
            else:
                event = item["source"]["context"]["event"]["id"]
                groups.setdefault(event, []).append(nid)
        for event, group in sorted(groups.items()):
            report["eligible"] += len(group)
            if dry_run:
                continue
            try:
                with reader._connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT id FROM research_public_event WHERE id=%s FOR UPDATE", (event,))
                    current = reader.load_current_many(group, connection=conn, lock=True)
                    results = []
                    for nid in group:
                        data = current[nid]["score_input"]
                        if data is None or score_input_digest(data) != score_input_digest(initial[nid]["score_input"]):
                            report["pending"] += 1
                        elif current[nid]["score"]["score_status"] == "completed":
                            report["unchanged"] += 1
                        else:
                            value = compute_multi_asset_score(data)
                            if value is not None:
                                results.append(value)
                            else:
                                report["pending"] += 1
                    written = writer.upsert_many(results, version=MULTI_ASSET_SCORE_VERSION, connection=conn)
                    conn.commit()
                    report["written"] += written
            except Exception as exc:
                report["failed"] += len(group)
                logger.exception("重要性评分失败，其他事件继续：%s", group)
                for nid in group:
                    try:
                        record_score_failure(reader, nid, initial[nid]["score_input"], exc)
                    except Exception:
                        logger.exception("评分失败日志未能保存：%s", nid)
    return report


def score_news_ids(news_ids, *, version=MULTI_ASSET_SCORE_VERSION, repository=None,
                   research_repository=None) -> int:
    """只写当前评分版本，批内其他事件处理完后再报告部分失败。"""
    if version != MULTI_ASSET_SCORE_VERSION:
        raise ValueError("旧评分版本只读；新版评分请使用 " + MULTI_ASSET_SCORE_VERSION)
    result = score_many(news_ids, repository=repository, research_repository=research_repository)
    if result["failed"]:
        raise RuntimeError(f"部分新闻评分失败，已继续其余新闻：{result}")
    return result["written"]


def score_synthesis_news(task_id, *, dry_run=False, research_repository=None, repository=None):
    """查出已完成研判关联的新闻并补算评分，未完成的任务不产生新分数。"""
    reader = research_repository or NewsResearchRepository.from_environment()
    with reader._connection() as conn:
        tasks = reader._rows(conn, "SELECT * FROM research_event_synthesis_task WHERE id=%s AND status='completed'", (task_id,))
        if not tasks:
            return {"written": 0, "unchanged": 0, "pending": 1, "failed": 0, "eligible": 0}
        task = tasks[0]
        ids = reader._rows(conn, """SELECT n.id FROM news n JOIN research_event_analysis_task t ON t.news_id=n.id
            WHERE t.event_id=%s AND t.requested_model=%s AND t.status='completed' AND n.pub_time>=%s
            ORDER BY n.id""", (task["event_id"], task["requested_model"], NEWS_START))
    return score_many([n["id"] for n in ids], dry_run=dry_run, research_repository=reader, repository=repository)


def score_completed_synthesis(task_id, *, dry_run=False):
    """研判提交后再补算评分，评分失败时保留研判结果，避免重复请求模型。"""
    try:
        return score_synthesis_news(task_id, dry_run=dry_run)
    except Exception:
        logger.exception("综合已完成，重要性评分等待下次补接：%s", task_id)
        return {"written": 0, "unchanged": 0, "pending": 1, "failed": 1, "eligible": 0}


def score_all(*, window_days=None, batch_size=500, version=MULTI_ASSET_SCORE_VERSION,
              start_time=None, end_time=None, dry_run=False, research_repository=None):
    """按给定时间窗口分批回算当前评分，分别累计写入、未变、待处理和失败数量。"""
    if version != MULTI_ASSET_SCORE_VERSION or batch_size <= 0:
        raise ValueError("请选择新版评分和正数批次大小")
    reader = research_repository or NewsResearchRepository.from_environment()
    end = local_datetime(end_time) if end_time else local_now()
    start = max(local_datetime(start_time), NEWS_START) if start_time else NEWS_START
    if window_days is not None:
        if window_days <= 0:
            raise ValueError("窗口天数必须为正数")
        start = max(start, end - timedelta(days=window_days))
    if end < start:
        raise ValueError("截止时间早于分析起点")
    totals = {"written": 0, "unchanged": 0, "pending": 0, "failed": 0, "eligible": 0}
    for ids in reader.candidate_ids(start=start, end=end):
        for offset in range(0, len(ids), batch_size):
            result = score_many(ids[offset:offset + batch_size], dry_run=dry_run, research_repository=reader)
            for key in totals:
                totals[key] += result[key]
    return totals
