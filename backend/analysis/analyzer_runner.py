"""提供债券新闻逐条批处理器。命令行入口向四资产分析队列提交新闻。"""

import asyncio
import logging
from datetime import datetime
from typing import Any

from backend.analysis.analyzer import (
    MODEL_NAME,
    AnalysisError,
    analyze_bond_yield_async,
    save_news_analysis,
)
from backend.analysis.batch_runner import BatchExecutionMixin
from backend.analysis.result_processor import AnalysisResultProcessor
from backend.common.db_news import NewsQueries
from backend.recommend.scoring import score_news_ids
from backend.repositories.analysis_batch_repository import AnalysisBatchRepository

logger = logging.getLogger(__name__)


class NewsAnalyzerRunner(BatchExecutionMixin):
    """按发布时间逐条处理债券新闻，进度和统计由批次仓储统一保存。"""

    def __init__(self, model_name: str = MODEL_NAME, repository=None):
        self.model_name = model_name or MODEL_NAME
        self.db_ops = NewsQueries()
        self.result_processor = AnalysisResultProcessor(model_name=self.model_name)
        self.repository = repository or AnalysisBatchRepository()
        self._stop = False

    async def _process_single_news(
        self, news_id: int, force_restart: bool = False
    ) -> dict[str, Any]:
        """跳过已有结果，记录单条分析或写入失败，让批次按失败率决定是否继续。"""
        if not force_restart and self.db_ops.get_analysis_exists(news_id, self.model_name):
            return {
                "news_id": news_id,
                "status": "skipped",
                "reason": "已存在分析结果",
                "recorded_at": datetime.now().isoformat(),
            }

        try:
            result = await analyze_bond_yield_async(news_id, model_name=self.model_name)
        except AnalysisError as exc:
            logger.error("新闻 %s 分析失败: %s", news_id, exc)
            return self._failure(news_id, exc)

        try:
            if not self.result_processor.validate_analysis_result(result):
                raise ValueError("分析结构不合格，不写默认金融结论")
            save_news_analysis(news_id, self.model_name, result, self.result_processor)
        except Exception as exc:
            logger.exception("保存新闻 %s 分析结果失败", news_id)
            return self._failure(news_id, exc)

        # 评分可以由定时回算补齐，失败时保留已经提交的分析结果。
        try:
            score_news_ids([news_id])
        except Exception:
            logger.warning("新闻 %s 重要性打分失败", news_id, exc_info=True)
        return {"news_id": news_id, "status": "success", "recorded_at": datetime.now().isoformat()}

    @staticmethod
    def _failure(news_id: int, exc: Exception) -> dict[str, Any]:
        return {
            "news_id": news_id,
            "status": "failed",
            "reason": str(exc),
            "error_type": type(exc).__name__,
            "recorded_at": datetime.now().isoformat(),
        }


if __name__ == "__main__":
    from backend.analysis.batch_runner import main

    asyncio.run(main())
