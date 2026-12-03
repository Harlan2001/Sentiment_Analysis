"""P5 多资产预测工程域。

只包含可复现的确定性契约、数据集构建、时间切分和基准模型。正式模型训练、
付费模型调用及生产发布继续由能力门槛阻断。
"""

from backend.research.forecast.registry import ForecastCapabilityRegistry

__all__ = ["ForecastCapabilityRegistry"]
