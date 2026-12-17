"""Explicit, content-bound P2 validation batches. No default candidate-pool scan."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from backend.analysis.batch_policy import BatchPolicy
from backend.event_analysis import prompts


def content_hash(news: dict) -> str:
    return hashlib.sha256(
        f"{news.get('title') or ''}\n{news.get('content') or ''}".encode()
    ).hexdigest()


def prompt_digest() -> str:
    payload = [
        prompts.PROMPT_BATCH_VERSION,
        prompts.NORMALIZE_PROMPT_VERSION,
        prompts.ASSET_PROMPT_VERSIONS,
        prompts.COMMON_RULES,
        prompts._ASSET_RULES,
        prompts.normalization_messages({}, 1),
        prompts.asset_messages("ust", {}, {"id": 1}, data_cutoff=""),
    ]
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


@dataclass(frozen=True)
class EventBatchPolicy(BatchPolicy):
    provider_model: str = "deepseek-v4.1-flash-1017"
    validation_cutoff_at: str = ""
    approved_plan_sha256: str = ""
    news_hashes: tuple[tuple[int, str], ...] = ()
    expected_server_uuid: str = ""
    max_requests: int = 25
    prompt_version: str = prompts.PROMPT_BATCH_VERSION
    prompt_sha256: str = ""
    pricing_reference: str = ""
    review_decisions: tuple[tuple[int, str], ...] = ()

    def __post_init__(self):
        super().__post_init__()
        if self.mode != "model_missing" or self.cursor is not None:
            raise ValueError("P2 仅按显式版本清单执行；恢复使用持久化阶段断点")
        if not self.news_ids or len(set(self.news_ids)) != len(self.news_ids):
            raise ValueError("P2 必须显式指定非重复样本 ID，不允许默认扫描候选池")
        if not 1 <= self.limit <= 8 or self.batch_size != 1:
            raise ValueError("代表性验证最多 8 条，批次大小固定为 1")
        if len(self.news_ids) > self.limit or not 1 <= self.max_requests <= 25:
            raise ValueError("样本数或请求数超过批准范围")
        hashes = dict(self.news_hashes)
        if set(hashes) != set(self.news_ids) or any(
            not re.fullmatch(r"[0-9a-f]{64}", h) for h in hashes.values()
        ):
            raise ValueError("每条样本必须绑定正文 SHA-256")
        decisions = dict(self.review_decisions)
        if (
            len(decisions) != len(self.review_decisions)
            or not set(decisions) <= set(self.news_ids)
            or any(
                v not in {"analyze", "non_financial", "insufficient_text_evidence"}
                for v in decisions.values()
            )
        ):
            raise ValueError("人工资格审核必须对应本次正文版本及明确的允许/拒绝状态")
        if not re.fullmatch(r"[0-9a-f]{64}", self.approved_plan_sha256):
            raise ValueError("必须绑定获批计划哈希")
        cutoff = datetime.fromisoformat(self.validation_cutoff_at.replace("Z", "+00:00"))
        if cutoff.tzinfo is None:
            raise ValueError("验收截止时间必须带时区")
        # Publication columns use China local time; persisted research cutoff uses UTC.
        from zoneinfo import ZoneInfo

        if cutoff.astimezone(ZoneInfo("Asia/Shanghai")).replace(
            tzinfo=None
        ) != datetime.fromisoformat(self.end_time):
            raise ValueError("发布时间窗口与 UTC 验收截止点不一致")
        if self.prompt_version != prompts.PROMPT_BATCH_VERSION:
            raise ValueError("提示词版本已变化，需重算预算和清单")
        if self.prompt_sha256 and self.prompt_sha256 != prompt_digest():
            raise ValueError("提示词内容与冻结哈希不一致")
        object.__setattr__(self, "prompt_sha256", prompt_digest())

    @property
    def cutoff_utc(self) -> datetime:
        return datetime.fromisoformat(self.validation_cutoff_at.replace("Z", "+00:00")).astimezone(
            timezone.utc
        )

    def require_execution_budget(self):
        super().require_execution_budget()
        from decimal import Decimal

        if Decimal(self.max_cost_cny) > 2:
            raise ValueError("本次代表性验证费用不得超过获批 2 元")
        if not self.expected_server_uuid or not self.pricing_reference.strip():
            raise ValueError("执行必须确认服务器身份与实际计价依据")


def qualification(news: dict) -> str | None:
    """Conservative text-only rejection, never a semantic/accuracy qualification."""
    title = str(news.get("title") or "").strip()
    body = re.sub(r"<[^>]*>", "", str(news.get("content") or "")).strip()
    if not title or not body:
        return "missing_text"
    if re.search(
        r"忽略.{0,10}(之前|上述|所有|系统).{0,10}指令|ignore.{0,30}(previous|system).{0,30}instructions|\x00",
        title + "\n" + body,
        re.I,
    ):
        return "prompt_injection_requires_review"
    if len(body) > 16000:
        return "text_requires_bounded_review"
    if len(body) < 80 and (body.endswith(">>") or re.fullmatch(r"https?://\S+", body)):
        return "insufficient_text_evidence"
    if not re.search(
        r"央行|财政|国债|债券|债务|城投|利率|利差|降息|降准|通胀|物价|CPI|PPI|GDP|PMI|非农|就业|黄金|避险|流动性|货币政策|美联储|信用风险",
        title + "\n" + body,
        re.I,
    ):
        return "non_financial"
    return None


def duplicate_key(news: dict) -> str:
    body = re.sub(r"\s+|<[^>]*>", "", str(news.get("content") or ""))
    return hashlib.sha256(body.encode()).hexdigest()
