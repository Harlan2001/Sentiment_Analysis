"""将事件和因子研究绑定到同一行情版本，复用已核验的因子证据与样本资格检查。"""

from __future__ import annotations

from backend.repositories.event_study_repository import EventStudyRepository, StudyPlan
from backend.research.platform_readiness import require_feature
from backend.research.profiles import get_asset_profile
from backend.research.source_binding import BoundResearchData, SourceBindingError


class SourceEventStudyRepository(EventStudyRepository):
    def __init__(self, data: BoundResearchData, *, factor_id: int | None = None):
        self.data = data
        self.factor_id = factor_id

    def market_inputs(self, cur, plan, suffix):
        # 仅替换市场输入；signals/审批/服务端身份/当前P2快照核验仍走原inputs。
        expected_key = self.data.chart.history.snapshot_key or self.data.data_version
        if plan.snapshot_key != expected_key or plan.validation_cutoff_at != self.data.cutoff:
            raise SourceBindingError("研究计划引用的来源或截止时间与行情版本不一致")
        return self.data.market_marks(), self.data.data_version

    def inputs(self, conn, plan: StudyPlan, *, lock=False):
        """沿用同一份行情输入核对事件研究资格，指定因子时进一步限定可用的因子证据。"""
        marks, cutoff = self.data.context, self.data.cutoff
        require_feature("event_research", marks.asset_scope)
        if self.factor_id is not None:
            require_feature("factor_research", marks.asset_scope)
        signals, market, receipts, version = super().inputs(conn, plan, lock=lock)
        for signal in signals:
            self.data.assert_identity(
                signal.asset_scope, signal.instrument_id, signal.target_metric, cutoff, domain=True
            )
            if self.factor_id is not None and signal.factor_id != self.factor_id:
                raise SourceBindingError("因子应用不属于所选因子")
        alias = get_asset_profile(marks.asset_scope).short_code
        calendar = plan.calendars.get(alias)
        if calendar is None or calendar.timezone != get_asset_profile(marks.asset_scope).timezone:
            raise SourceBindingError("研究日历资产或时区与行情版本不一致")
        return signals, market, receipts, version

    def run(self, plan: StudyPlan, *, execute=False):
        result = super().run(plan, execute=execute)
        return {"source_binding": self.data.header(), "study": result}
