"""公共事件与资产影响的稳定契约及金融语义校验。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

ASSET_SCOPES = ("cgb", "credit", "futures", "ust")
ANALYSIS_STATES = (
    "not_analyzed",
    "no_significant_impact",
    "insufficient_evidence",
    "impact_identified",
    "analysis_failed",
)
FACT_STATES = (
    "fact",
    "opinion",
    "prediction",
    "market_expectation",
    "confirmed_arrangement",
)
TARGET_DIRECTIONS = ("up", "down", "flat")
MARKET_EFFECTS = ("bullish", "bearish", "neutral")


class ContractError(ValueError):
    """模型输出不符合公共契约或金融方向规则。"""


def _required_text(payload: dict[str, Any], key: str, *, max_length: int) -> str:
    value = str(payload.get(key) or "").strip()
    if not value:
        raise ContractError(f"{key} 不能为空")
    if len(value) > max_length:
        raise ContractError(f"{key} 超过 {max_length} 字符")
    return value


def _optional_score(payload: dict[str, Any], key: str) -> float | None:
    value = payload.get(key)
    if value is None:
        return None
    try:
        score = float(value)
    except (TypeError, ValueError) as exc:
        raise ContractError(f"{key} 必须是 0-1 数值") from exc
    if not 0 <= score <= 1:
        raise ContractError(f"{key} 必须位于 0-1")
    return score


def _string_list(payload: dict[str, Any], key: str, *, max_items: int = 12) -> list[str]:
    value = payload.get(key) or []
    if not isinstance(value, list):
        raise ContractError(f"{key} 必须是数组")
    return [str(item).strip() for item in value[:max_items] if str(item).strip()]


def _instrument_id(asset_scope: str, payload: dict[str, Any]) -> str:
    """按资产类别规范化标的代码，拒绝把其他市场的期限或合约当作当前标的。"""
    raw = str(payload.get("instrument_id") or "ALL").strip().upper().replace("-", "_")
    allowed = {
        "cgb": {"2Y", "5Y", "10Y", "30Y", "ALL"},
        "credit": {"ALL"},
        "futures": {"TS", "TF", "T", "TL", "ALL"},
        "ust": {"2Y", "5Y", "10Y", "30Y", "ALL"},
    }
    prefixes = {
        "cgb": ("CGB_", "CGB"),
        "futures": ("CFFEX_",),
        "ust": ("UST_", "US_", "UST", "US"),
    }
    if asset_scope not in allowed:
        return raw[:64]
    candidates = [raw]
    candidates.extend(raw.removeprefix(prefix) for prefix in prefixes.get(asset_scope, ()))
    instrument_id = next((item for item in candidates if item in allowed[asset_scope]), None)
    if instrument_id is None:
        raise ContractError(f"{asset_scope} 不支持的 instrument_id: {raw}")
    return instrument_id


@dataclass(frozen=True)
class NormalizedEvent:
    canonical_title: str
    event_type: str
    fact_state: str
    summary: str
    event_time: datetime | None
    event_time_precision: str
    family_title: str
    is_material_update: bool

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "NormalizedEvent":
        """从模型输出构造公共事件，核对事实状态并解析有明确格式的事件时间。"""
        fact_state = _required_text(payload, "fact_state", max_length=48)
        if fact_state not in FACT_STATES:
            raise ContractError(f"不支持的 fact_state: {fact_state}")
        raw_time = payload.get("event_time")
        event_time = None
        if raw_time:
            try:
                event_time = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
            except ValueError as exc:
                raise ContractError("event_time 必须是 ISO 8601 时间") from exc
        return cls(
            canonical_title=_required_text(payload, "canonical_title", max_length=512),
            event_type=_required_text(payload, "event_type", max_length=64),
            fact_state=fact_state,
            summary=_required_text(payload, "summary", max_length=4000),
            event_time=event_time,
            event_time_precision=str(payload.get("event_time_precision") or "unknown")[:16],
            family_title=str(payload.get("family_title") or payload.get("canonical_title") or "")[:512],
            is_material_update=bool(payload.get("is_material_update", False)),
        )


@dataclass(frozen=True)
class AssetImpact:
    asset_scope: str
    instrument_id: str
    target_metric: str
    target_direction: str | None
    market_effect: str | None
    analysis_state: str
    horizon: str | None
    strength: float | None
    confidence: float | None
    reason: str
    transmission_path: list[str]
    decomposition: dict[str, Any]
    invalidations: list[str]
    evidence_refs: list[str]

    @classmethod
    def from_payload(cls, asset_scope: str, payload: dict[str, Any]) -> "AssetImpact":
        """将单个资产的研判转换为领域记录，核对标的、分析状态和方向是否相容。"""
        if asset_scope not in ASSET_SCOPES:
            raise ContractError(f"不支持的资产: {asset_scope}")
        state = _required_text(payload, "analysis_state", max_length=48)
        if state not in ANALYSIS_STATES:
            raise ContractError(f"不支持的 analysis_state: {state}")
        direction = payload.get("target_direction")
        direction = str(direction).strip() if direction is not None else None
        effect = payload.get("market_effect")
        effect = str(effect).strip() if effect is not None else None
        if direction and direction not in TARGET_DIRECTIONS:
            raise ContractError(f"不支持的 target_direction: {direction}")
        if effect and effect not in MARKET_EFFECTS:
            raise ContractError(f"不支持的 market_effect: {effect}")
        if state == "impact_identified" and (not direction or not effect):
            raise ContractError("impact_identified 必须给出目标方向和市场效果")
        if state in {"not_analyzed", "insufficient_evidence", "analysis_failed"} and (
            direction or effect
        ):
            raise ContractError(f"{state} 不得伪装成有方向结论")
        if state == "no_significant_impact" and (
            direction != "flat" or effect != "neutral"
        ):
            raise ContractError("无显著影响必须使用 flat/neutral")
        impact = cls(
            asset_scope=asset_scope,
            instrument_id=_instrument_id(asset_scope, payload),
            target_metric=_required_text(payload, "target_metric", max_length=64),
            target_direction=direction,
            market_effect=effect,
            analysis_state=state,
            horizon=(str(payload.get("horizon")).strip()[:32] if payload.get("horizon") else None),
            strength=_optional_score(payload, "strength"),
            confidence=_optional_score(payload, "confidence"),
            reason=str(payload.get("reason") or "").strip()[:4000],
            transmission_path=_string_list(payload, "transmission_path"),
            decomposition=payload.get("decomposition") if isinstance(payload.get("decomposition"), dict) else {},
            invalidations=_string_list(payload, "invalidations"),
            evidence_refs=_string_list(payload, "evidence_refs"),
        )
        validate_financial_direction(impact)
        return impact


def validate_financial_direction(impact: AssetImpact) -> None:
    """执行确定性的方向规则，拒绝模型把不同市场指标混为一谈。"""
    if impact.analysis_state != "impact_identified":
        return
    metric = impact.target_metric.lower()
    direction, effect = impact.target_direction, impact.market_effect
    if impact.asset_scope == "credit" and metric == "credit_spread":
        expected = "bearish" if direction == "up" else "bullish" if direction == "down" else "neutral"
        if effect != expected:
            raise ContractError("信用利差走阔应为利空，收窄应为利多")
    if impact.asset_scope == "futures":
        if "position" in metric or "holding" in metric:
            raise ContractError("持仓结构不得作为国债期货价格方向")
        if metric == "futures_price":
            expected = "bullish" if direction == "up" else "bearish" if direction == "down" else "neutral"
            if effect != expected:
                raise ContractError("国债期货价格上涨应为利多，下跌应为利空")
    if impact.asset_scope in {"cgb", "ust"} and metric == "yield":
        expected = "bullish" if direction == "down" else "bearish" if direction == "up" else "neutral"
        if effect != expected:
            raise ContractError("债券收益率下行应为利多，上行应为利空")
