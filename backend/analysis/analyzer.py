"""分析单条新闻对债券收益率的影响，按需保存完整分析过程和因子关联。"""

from typing import Any

from backend.analysis.analysis_chain import AnalysisError, run_analysis_chain
from backend.analysis.result_processor import AnalysisResultProcessor
from backend.common.database import get_db_connection
from backend.common.db_analysis import AnalysisQueries
from backend.common.db_news import NewsQueries
from backend.config.config import (
    get_analysis_model_info,
    get_default_analysis_model_name,
)

MODEL_NAME = get_default_analysis_model_name()


def fallback_analysis_result(reason: str) -> dict:
    """构造“无法分析”的中性兜底结果（信息缺失场景，不视为失败）。"""
    return {"direction": "neutral", "horizon": "短期", "reason": reason, "factors": []}


async def analyze_bond_yield_async(news_id: int, model_name: str | None = None) -> dict:
    """读取新闻并执行三阶段分析。缺少发布日期时返回中性结果，避免推断时间窗口。"""
    if not news_id:
        raise AnalysisError("无法获取新闻ID")

    news_info = NewsQueries.get_news_by_id(news_id)
    if not news_info:
        raise AnalysisError(f"新闻不存在: {news_id}")

    publish_date = news_info.get("publish_date")
    if not publish_date:
        return fallback_analysis_result("无法获取新闻发布日期")

    selected_model_name = model_name or MODEL_NAME
    provider_model = get_analysis_model_info(selected_model_name)["provider_model"]

    chain_news_info = {
        **news_info,
        "news_id": news_id,
        "publish_date": str(publish_date),
    }
    return await run_analysis_chain(
        news_info=chain_news_info,
        model_name=selected_model_name,
        provider_model=provider_model,
    )


def save_news_analysis(
    news_id: int,
    model_name: str,
    analysis_result: dict[str, Any],
    processor: AnalysisResultProcessor,
) -> None:
    """模型返回后才占用写连接，在同一事务内保存分析主表和因子关联。"""
    with get_db_connection() as conn:
        try:
            AnalysisQueries.save_analysis_result(
                news_id=news_id, analysis_result=analysis_result, model=model_name, conn=conn
            )
            processor.process_analysis_result(
                news_id=news_id, analysis_result=analysis_result, conn=conn
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise


async def process_single_news_analysis(
    news_id: int, model_name: str | None = None
) -> dict[str, Any]:
    """保存完整分析过程，响应中只返回结论、因子和模型信息。"""
    selected = model_name or MODEL_NAME
    try:
        provider_model = get_analysis_model_info(selected)["provider_model"]
        result = await analyze_bond_yield_async(news_id, model_name=selected)
        save_news_analysis(news_id, selected, result, AnalysisResultProcessor(model_name=selected))
    except Exception as exc:
        return {"success": False, "message": f"分析失败: {exc}", "news_id": news_id}

    return {
        "success": True,
        "message": "分析完成",
        "news_id": news_id,
        "model_name": selected,
        "provider_model": provider_model,
        "analysis": {key: value for key, value in result.items() if key != "analysis_process"},
    }
