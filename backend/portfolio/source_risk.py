"""将风险计算绑定到指定的行情版本，单独核对风险参数所需的证据。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from backend.portfolio.p6_contracts import AssetScope
from backend.portfolio.p6_risk import calculate_portfolio_risk
from backend.research.event_study import dataset_hash
from backend.research.platform_readiness import require_feature
from backend.research.source_binding import SourceBindingError

SCOPES = {
    AssetScope.CHINA_GOVERNMENT_BOND: "cn_gov_bond",
    AssetScope.CREDIT_BOND: "credit_bond",
    AssetScope.CHINA_GOVERNMENT_BOND_FUTURES: "cn_treasury_futures",
    AssetScope.US_TREASURY: "us_treasury",
}


def calculate_risk_from_sources(contract, parameters, bindings, *, valuation_as_of):
    """将持仓估值时点与行情版本逐一对齐，核验参数来源后再计算组合风险。"""
    if (
        valuation_as_of.tzinfo is None
        or any(p.id is None for p in contract.positions)
        or contract.portfolio.as_of.tzinfo is None
        or contract.portfolio.as_of > valuation_as_of
    ):
        raise SourceBindingError("持仓时点或估值截止时间无效")
    positions = {str(p.id): p for p in contract.positions}
    if len(positions) != len(contract.positions) or set(bindings) != set(positions):
        raise SourceBindingError("每个持仓必须恰好绑定一个行情版本")
    for key, data in bindings.items():
        position = positions[key]
        scope = SCOPES[position.asset_scope]
        require_feature("portfolio_research", scope)
        data.require_ready()
        ctx = data.context
        instrument = ctx.contract if ctx.requires_contract else ctx.instrument_id
        if (
            scope != ctx.asset_scope
            or position.instrument_id != instrument
            or valuation_as_of != data.cutoff
        ):
            raise SourceBindingError("持仓资产、具体标的或估值截止点与行情版本不一致")
    for parameter in parameters:
        data = bindings.get(str(parameter.position_id))
        if data is None:
            raise SourceBindingError("风险参数引用了其他持仓")
        point = data.points()[-1]
        provenance = parameter.provenance
        if (
            parameter.metadata.get("market_data_version") != data.data_version
            or provenance is None
            or provenance.source != point.source
            or provenance.source_version != point.source_version
            or provenance.observed_at != datetime.fromisoformat(point.observed_at)
            or provenance.available_at != point.available_at
            or provenance.retrieved_at != point.retrieved_at
        ):
            raise SourceBindingError("风险参数的行情来源、版本或时点与绑定数据不一致")
        if data.context.requires_contract and parameter.contract_price != Decimal(str(point.value)):
            raise SourceBindingError("期货风险参数价格与绑定合约价格不一致")
    # 不传入verified_receipts/allow_test_parameters；原服务端凭证门槛保持默认。
    response = calculate_portfolio_risk(contract, parameters, valuation_as_of=valuation_as_of)
    response.parameter_digest = dataset_hash(
        {
            "risk_parameter_digest": response.parameter_digest,
            "market_data_versions": {
                key: data.data_version for key, data in sorted(bindings.items())
            },
        }
    )
    for item in response.results:
        item.assumptions.append(
            "market_data_version:" + bindings[str(item.position_id)].data_version
        )
    return response
