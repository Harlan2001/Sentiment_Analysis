"""P5绑定源的资格预检；保留已发布P4凭证、样本和时间切分门槛。"""

from backend.repositories.forecast_admission_repository import ForecastAdmissionRepository
from backend.research.forecast.registry import ForecastCapabilityRegistry
from backend.research.platform_readiness import require_feature
from backend.research.source_studies import SourceEventStudyRepository


class SourceForecastAdmissionRepository(ForecastAdmissionRepository, SourceEventStudyRepository):
    def __init__(self, data, target_key):
        SourceEventStudyRepository.__init__(self, data)
        self.target_key = target_key

    def targets(self):
        target = ForecastCapabilityRegistry().resolve(self.target_key)
        self.data.assert_identity(
            target.asset_scope, target.instrument_id, target.target_metric, self.data.cutoff
        )
        return [target]

    def run(self, plan, *, execute=False):
        require_feature("forecast_research", self.data.context.asset_scope)
        self.targets()  # 目标不一致时先拒绝，不能读取其他资产的凭证。
        result = super().run(plan, execute=execute)
        return {"source_binding": self.data.header(), "admission": result}
