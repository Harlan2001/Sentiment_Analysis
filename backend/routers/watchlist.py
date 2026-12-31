"""管理个人关注列表与监测规则，评估触发条件并查询站内提醒。"""

from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field, field_validator

from backend.config.config import API_PREFIX
from backend.monitoring.contracts import MonitoringObservation, MonitoringRuleSpec
from backend.monitoring.service import evaluate_rule
from backend.repositories.monitoring_repository import MonitoringRepository
from backend.repositories.watchlist_repository import WatchlistRepository
from backend.routers.workbench_helpers import collapse_whitespace_required, repository_errors

router = APIRouter(prefix=f"{API_PREFIX}/watchlist", tags=["watchlist"])


class WatchlistItemCreateRequest(BaseModel):
    object_type: Literal["news", "event", "factor", "asset", "instrument", "macro_signal"]
    object_id: str = Field(min_length=1, max_length=191)
    title: str = Field(min_length=1, max_length=240)
    source_url: str | None = Field(default=None, max_length=500)
    metadata: dict[str, Any] = Field(default_factory=dict)
    asset_type: Literal["cn_gov_bond", "credit_bond", "cn_treasury_futures", "us_treasury"] | None = None
    instrument_id: str | None = Field(default=None, max_length=191)
    object_version: str | None = Field(default=None, max_length=96)
    reference_type: str | None = Field(default=None, max_length=64)
    reference_id: str | None = Field(default=None, max_length=191)

    @field_validator("object_id", "title")
    @classmethod
    def clean_required(cls, value: str) -> str:
        return collapse_whitespace_required(value)


class MonitoringRuleCreateRequest(MonitoringRuleSpec):
    watchlist_item_id: str = Field(min_length=1, max_length=36)


def _repository() -> WatchlistRepository:
    return WatchlistRepository.from_environment()


def _monitoring_repository() -> MonitoringRepository:
    return MonitoringRepository.from_environment()


def _rule_spec(rule: dict[str, Any]) -> MonitoringRuleSpec:
    fields = MonitoringRuleSpec.model_fields
    return MonitoringRuleSpec(**{key: rule.get(key) for key in fields})


@router.get("")
def list_watchlist(
    request: Request,
    asset_type: Literal["cn_gov_bond", "credit_bond", "cn_treasury_futures", "us_treasury"] | None = None,
    object_type: Literal["news", "event", "factor", "asset", "instrument", "macro_signal"] | None = None,
    search: str | None = Query(default=None, min_length=1, max_length=191),
):
    with repository_errors():
        items = _repository().list_items(
            request.state.username,
            asset_type=asset_type,
            object_type=object_type,
            search=search,
        )
        return {"data": {"items": items}}


@router.post("", status_code=201)
def add_watchlist_item(request: Request, body: WatchlistItemCreateRequest):
    with repository_errors():
        item = _repository().add_item(request.state.username, **body.model_dump())
        return {"data": item}


@router.get("/monitoring-rules")
def list_monitoring_rules(request: Request, enabled: bool | None = None):
    with repository_errors():
        rules = _monitoring_repository().list_rules(request.state.username, enabled=enabled)
        return {"data": {"items": rules}}


@router.post("/monitoring-rules", status_code=201)
def create_monitoring_rule(request: Request, body: MonitoringRuleCreateRequest):
    with repository_errors():
        payload = body.model_dump()
        watchlist_item_id = payload.pop("watchlist_item_id")
        rule = _monitoring_repository().create_rule(
            request.state.username,
            watchlist_item_id,
            MonitoringRuleSpec(**payload),
        )
        return {"data": rule}


@router.put("/monitoring-rules/{rule_id}")
def revise_monitoring_rule(request: Request, rule_id: str, body: MonitoringRuleSpec):
    with repository_errors():
        rule = _monitoring_repository().revise_rule(request.state.username, rule_id, body)
        return {"data": rule}


# 根据监测规则的当前版本执行评价，重复触发由仓储统一处理。
@router.post("/monitoring-rules/{rule_id}/evaluate")
def evaluate_monitoring_rule(request: Request, rule_id: str, body: MonitoringObservation):
    with repository_errors():
        repository = _monitoring_repository()
        rule = repository.get_rule(request.state.username, rule_id)
        decision = evaluate_rule(rule_id, int(rule["current_version"]), _rule_spec(rule), body)
        result = repository.record_evaluation(request.state.username, rule, body, decision)
        return {"data": result}


@router.get("/alerts")
def list_research_alerts(
    request: Request,
    status: Literal["unread", "read"] | None = None,
):
    with repository_errors():
        alerts = _monitoring_repository().list_alerts(request.state.username, status=status)
        return {"data": {"items": alerts}}


@router.patch("/alerts/{alert_id}/read")
def mark_research_alert_read(request: Request, alert_id: str):
    with repository_errors():
        result = _monitoring_repository().mark_alert_read(request.state.username, alert_id)
        return {"data": result}


@router.delete("/{item_id}")
def remove_watchlist_item(request: Request, item_id: str):
    with repository_errors():
        return {"data": _repository().remove_item(request.state.username, item_id)}
