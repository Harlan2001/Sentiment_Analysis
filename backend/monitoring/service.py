"""不依赖行情或 AI 的确定性监测评价器。"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from backend.monitoring.contracts import (
    ComparisonOperator,
    MonitoringCondition,
    MonitoringDecision,
    MonitoringObservation,
    MonitoringRuleSpec,
)


def _compare(left: Decimal, operator: ComparisonOperator, right: Decimal) -> bool:
    return {
        ComparisonOperator.GT: left > right,
        ComparisonOperator.GTE: left >= right,
        ComparisonOperator.LT: left < right,
        ComparisonOperator.LTE: left <= right,
        ComparisonOperator.EQ: left == right,
    }[operator]


def _dedupe_key(rule_id: str, rule_version: int, observation: MonitoringObservation) -> str:
    source_identity = (
        observation.event_family_id
        or observation.data_batch_id
        or observation.source_record_id
        or observation.data_at.isoformat()
    )
    raw = f"{rule_id}:{rule_version}:{source_identity}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def evaluate_rule(
    rule_id: str,
    rule_version: int,
    spec: MonitoringRuleSpec,
    observation: MonitoringObservation,
) -> MonitoringDecision:
    """评价一条观测；冷却和跨请求去重由持久化层原子处理。"""
    dedupe_key = _dedupe_key(rule_id, rule_version, observation)
    if not spec.enabled:
        return MonitoringDecision(
            matched=False,
            eligible=False,
            status="rule_disabled",
            reason="规则未启用",
            dedupe_key=dedupe_key,
        )
    age_seconds = (observation.evaluated_at - observation.data_at).total_seconds()
    if age_seconds > spec.maximum_data_age_seconds:
        return MonitoringDecision(
            matched=False,
            eligible=False,
            status="stale_data",
            observed_value=observation.observed_value,
            reason="观测数据已超过规则允许的数据年龄",
            dedupe_key=dedupe_key,
        )
    if spec.condition_type == MonitoringCondition.EVENT:
        if observation.event_occurred is None:
            return MonitoringDecision(
                matched=False,
                eligible=False,
                status="insufficient_data",
                reason="事件条件缺少事件发生状态",
                dedupe_key=dedupe_key,
            )
        matched = observation.event_occurred
        return MonitoringDecision(
            matched=matched,
            eligible=True,
            status="matched" if matched else "not_matched",
            reason=None if matched else "未观察到目标事件",
            dedupe_key=dedupe_key,
        )

    if observation.observed_value is None:
        return MonitoringDecision(
            matched=False,
            eligible=False,
            status="insufficient_data",
            reason="数值条件缺少实际观测值",
            dedupe_key=dedupe_key,
        )
    comparison_value = observation.observed_value
    if spec.condition_type == MonitoringCondition.CHANGE:
        if observation.previous_value is None:
            return MonitoringDecision(
                matched=False,
                eligible=False,
                status="insufficient_data",
                observed_value=observation.observed_value,
                reason="变化条件缺少可比的上一观测值",
                dedupe_key=dedupe_key,
            )
        comparison_value = observation.observed_value - observation.previous_value
    assert spec.operator is not None and spec.threshold_value is not None
    matched = _compare(comparison_value, spec.operator, spec.threshold_value)
    return MonitoringDecision(
        matched=matched,
        eligible=True,
        status="matched" if matched else "not_matched",
        comparison_value=comparison_value,
        observed_value=observation.observed_value,
        reason=None if matched else "观测值未满足规则条件",
        dedupe_key=dedupe_key,
    )


def alert_disposition(
    decision: MonitoringDecision,
    *,
    duplicate_exists: bool,
    latest_triggered_at: datetime | None,
    evaluated_at: datetime,
    cooldown_seconds: int,
) -> str:
    """决定是否创建主提醒；重复及冷却抑制不改变原始评价事实。"""
    if not decision.matched:
        return decision.status
    if duplicate_exists:
        return "duplicate_suppressed"
    if latest_triggered_at is not None and cooldown_seconds > 0:
        if latest_triggered_at.tzinfo is None:
            latest_triggered_at = latest_triggered_at.replace(tzinfo=timezone.utc)
        cooldown_until = latest_triggered_at + timedelta(seconds=cooldown_seconds)
        if evaluated_at.astimezone(timezone.utc) < cooldown_until.astimezone(timezone.utc):
            return "cooldown_suppressed"
    return "matched"
