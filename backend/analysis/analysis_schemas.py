"""校验三阶段新闻分析和多资产研判输出，统一方向、期限和因子文本。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Direction = Literal["positive", "negative", "neutral"]
Horizon = Literal["短期", "中期", "长期"]
FactorCategory = Literal["POLICY", "MACRO", "LIQUIDITY", "RISK", "SENTIMENT", "INDUSTRY"]
FactorType = Literal["quantitative", "conceptual"]

_DIRECTION_ALIASES = {
    "positive": "positive",
    "bullish": "positive",
    "利多": "positive",
    "债券利多": "positive",
    "收益率下行": "positive",
    "negative": "negative",
    "bearish": "negative",
    "利空": "negative",
    "债券利空": "negative",
    "收益率上行": "negative",
    "neutral": "neutral",
    "中性": "neutral",
}

_HORIZON_ALIASES = {
    "短期": "短期",
    "short": "短期",
    "short_term": "短期",
    "中期": "中期",
    "medium": "中期",
    "medium_term": "中期",
    "长期": "长期",
    "long": "长期",
    "long_term": "长期",
}


def _normalize_direction(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    return _DIRECTION_ALIASES.get(value.strip().lower(), value.strip())


def _normalize_horizon(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    normalized = value.strip().lower()
    return _HORIZON_ALIASES.get(normalized, value.strip())


def _clean_string_list(value: Any, *, limit: int, item_limit: int) -> Any:
    """兼容模型只返回一段文本的情况，同时限制条数和每条长度，其他类型交给字段校验。"""
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return value
    cleaned: list[str] = []
    for item in value:
        if item is None:
            continue
        text = str(item).strip()
        if text:
            cleaned.append(text[:item_limit])
        if len(cleaned) >= limit:
            break
    return cleaned


class EventTrigger(BaseModel):
    model_config = ConfigDict(extra="ignore")

    event: str = Field(min_length=1, max_length=800)
    evidence: str = Field(default="", max_length=2000)


class EventExtraction(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str = Field(default="", max_length=2000)
    triggers: list[EventTrigger] = Field(default_factory=list)
    economic_variables: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    insufficient_information: bool = False

    @field_validator("summary", mode="before")
    @classmethod
    def _none_summary(cls, value: Any) -> str:
        return "" if value is None else str(value)

    @field_validator("triggers", mode="before")
    @classmethod
    def _normalize_triggers(cls, value: Any) -> Any:
        """将字符串触发事件转换为结构化条目，兼容旧字段名并限制最多二十项。"""
        if value is None:
            return []
        if not isinstance(value, list):
            return value
        normalized: list[Any] = []
        for item in value[:20]:
            if isinstance(item, str):
                normalized.append({"event": item})
            elif isinstance(item, dict):
                item = dict(item)
                if not item.get("event"):
                    for key in ("trigger", "description", "fact", "title"):
                        if item.get(key):
                            item["event"] = item[key]
                            break
                normalized.append(item)
        return normalized

    @field_validator("economic_variables", mode="before")
    @classmethod
    def _normalize_variables(cls, value: Any) -> Any:
        return _clean_string_list(value, limit=20, item_limit=200)

    @field_validator("uncertainties", mode="before")
    @classmethod
    def _normalize_uncertainties(cls, value: Any) -> Any:
        return _clean_string_list(value, limit=20, item_limit=1000)


class FactorCandidate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str = Field(min_length=1, max_length=100)
    name: str = Field(default="", max_length=200)
    category: FactorCategory | None = None
    type: FactorType | None = None
    direction: Direction = "neutral"
    logic_impact: str = Field(default="", max_length=3000)
    is_new_discovery: bool = False

    @field_validator("code", "name", "logic_impact", mode="before")
    @classmethod
    def _strip_text(cls, value: Any) -> Any:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("category", "type", mode="before")
    @classmethod
    def _empty_enum_to_none(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("direction", mode="before")
    @classmethod
    def _direction(cls, value: Any) -> Any:
        if value is None or value == "":
            return "neutral"
        return _normalize_direction(value)

    @field_validator("is_new_discovery", mode="before")
    @classmethod
    def _new_discovery(cls, value: Any) -> Any:
        return False if value is None else value


class FactorLinking(BaseModel):
    model_config = ConfigDict(extra="ignore")

    factors: list[FactorCandidate] = Field(default_factory=list)

    @field_validator("factors", mode="before")
    @classmethod
    def _limit_factors(cls, value: Any) -> Any:
        if value is None:
            return []
        if isinstance(value, list):
            return value[:30]
        return value


class Decision(BaseModel):
    model_config = ConfigDict(extra="ignore")

    direction: Direction
    horizon: Horizon = "短期"
    reason: str = Field(min_length=1, max_length=6000)
    dominant_logic: str = Field(default="", max_length=3000)
    conflicts: list[str] = Field(default_factory=list)

    @field_validator("direction", mode="before")
    @classmethod
    def _direction(cls, value: Any) -> Any:
        return _normalize_direction(value)

    @field_validator("horizon", mode="before")
    @classmethod
    def _horizon(cls, value: Any) -> Any:
        if value is None or value == "":
            return "短期"
        return _normalize_horizon(value)

    @field_validator("reason", "dominant_logic", mode="before")
    @classmethod
    def _text(cls, value: Any) -> Any:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("conflicts", mode="before")
    @classmethod
    def _conflicts(cls, value: Any) -> Any:
        return _clean_string_list(value, limit=10, item_limit=1500)


STAGE_SCHEMAS = {
    "event_extraction": EventExtraction,
    "factor_linking": FactorLinking,
    "decision": Decision,
}


class SynthesisExplanation(BaseModel):
    """模型只负责解释已保存的影响，资产标识和方向由服务端确定。"""

    model_config = ConfigDict(extra="forbid", strict=True)

    impact_id: int = Field(gt=0)
    reason: str = Field(min_length=1, max_length=6000)
    dominant_logic: str = Field(min_length=1, max_length=3000)
    application_ids: list[int]
    evidence_ids: list[int]
    information_gaps: list[str]


class SynthesisNote(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    note: str = Field(min_length=1, max_length=3000)
    impact_ids: list[int] = Field(min_length=2)
    evidence_ids: list[int] = Field(min_length=1)


class MultiAssetDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    overall_summary: str = Field(min_length=1, max_length=6000)
    assessments: list[SynthesisExplanation]
    cross_asset_notes: list[SynthesisNote]
