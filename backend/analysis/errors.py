"""新闻分析链的共享异常类型。"""


class AnalysisError(RuntimeError):
    """分析失败（LLM 输出无效 / API 调用重试耗尽）。

    区别于信息不足时返回的中性兜底结果。
    """
