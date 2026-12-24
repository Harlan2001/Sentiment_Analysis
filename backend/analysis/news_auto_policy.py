"""Explicit activation, prices and a rolling three-calendar-month news window."""

from __future__ import annotations

import calendar
import json
import os
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from backend.analysis.batch_policy import NEWS_FLOOR
from backend.common.usage_audit import endpoint_fingerprint

CHINA = ZoneInfo("Asia/Shanghai")
SAAS_UUID = "ea3504ee-fb2d-11f0-8932-fa163e50f24d"
SAAS_DATABASE = "Sentiment_analysis"


def china_now() -> datetime:
    return datetime.now(CHINA).replace(tzinfo=None)


def news_window(now: datetime) -> tuple[datetime, datetime]:
    if now.tzinfo is not None:
        now = now.astimezone(CHINA).replace(tzinfo=None)
    month_index = now.year * 12 + now.month - 1 - 3
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    floor = now.replace(year=year, month=month, day=min(now.day, calendar.monthrange(year, month)[1]))
    return max(floor, NEWS_FLOOR), now


def in_window(published: datetime | None, now: datetime) -> bool:
    if not isinstance(published, datetime) or published.tzinfo is not None:
        return False
    start, end = news_window(now)
    return start <= published <= end


def positive_money(value: str) -> Decimal:
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number <= 0:
            raise ValueError("费用配置必须为有限正数")
        return number
    except InvalidOperation as exc:
        raise ValueError("费用配置无效") from exc


@dataclass(frozen=True)
class AutoNewsSettings:
    enabled: bool
    external_approved: bool = False
    model: str = ""
    provider: str = ""
    endpoint: str = ""
    daily_budget: str = "0"
    input_price: str = "0"
    output_price: str = "0"
    price_version: str = ""
    price_source: str = ""
    expected_database: str = ""
    expected_uuid: str = ""
    batch_size: int = 20
    poll_seconds: int = 60
    item_timeout_seconds: int = 120

    @classmethod
    def from_environment(cls) -> AutoNewsSettings:
        if os.getenv("NEWS_AUTO_ENABLED", "false").lower().strip() not in {"true", "1"}:
            return cls(enabled=False)
        from backend.config.config import (
            ANALYSIS_MODEL_REGISTRY,
            get_default_analysis_model_name,
            get_llm_api_key,
            get_llm_base_url,
        )

        model = os.getenv("NEWS_AUTO_MODEL", "").strip() or get_default_analysis_model_name()
        entry = ANALYSIS_MODEL_REGISTRY.get(model)
        if not entry or not entry.get("enabled"):
            raise ValueError("自动处理模型未登记或未启用")
        provider = entry["provider_model"]
        endpoint = get_llm_base_url()
        if not get_llm_api_key():
            raise ValueError("自动处理供应商尚未配置")
        fingerprint = endpoint_fingerprint(endpoint)
        try:
            prices = json.loads(os.getenv("LLM_USAGE_PRICES_JSON", "[]"))
            selected = [p for p in prices if p.get("provider_model") == provider
                        and p.get("endpoint_fingerprint") == fingerprint]
            if not fingerprint or len(selected) != 1:
                raise ValueError("需配置当前模型和供应商端点唯一对应的单价")
            price = selected[0]
            if price.get("currency") != "CNY":
                raise ValueError("自动处理预算只支持人民币计价")
            result = cls(
                enabled=True, model=model, provider=provider, endpoint=endpoint,
                external_approved=os.getenv("P8_EXTERNAL_LLM_APPROVED", "false").lower().strip() in {"true", "1"},
                daily_budget=os.getenv("NEWS_AUTO_DAILY_BUDGET_CNY", "0"),
                input_price=str(price["input_per_million"]),
                output_price=str(price["output_per_million"]),
                price_version=price["version"], price_source=price["source"],
                expected_database=os.getenv("NEWS_AUTO_DATABASE", ""),
                expected_uuid=os.getenv("NEWS_AUTO_DATABASE_UUID", ""),
                batch_size=int(os.getenv("NEWS_AUTO_BATCH_SIZE", "20")),
                poll_seconds=int(os.getenv("NEWS_AUTO_POLL_SECONDS", "60")),
                item_timeout_seconds=int(os.getenv("NEWS_AUTO_ITEM_TIMEOUT_SECONDS", "120")),
            )
            result.validate()
            return result
        except (KeyError, TypeError, AttributeError, json.JSONDecodeError) as exc:
            raise ValueError("自动处理费用配置不完整") from exc

    def validate(self) -> None:
        if not self.enabled:
            raise ValueError("自动处理未启用")
        if not self.external_approved:
            raise ValueError("外部大模型执行尚未授权")
        positive_money(self.daily_budget)
        positive_money(self.input_price)
        positive_money(self.output_price)
        if not all(isinstance(v, str) and v.strip() for v in (
            self.model, self.provider, self.endpoint, self.price_version, self.price_source,
            self.expected_database, self.expected_uuid,
        )):
            raise ValueError("自动处理模型、价格来源或目标身份不完整")
        if not 1 <= self.batch_size <= 100 or not 5 <= self.poll_seconds <= 3600:
            raise ValueError("自动处理批次或轮询间隔超出范围")
        if not 10 <= self.item_timeout_seconds <= 600:
            raise ValueError("单条处理超时须在 10..600 秒")
        if self.expected_database == SAAS_DATABASE:
            if self.expected_uuid != SAAS_UUID:
                raise ValueError("生产自动处理仅允许核验过的京东云实例")
        elif not (self.expected_database.endswith("_test")
                  and os.getenv("MYSQL_TEST_DATABASE") == self.expected_database
                  and self.expected_uuid != SAAS_UUID):
            raise ValueError("需明确授权的生产目标或显式隔离测试库")
