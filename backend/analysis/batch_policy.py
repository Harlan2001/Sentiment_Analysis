"""Bounded, newest-first analysis batch contracts; no database or model effects."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

NEWS_FLOOR = datetime(2026, 9, 14)


def batch_datetime(value: str | datetime) -> datetime:
    parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
    if parsed.tzinfo is not None:
        raise ValueError("批处理时间须为数据库本地时间，不接受带时区的游标")
    return parsed


@dataclass(frozen=True)
class NewsCursor:
    pub_time: str
    news_id: int

    def __post_init__(self):
        if batch_datetime(self.pub_time) < NEWS_FLOOR or self.news_id <= 0:
            raise ValueError("游标超出新闻硬边界或 ID 无效")

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> NewsCursor:
        return cls(str(row["pub_time"]), int(row["news_id"]))


@dataclass(frozen=True)
class BatchPolicy:
    model_name: str
    mode: str = "model_missing"
    start_time: str = "2026-09-14 00:00:00"
    end_time: str = ""
    limit: int = 100
    batch_size: int = 20
    max_cost_cny: str = "0"
    input_cny_per_million: str | None = None
    output_cny_per_million: str | None = None
    max_failure_rate: float = 0.2
    min_attempts: int = 1
    news_ids: tuple[int, ...] = ()
    cursor: NewsCursor | None = None

    def __post_init__(self):
        if not self.model_name or self.mode not in {"model_missing", "force_rerun"}:
            raise ValueError("模型或执行模式无效")
        start = max(batch_datetime(self.start_time), NEWS_FLOOR)
        end = batch_datetime(self.end_time) if self.end_time else datetime.now()
        if end < start:
            raise ValueError("截止时间早于新闻硬边界")
        object.__setattr__(self, "start_time", str(start))
        object.__setattr__(self, "end_time", str(end))
        if not 1 <= self.limit <= 10000 or not 1 <= self.batch_size <= 1000:
            raise ValueError("limit 须在 1..10000，batch_size 须在 1..1000")
        if not 0 <= self.max_failure_rate <= 1 or self.min_attempts < 1:
            raise ValueError("失败率或最小尝试数无效")
        for value in [self.max_cost_cny, self.input_cny_per_million, self.output_cny_per_million]:
            try:
                valid = value is None or (Decimal(value).is_finite() and Decimal(value) >= 0)
            except InvalidOperation:
                valid = False
            if not valid:
                raise ValueError("费用参数须为有限非负数")
        if any(n <= 0 for n in self.news_ids):
            raise ValueError("新闻 ID 必须为正整数")
        if self.cursor and not start <= batch_datetime(self.cursor.pub_time) <= end:
            raise ValueError("游标不在当前批次时间范围")

    def require_execution_budget(self):
        if Decimal(self.max_cost_cny) <= 0:
            raise ValueError("执行必须设置正数费用上限")
        if any(v is None or Decimal(v) <= 0 for v in [self.input_cny_per_million, self.output_cny_per_million]):
            raise ValueError("执行必须显式提供适用的输入/输出 Token 单价；未知价格只允许 dry-run")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(self.to_dict(), sort_keys=True).encode()).hexdigest()


def initial_checkpoint(policy: BatchPolicy) -> dict[str, Any]:
    return {
        "cursor": asdict(policy.cursor) if policy.cursor else None,
        "processed_news": 0, "success_news": 0, "failed_news": 0, "skipped_news": 0,
        "reserved_cost_cny": "0", "usage_cost_estimate_cny": "0", "requests": 0,
        "prompt_tokens": 0, "completion_tokens": 0, "inflight": None, "stop_reason": None,
    }
