"""P3 多资产因子治理的纯业务规则。

本模块不访问数据库或模型服务，便于用确定性夹具验证标准化、审核隔离、
生命周期、三维评价和直接冲突规则。旧 ``factor/news_factor`` 链路不调用这里，
从而保持中国国债既有行为不变。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

ASSET_SCOPES = frozenset({"cgb", "credit", "futures", "ust"})
FACTOR_STATUSES = frozenset(
    {
        "candidate",
        "reviewing",
        "active",
        "dormant",
        "watch",
        "paused",
        "merged",
        "rejected",
        "retired",
    }
)
APPLICATION_STATUSES = frozenset({"eligible", "restricted", "insufficient_evidence", "paused"})
TRANSMISSION_RELATION_TYPES = frozenset({"direct", "indirect", "common_driver"})
TRANSMISSION_INFERENCE_TYPES = frozenset(
    {"mechanism", "ai_inference", "case_association", "statistical_association"}
)
TRANSMISSION_VALIDATION_STATUSES = frozenset(
    {
        "hypothesis",
        "case_supported",
        "statistically_supported",
        "insufficient_evidence",
        "not_supported",
    }
)

ASSET_NAMESPACES: dict[str, frozenset[str]] = {
    "credit": frozenset(
        {
            "credit.rating",
            "credit.payment",
            "credit.refinancing",
            "credit.fundamental",
            "credit.issuer",
            "credit.liquidity",
            "credit.supply_demand",
        }
    ),
    "futures": frozenset(
        {
            "futures.position",
            "futures.contract",
            "futures.basis",
            "futures.delivery",
            "futures.spread",
            "futures.liquidity",
            "futures.hedging",
        }
    ),
    "ust": frozenset(
        {
            "ust.fed",
            "ust.inflation",
            "ust.growth_employment",
            "ust.supply_auction",
            "ust.risk_liquidity",
            "ust.term_premium",
        }
    ),
}
ALL_NAMESPACES = frozenset({"public"}).union(*ASSET_NAMESPACES.values())

_TRANSITIONS: dict[str, frozenset[str]] = {
    "candidate": frozenset({"reviewing", "rejected", "merged"}),
    "reviewing": frozenset({"candidate", "active", "rejected", "merged"}),
    "active": frozenset({"dormant", "watch", "paused", "merged", "retired"}),
    "dormant": frozenset({"reviewing", "active", "paused", "retired"}),
    "watch": frozenset({"reviewing", "active", "paused", "retired"}),
    "paused": frozenset({"reviewing", "active", "retired"}),
    "rejected": frozenset({"reviewing"}),
    "retired": frozenset({"reviewing"}),
    "merged": frozenset(),
}


class FactorRuleError(ValueError):
    """因子治理输入违反正式金融或生命周期规则。"""


def normalize_label(value: str) -> str:
    """生成仅用于精确别名匹配的稳定标签；不做模糊语义合并。"""

    return re.sub(r"[\W_]+", "", value.strip().casefold(), flags=re.UNICODE)


def label_hash(value: str) -> str:
    return hashlib.sha256(normalize_label(value).encode("utf-8")).hexdigest()


def validate_namespace(namespace: str, asset_scope: str | None = None) -> None:
    """公有因子可跨资产使用，资产专属命名空间须与目标资产一致。"""
    if namespace not in ALL_NAMESPACES:
        raise FactorRuleError(f"未知因子命名空间: {namespace}")
    if asset_scope is not None and asset_scope not in ASSET_SCOPES:
        raise FactorRuleError(f"未知资产范围: {asset_scope}")
    if namespace == "public":
        return
    expected_asset = namespace.split(".", 1)[0]
    if asset_scope is not None and expected_asset != asset_scope:
        raise FactorRuleError(f"{namespace} 只能用于 {expected_asset}，不能用于 {asset_scope}")


def validate_transition(
    current: str, target: str, *, merged_into_factor_id: int | None = None
) -> None:
    """根据当前因子状态检查目标状态是否属于允许的下一步。"""
    if current not in FACTOR_STATUSES or target not in FACTOR_STATUSES:
        raise FactorRuleError("未知因子生命周期状态")
    if target not in _TRANSITIONS[current]:
        raise FactorRuleError(f"不允许从 {current} 转换到 {target}")
    if target == "merged" and not merged_into_factor_id:
        raise FactorRuleError("合并因子必须指定目标因子")


def validate_transmission(payload: Mapping[str, Any]) -> None:
    """校验跨资产传导的关系类型、推断方式和验证状态，防止混淆观测与推断。"""
    if payload.get("relation_type") not in TRANSMISSION_RELATION_TYPES:
        raise FactorRuleError("跨资产关系类型无效")
    if payload.get("inference_type") not in TRANSMISSION_INFERENCE_TYPES:
        raise FactorRuleError("跨资产推断类型无效")
    if payload.get("validation_status") not in TRANSMISSION_VALIDATION_STATUSES:
        raise FactorRuleError("跨资产验证状态无效")
    if not str(payload.get("mechanism") or "").strip():
        raise FactorRuleError("跨资产传导机制不能为空")
    if (
        payload.get("inference_type") == "statistical_association"
        and payload.get("validation_status") == "case_supported"
    ):
        raise FactorRuleError("统计关联不能标记为单案例因果支持")


@dataclass(frozen=True)
class MappingResult:
    state: str
    factor_id: int | None
    mapping_basis: str
    normalized_label: str


def match_standard_factor(
    raw_label: str,
    *,
    fact_state: str,
    asset_scope: str,
    definitions: Iterable[Mapping[str, Any]],
) -> MappingResult:
    """按稳定键、标准名称和已批准别名匹配，不用相似度直接发布。"""

    normalized = normalize_label(raw_label)
    if not normalized:
        raise FactorRuleError("原始因子标签不能为空")
    matches = {}
    for definition in definitions:
        if definition.get("status") != "active":
            continue
        if definition.get("valid_to"):
            continue
        namespace = str(definition.get("namespace") or "")
        validate_namespace(namespace)
        if namespace != "public" and namespace.split(".", 1)[0] != asset_scope:
            continue
        keys = {
            normalize_label(str(definition.get("stable_key") or "")): "stable_key",
            normalize_label(str(definition.get("standard_name") or "")): "standard_name",
        }
        if normalized in keys:
            matches[int(definition["id"])] = keys[normalized]
        for alias in definition.get("aliases") or []:
            if alias.get("valid_to") or alias.get("alias_type", "approved") != "approved":
                continue
            alias_state = str(alias.get("fact_state_scope") or "any")
            if alias_state not in {"any", fact_state}:
                continue
            if normalize_label(str(alias.get("alias_text") or "")) == normalized:
                matches.setdefault(int(definition["id"]), "approved_alias")
    if len(matches) > 1:
        return MappingResult("ambiguous", None, "multiple_exact_matches_require_review", normalized)
    if matches:
        factor_id, basis = next(iter(matches.items()))
        return MappingResult("matched", factor_id, basis, normalized)
    return MappingResult("candidate", None, "no_reliable_exact_match", normalized)


def build_review_input(extraction: Mapping[str, Any]) -> dict[str, Any]:
    """构造与提取结论隔离的审核输入。

    刻意不传 ``suggested_factor_id/mapping_basis/extraction_reasoning`` 等提取结论，
    审核模型只看到原始标签、上下文、证据和必要业务范围。
    """

    allowed = (
        "raw_factor_label",
        "raw_category",
        "fact_state",
        "asset_scope",
        "instrument_id",
        "target_metric",
        "horizon",
        "driver",
        "evidence_ids",
    )
    return {key: extraction.get(key) for key in allowed}


def validate_review_decision(decision: Mapping[str, Any]) -> tuple[bool, list[str]]:
    """分别检查复核结论、理由及通过所需的证据，收集所有问题供调用方展示。"""
    errors: list[str] = []
    outcome = str(decision.get("outcome") or "")
    if outcome not in {"approved", "needs_evidence", "rejected"}:
        errors.append("审核结论无效")
    if not str(decision.get("reason") or "").strip():
        errors.append("审核依据不能为空")
    if outcome == "approved":
        try:
            validate_namespace(
                str(decision.get("namespace") or ""), str(decision.get("asset_scope") or "")
            )
        except FactorRuleError as exc:
            errors.append(str(exc))
        if not str(decision.get("standard_name") or "").strip():
            errors.append("审核通过时标准名称不能为空")
        if not (decision.get("evidence_ids") or []):
            errors.append("审核通过必须引用证据")
    return not errors, errors


def may_auto_publish(review_outcome: str, program_checks_passed: bool) -> bool:
    return review_outcome == "approved" and program_checks_passed


def _comparison_key(item: Mapping[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(item.get("asset_scope") or ""),
        str(item.get("instrument_id") or "ALL"),
        str(item.get("target_metric") or ""),
        str(item.get("horizon") or ""),
    )


def find_direct_conflicts(items: Iterable[Mapping[str, Any]]) -> list[tuple[Any, Any]]:
    """只把同资产、同标的、同指标、同周期的相反方向认定为直接冲突。"""

    rows = list(items)
    conflicts: list[tuple[Any, Any]] = []
    opposite = {("up", "down"), ("down", "up"), ("bullish", "bearish"), ("bearish", "bullish")}
    for index, left in enumerate(rows):
        for right in rows[index + 1 :]:
            if _comparison_key(left) != _comparison_key(right):
                continue
            left_direction = str(left.get("target_direction") or left.get("market_effect") or "")
            right_direction = str(right.get("target_direction") or right.get("market_effect") or "")
            if (left_direction, right_direction) in opposite:
                conflicts.append((left.get("id"), right.get("id")))
    return conflicts


def independent_evaluation(
    *,
    event_importance: Any = None,
    activity: Mapping[str, Any] | None = None,
    historical_effectiveness: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """保持三个评价维度独立；缺少历史样本时明确证据不足。"""

    effectiveness = dict(historical_effectiveness or {})
    if not effectiveness or not int(effectiveness.get("sample_count") or 0):
        effectiveness = {"status": "insufficient_evidence", "sample_count": 0}
    return {
        "event_importance": event_importance,
        "activity": dict(activity or {}),
        "historical_effectiveness": effectiveness,
    }
