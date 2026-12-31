"""管理研究监测规则，依据最新指标判定是否生成站内提醒。"""

from backend.monitoring.service import evaluate_rule

__all__ = ["evaluate_rule"]
