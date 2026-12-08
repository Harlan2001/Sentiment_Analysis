"""
债券收益率分析模块 - 使用 LangGraph 三阶段 Prompt Chaining

阶段：事件抽取 -> 因子匹配与传导 -> 方向与冲突汇总。
最终结果仍保持 direction/horizon/reason/factors 结构。
"""

import logging
from typing import Any, Dict, Optional

from backend.analysis.analysis_chain import run_analysis_chain
from backend.analysis.errors import AnalysisError
from backend.analysis.result_processor import AnalysisResultProcessor
from backend.common.database import get_db_connection
from backend.common.db_operations import DBOperations
from backend.config.config import (
    get_analysis_model_info,
    get_default_analysis_model_name,
)

logger = logging.getLogger(__name__)


def fallback_analysis_result(reason: str) -> dict:
    """构造“无法分析”的中性兜底结果（信息缺失场景，不视为失败）。"""
    return {"direction": "neutral", "horizon": "短期", "reason": reason, "factors": []}


# ========== 模型配置 ==========
# 定义此分析器使用的模型短名
MODEL_NAME = get_default_analysis_model_name()


async def analyze_bond_yield_async(
    news_id: int,
    model_name: Optional[str] = None,
    force_restart: bool = False,
) -> dict:
    """
    分析新闻事件对应的关键因子。

    参数:
        news_id: 新闻ID（整数）
        model_name: 模型短名
        force_restart: 兼容旧调用方；当前无持久化检查点，每次均从阶段一执行

    返回:
        分析结果字典；额外包含 analysis_process 供持久化和详情展示。
    """
    if not news_id:
        raise AnalysisError("无法获取新闻ID")

    # 从数据库获取完整的新闻信息（DB 瞬时错误直接向上抛出，交由调用方重试）
    news_info = DBOperations.get_news_by_id(news_id)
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
        force_restart=force_restart,
    )


async def process_single_news_analysis(
    news_id: int,
    model_name: Optional[str] = None,
    force_restart: bool = False,
) -> Dict[str, Any]:
    """标准化的单条新闻分析工具函数：分析、落库并写入因子关联。"""
    with get_db_connection() as conn:
        try:
            selected_model_name = model_name or MODEL_NAME
            provider_model = get_analysis_model_info(selected_model_name)[
                "provider_model"
            ]

            # 新闻存在性/发布日期的校验在 analyze_bond_yield_async 内部完成
            analysis_result = await analyze_bond_yield_async(
                news_id,
                model_name=selected_model_name,
                force_restart=force_restart,
            )

            DBOperations.save_analysis_result(
                news_id=news_id,
                analysis_result=analysis_result,
                model=selected_model_name,
                conn=conn,
            )

            result_processor = AnalysisResultProcessor(model_name=selected_model_name)
            result_processor.process_analysis_result(
                news_id=news_id,
                analysis_result=analysis_result,
                conn=conn,
            )

            conn.commit()
            response_analysis = {
                key: value
                for key, value in analysis_result.items()
                if key != "analysis_process"
            }
            return {
                "success": True,
                "message": "分析完成",
                "news_id": news_id,
                "model_name": selected_model_name,
                "provider_model": provider_model,
                "analysis": response_analysis,
            }
        except Exception as exc:
            conn.rollback()
            return {
                "success": False,
                "message": f"分析失败: {str(exc)}",
                "news_id": news_id,
            }
