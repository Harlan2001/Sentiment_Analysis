"""为有费用上限的批次逐次预留模型调用成本，网络重试也单独计入。"""

from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from typing import Any, Callable


class BatchStopped(RuntimeError):
    """批次超出模型调用约束或无法核实用量时停止后续调用。"""


class RequestBudget:
    def __init__(self, provider: str, input_price: str, output_price: str,
                 reserve: Callable[[Decimal], None], record: Callable[[dict], None],
                 *, strict_usage: bool = False):
        self.provider = provider
        self.input_price = Decimal(input_price)
        self.output_price = Decimal(output_price)
        self.reserve = reserve
        self.record = record
        self.strict_usage = strict_usage

    def before_request(self, params: dict[str, Any]):
        """校验模型及输出上限，按本次请求可能消耗的最大金额预留预算。"""
        import json

        maximum = params.get("max_tokens")
        if params.get("model") != self.provider or not isinstance(maximum, int) or not 0 < maximum <= 2000:
            raise BatchStopped("批次只允许登记模型及不超过 2000 的显式输出上限")
        # 按 UTF-8 字节数估算输入并预留消息封装开销，拒绝超出范围的提示词。
        prompt_bound = len(json.dumps(params.get("messages", []), ensure_ascii=False).encode()) + 1024
        if prompt_bound > 100000:
            raise BatchStopped("输入超过批次费用核算允许的上限")
        self.last_bound = (prompt_bound * self.input_price + maximum * self.output_price) / 1000000
        self.prompt_bound = prompt_bound
        self.output_bound = maximum
        self.reserve(self.last_bound)

    def after_request(self, response: Any):
        """用实际用量核对预留上限。要求严格计量时，无法确认用量会终止后续请求。"""
        usage = getattr(response, "usage", None)
        try:
            prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
            completion = int(getattr(usage, "completion_tokens", 0) or 0)
        except (TypeError, ValueError):
            prompt = completion = 0
        known = (usage is not None and isinstance(getattr(usage, 'prompt_tokens', None), int)
                 and isinstance(getattr(usage, 'completion_tokens', None), int)
                 and prompt > 0 and completion >= 0)
        if self.strict_usage and not known:
            prompt = completion = 0
        cost = (prompt * self.input_price + completion * self.output_price) / 1000000
        exceeded = (cost > self.last_bound or (self.strict_usage and
                    (prompt > self.prompt_bound or completion > self.output_bound)))
        self.record({"prompt_tokens": prompt, "completion_tokens": completion,
                     "cost_estimate_cny": str(cost), "bound_exceeded": exceeded,
                     "usage_available": known if self.strict_usage else usage is not None,
                     "request_id": str(getattr(response, "_request_id", "") or "")[:128],
                     "provider_response_id": str(getattr(response, "id", "") or "")[:128]})
        if self.strict_usage and not known:
            raise BatchStopped("供应商用量未知，保留预留费用并停止；禁止自动重发")
        if exceeded:
            raise BatchStopped("供应商用量超出请求上界，停止并核查计价")


current_budget: ContextVar[RequestBudget | None] = ContextVar("analysis_request_budget", default=None)


@contextmanager
def request_budget(guard: RequestBudget):
    token = current_budget.set(guard)
    try:
        yield
    finally:
        current_budget.reset(token)
