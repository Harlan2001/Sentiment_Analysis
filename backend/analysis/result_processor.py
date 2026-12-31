"""将新闻分析中的因子与标准目录匹配，把候选记录和关联写入同一事务。"""

import logging
from typing import Any

from backend.common import db_factor
from backend.factor.factor_similarity import closest_factor

logger = logging.getLogger(__name__)

# 相似度达到阈值时保留发现记录，避免重复创建标准因子。
SIMILARITY_THRESHOLD = 0.7


class AnalysisResultProcessor:
    """按模型保存新闻因子。缺少代码的候选直接跳过，数据库异常由上层回滚。"""

    def __init__(self, model_name: str):
        self.model_name = model_name

    def process_analysis_result(self, news_id: int, analysis_result: dict, conn: Any) -> None:
        """复用一次分析的游标，依次处理候选并关联已有或成功登记的标准因子。"""
        factors = analysis_result.get("factors")
        if not factors:
            return
        with conn.cursor() as cursor:
            for factor in factors:
                if not factor.get("code"):
                    continue
                factor_id = self._resolve_factor(cursor, news_id, factor)
                if factor_id is not None:
                    db_factor.save_news_factor_relation(
                        cursor, news_id, factor_id, factor, self.model_name
                    )

    def _resolve_factor(self, cursor, news_id: int, factor: dict) -> int | None:
        """已有代码直接复用。新候选按相似度判重，相似度服务不可用时继续处理其他因子。"""
        code = factor["code"]
        existing = db_factor.find_factor_id(cursor, code)
        if existing is not None and not factor.get("is_new_discovery"):
            return existing
        if not factor.get("name"):
            factor["name"] = code.replace("_", " ").title()

        catalog = db_factor.factor_catalog(cursor)
        try:
            match, score = closest_factor(f"{factor['name']} {code}", catalog)
        except (ImportError, OSError, RuntimeError, ValueError):
            logger.warning("新闻 %s 的因子 %s 无法计算相似度", news_id, code, exc_info=True)
            return existing

        db_factor.save_discovery(cursor, news_id, factor, self.model_name, match, score)
        if existing is not None or score >= SIMILARITY_THRESHOLD:
            return existing
        factor_id, _ = db_factor.register_factor(
            cursor, factor.get("category"), code, factor["name"], factor.get("type")
        )
        return factor_id

    @staticmethod
    def validate_analysis_result(analysis_result: dict) -> bool:
        """批量写入前检查结论和因子字段是否齐全。"""
        return {"direction", "horizon", "reason", "factors"} <= analysis_result.keys()
