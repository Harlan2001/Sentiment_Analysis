"""查询预测能力，预检实际行情覆盖情况，在开发测试环境运行基准模型。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from backend.research.event_study import dataset_hash
from backend.research.forecast.baseline import (
    evaluate_predictions,
    predict_baseline,
    train_majority_direction,
)
from backend.research.forecast.contracts import ForecastObservation
from backend.research.forecast.dataset import build_direction_dataset, purged_time_split
from backend.research.forecast.registry import REGISTRY_VERSION, ForecastCapabilityRegistry
from backend.research.market_service import MarketDataService
from backend.research.platform_readiness import require_feature
from backend.research.profiles import get_asset_profile
from backend.research.source_binding import BoundResearchData


class ForecastEngineeringService:
    def __init__(
        self,
        registry: ForecastCapabilityRegistry | None = None,
        market_service: MarketDataService | None = None,
    ) -> None:
        self.registry = registry or ForecastCapabilityRegistry()
        self.market_service = market_service or MarketDataService()

    def capabilities(
        self,
        *,
        asset_scope: str | None = None,
        instrument_id: str | None = None,
    ) -> dict[str, object]:
        """按资产或标的筛选已登记的预测目标，将使用条件一并返回。"""
        targets = self.registry.list(asset_scope=asset_scope, instrument_id=instrument_id)
        return {
            "registry_version": REGISTRY_VERSION,
            "stage_status": "conditional_admission_engineering",
            "targets": [target.model_dump(mode="json") for target in targets],
            "limitations": [
                "新增资产当前只开放工程框架和开发测试链路",
                "测试模型与模拟结果不得作为正式预测表现",
                "未授权真实付费模型、生产迁移和生产发布",
            ],
        }

    def capability_view(self, target_key: str) -> dict[str, object]:
        """将单个目标及其资格限制转换成接口可直接展示的能力说明。"""
        target = self.registry.resolve(target_key)
        state_by_status = {
            "legacy_compatible": "degraded",
            "engineering_only": "insufficient_evidence",
            "blocked": "target_not_enabled",
            "formal": "normal",
        }
        return {
            "target": target.model_dump(mode="json"),
            "result_state": state_by_status[target.capability_status],
            "reason": target.capability_reason,
            "recovery_conditions": target.blockers,
            "legacy_endpoint": "/sapi/forecast" if target.legacy_compatible else None,
        }

    def dataset_preview(self, target_key: str, *, limit: int = 260) -> dict[str, object]:
        """使用真实只读市场序列评估工程可构建性，不执行模型训练或写库。"""

        target = self.registry.resolve(target_key)
        if target.capability_status == "blocked":
            return {
                **self.capability_view(target_key),
                "dataset": None,
                "limitations": target.blockers,
            }
        if target.forecast_type != "direction":
            return {
                **self.capability_view(target_key),
                "dataset": None,
                "limitations": ["当前数据集构建器只实现方向标签；其他预测类型保持独立门控"],
            }
        profile = get_asset_profile(target.asset_scope)
        selector = target.instrument_id.rsplit("_", 1)[-1]
        snapshot = self.market_service.snapshot(target.asset_scope, selector=selector, limit=limit)
        instrument = next(
            (item for item in snapshot.instruments if item.instrument_id == target.instrument_id),
            None,
        )
        if instrument is None:
            raise ValueError("目标标的没有可用市场序列")
        if instrument.metric != target.target_metric:
            return {
                **self.capability_view(target_key),
                "dataset": None,
                "reason": "行情指标不符：会员持仓结构不能替代价格，信用收益率不能替代利差",
            }
        observations: list[ForecastObservation] = []
        timezone = ZoneInfo(profile.timezone)
        for item in instrument.series:
            observed_at = datetime.fromisoformat(item.observed_at)
            if observed_at.tzinfo is None:
                observed_at = observed_at.replace(tzinfo=timezone)
            value = item.value
            if target.asset_scope == "credit_bond" and target.target_metric == "credit_yield":
                raw = item.components.get("credit_yield")
                value = float(raw) if raw is not None else None
            observations.append(
                ForecastObservation(
                    observed_at=observed_at,
                    available_at=None,
                    value=value,
                    source=snapshot.source.get("code", "unknown"),
                    source_version=f"legacy-date-series:{item.observed_at}",
                    quality_status=snapshot.quality.status,
                )
            )
        dataset = build_direction_dataset(
            target,
            observations,
            qualification="exploratory",
        )
        return {
            "target": target.model_dump(mode="json"),
            "dataset": {
                "dataset_version": dataset.dataset_version,
                "qualification": dataset.qualification,
                "sample_count": len(dataset.samples),
                "eligible_count": len(dataset.eligible_samples),
                "excluded_count": len(dataset.samples) - len(dataset.eligible_samples),
                "source_latest_observation": snapshot.quality.latest_observation,
                "limitations": dataset.limitations,
            },
            "result_state": "insufficient_evidence",
            "reason": "真实行情可以验证数据集构建，但旧表缺少可信历史available_at，不能正式训练",
        }

    def dataset_preview_from_source(self, target_key: str, data: BoundResearchData) -> dict:
        """显式来源的探索预览；无训练、发布或正式资格授予。"""
        target = self.registry.resolve(target_key)
        require_feature("forecast_research", target.asset_scope)
        data.assert_identity(target.asset_scope, target.instrument_id,
                             target.target_metric, data.cutoff)
        if target.capability_status == "blocked" or target.forecast_type != "direction":
            return {**self.capability_view(target_key), "dataset": None,
                    "source_binding": data.header(), "formal_qualification": False}
        data.require_ready()
        observations = [ForecastObservation(
            observed_at=p.observed_at, available_at=p.available_at, value=p.value,
            source=p.source, source_version=p.source_version, quality_status=p.quality_status,
        ) for p in data.points()]
        dataset = build_direction_dataset(target, observations, qualification="exploratory")
        bound_version = "source-dataset:" + dataset_hash({
            "market_data_version": data.data_version, "dataset_version": dataset.dataset_version,
        })
        return {
            "target": target.model_dump(mode="json"), "source_binding": data.header(),
            "dataset": {"dataset_version": bound_version,
                        "market_data_version": data.data_version,
                        "qualification": dataset.qualification,
                        "sample_count": len(dataset.samples),
                        "eligible_count": len(dataset.eligible_samples)},
            "result_state": "insufficient_evidence", "formal_qualification": False,
            "limitations": ["仅作探索性数据预览；仍需已发布且当前有效的事件研究凭证、独立样本和时间切分"],
        }

    def run_development_test_pipeline(
        self,
        target_key: str,
        observations: list[ForecastObservation],
    ) -> dict[str, object]:
        """供测试环境调用的完整基准流水线；不调用LLM、不自动持久化。"""

        target = self.registry.resolve(target_key)
        if target.target_metric != "yield":
            raise ValueError("旧开发入口没有合约价格/利差标签；会员持仓结构不能替代价格")
        if target.capability_status == "blocked":
            raise ValueError(target.capability_reason)
        if target.forecast_type != "direction":
            raise ValueError("开发测试基准流水线当前只支持方向预测目标")
        dataset = build_direction_dataset(
            target,
            observations,
            qualification="development_test",
        )
        split = purged_time_split(dataset.samples)
        artifact = train_majority_direction(
            split.train,
            target_key=target.target_key,
            dataset_version=dataset.dataset_version,
        )
        records = predict_baseline(artifact, split.test)
        evaluation = evaluate_predictions(
            records,
            target_key=target.target_key,
            model_version=artifact.model_version,
            dataset_version=dataset.dataset_version,
        )
        return {
            "dataset": dataset,
            "split": split,
            "model": artifact,
            "evaluation": evaluation,
        }
