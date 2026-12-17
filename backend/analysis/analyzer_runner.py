"""
新闻分析执行器
批量处理未分析的新闻，异步并发调用分析模块，处理结果并保存到数据库
"""

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import pymysql

# 添加在文件最开头，所有导入之前
from dotenv import load_dotenv
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

# 全局常量：项目根路径（消除重复路径计算）
PROJECT_ROOT = Path(__file__).parent.parent.parent
load_dotenv(dotenv_path=PROJECT_ROOT / ".env")

from backend.analysis.analyzer import (
    MODEL_NAME,
    AnalysisError,
    analyze_bond_yield_async,
    fallback_analysis_result,
)
from backend.analysis.batch_runner import BatchExecutionMixin
from backend.analysis.result_processor import AnalysisResultProcessor
from backend.common.database import get_db_connection
from backend.common.db_operations import DBOperations
from backend.recommend.scoring import score_news_ids
from backend.repositories.analysis_batch_repository import AnalysisBatchRepository

logger = logging.getLogger(__name__)


@dataclass
class RunStatistics:
    """运行统计信息"""

    total_news: int = 0
    processed_news: int = 0
    success_news: int = 0
    failed_news: int = 0
    skipped_news: int = 0
    start_time: float = 0.0
    end_time: float = 0.0

    @property
    def duration(self) -> float:
        """运行时长（秒）"""
        return self.end_time - self.start_time

    @property
    def processing_speed(self) -> float:
        """处理速度（条/秒）"""
        return self.processed_news / self.duration if self.duration > 0 else 0.0

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "total_news": self.total_news,
            "processed_news": self.processed_news,
            "success_news": self.success_news,
            "failed_news": self.failed_news,
            "skipped_news": self.skipped_news,
            "duration_seconds": round(self.duration, 2),
            "processing_speed": round(self.processing_speed, 2),
            "start_time": datetime.fromtimestamp(self.start_time).isoformat(),
            "end_time": datetime.fromtimestamp(self.end_time).isoformat(),
        }


class NewsAnalyzerRunner(BatchExecutionMixin):
    """
    新闻分析执行器
    负责批量处理未分析的新闻，异步并发执行分析流程
    """

    def __init__(
        self,
        max_concurrent: int = 1,
        model_name: str = MODEL_NAME,
        repository=None,
    ):
        """
        初始化分析执行器
        Args:
            max_concurrent: 最大并发数
            model_name: 模型名称
        """
        self.max_concurrent = max_concurrent
        self.model_name = model_name or MODEL_NAME

        # 初始化依赖组件
        self.db_ops = DBOperations()
        self.result_processor = None
        self.repository = repository or AnalysisBatchRepository()
        self._stop = False

        # 并发控制信号量
        self.semaphore = asyncio.Semaphore(max_concurrent)

        # 统计信息
        self.stats = RunStatistics()
        self.failed_records: List[Dict[str, Any]] = []
        self.skipped_records: List[Dict[str, Any]] = []

    async def _process_news_with_semaphore(
        self, news_id: int, force_restart: bool = False
    ) -> Dict[str, Any]:
        """带信号量控制的新闻处理：重试耗尽也收敛为单条失败，避免中断整批"""
        async with self.semaphore:
            try:
                return await self._process_single_news_with_retry(
                    news_id, force_restart=force_restart
                )
            except Exception as exc:
                logger.error(f"新闻 {news_id} 重试耗尽仍未成功: {exc}")
                return {
                    "news_id": news_id,
                    "status": "failed",
                    "reason": f"重试耗尽: {exc}",
                    "error_type": type(exc).__name__,
                    "recorded_at": datetime.now().isoformat(),
                }

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type(
            (pymysql.OperationalError, pymysql.InterfaceError)
        ),
        reraise=False,
    )
    async def _process_single_news_with_retry(
        self, news_id: int, force_restart: bool = False
    ) -> Dict[str, Any]:
        """带重试机制的单条新闻处理。

        LLM 网络/限流的重试已在 analyzer.async_chat_completion 内部完成，
        此处仅对 DB 瞬时故障做重试，避免同一请求被套两层重试。
        """
        return await self._process_single_news(news_id, force_restart=force_restart)

    async def _process_single_news(
        self, news_id: int, force_restart: bool = False
    ) -> Dict[str, Any]:
        """处理单条新闻的完整流程"""
        logger.debug(f"开始处理新闻 {news_id}")

        # 1. 检查是否已经分析过（防并发重复入队）；DB 瞬时故障交给重试器
        try:
            if not force_restart and self.db_ops.get_analysis_exists(news_id, self.model_name):
                logger.info(f"新闻 {news_id} 已存在分析结果，跳过")
                return {
                    "news_id": news_id,
                    "status": "skipped",
                    "reason": "已存在分析结果",
                    "recorded_at": datetime.now().isoformat(),
                }
        except (pymysql.OperationalError, pymysql.InterfaceError) as exc:
            logger.warning(f"新闻 {news_id} 查重查询失败，交由重试器: {exc}")
            raise

        # 2. 调用分析接口；LLM 网络/限流已由 async_chat_completion 内层重试完成，
        #    最终失败时 analyze 抛出 AnalysisError（此刻若让其继续向外抛会被外层
        #    当成“DB 瞬时故障”再重试 3 次），这里直接记为失败。
        try:
            analysis_result = await analyze_bond_yield_async(
                news_id,
                model_name=self.model_name,
                force_restart=force_restart,
            )
        except AnalysisError as exc:
            logger.error(f"新闻 {news_id} 分析失败: {exc}")
            return {
                "news_id": news_id,
                "status": "failed",
                "reason": str(exc),
                "error_type": "AnalysisError",
                "recorded_at": datetime.now().isoformat(),
            }

        try:
            if self.result_processor is None:
                self.result_processor = AnalysisResultProcessor(model_name=self.model_name)
            # 3. 验证分析结果
            if not self.result_processor.validate_analysis_result(analysis_result):
                logger.warning(f"新闻 {news_id} 分析结果无效，记录失败并保留原因")
                raise ValueError("分析结构不合格，不写默认金融结论")

            # 4. 事务性保存结果
            with get_db_connection() as conn:
                try:
                    # 保存分析主结果
                    self.db_ops.save_analysis_result(
                        news_id=news_id,
                        analysis_result=analysis_result,
                        model=self.model_name,
                        conn=conn,
                    )

                    # 处理因子并保存关联关系
                    self.result_processor.process_analysis_result(
                        news_id=news_id, analysis_result=analysis_result, conn=conn
                    )

                    conn.commit()
                    logger.info(f"新闻 {news_id} 处理成功")

                    # 附属能力：分析结果落库后增量重算重要性分（S3-2）。
                    # 打分失败不得影响新闻分析主流程，兜底由每晚全量窗口回算补回。
                    try:
                        score_news_ids([news_id])
                    except Exception as score_exc:
                        logger.warning(
                            f"新闻 {news_id} 重要性打分失败（不影响分析结果）: {score_exc}"
                        )

                    # P2 必须作为独立、有预算的任务显式执行，不在批次内自动入队。
                    return {
                        "news_id": news_id,
                        "status": "success",
                        "recorded_at": datetime.now().isoformat(),
                    }

                except Exception as e:
                    conn.rollback()
                    logger.error(
                        f"保存新闻 {news_id} 结果时发生错误，事务回滚: {str(e)}",
                        exc_info=True,
                    )
                    raise

        except Exception as e:
            logger.error(f"处理新闻 {news_id} 失败: {str(e)}", exc_info=True)
            return {
                "news_id": news_id,
                "status": "failed",
                "reason": str(e),
                "error_type": type(e).__name__,
                "recorded_at": datetime.now().isoformat(),
            }

    def _write_issue_report(self) -> str:
        """将本次运行的失败/跳过详情写入 JSON 文件，便于排查问题。"""
        # 复用全局常量，消除重复路径计算
        report_dir = PROJECT_ROOT / "logs" / "analysis_issues"
        report_dir.mkdir(parents=True, exist_ok=True)

        report_file = (
            report_dir
            / f"analysis_issues_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        report = {
            "generated_at": datetime.now().isoformat(),
            "model_name": self.model_name,
            "summary": self.stats.to_dict(),
            "failed": self.failed_records,
            "skipped": self.skipped_records,
        }

        with open(report_file, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

        return str(report_file)

    def _get_default_analysis_result(self) -> Dict[str, Any]:
        """获取默认的分析结果（当分析结果结构无效时使用）"""
        return fallback_analysis_result("分析失败，使用默认结果")


if __name__ == "__main__":
    from backend.analysis.batch_runner import main

    asyncio.run(main())
