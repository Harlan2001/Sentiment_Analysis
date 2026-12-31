"""核对策略使用的行情版本与研究来源，再根据执行证据判定回测资格。"""

from __future__ import annotations

from backend.research.platform_readiness import require_feature
from backend.research.source_binding import SourceBindingError
from backend.strategy.p7_service import assess_backtest


def assess_backtest_from_source(capability, execution_class, evidence, data):
    """核对回测证据与绑定行情的标的、合约和快照版本，再交给执行证据检查。"""
    require_feature("strategy_research", data.context.asset_scope)
    data.require_ready()
    identity = data.context.contract or data.context.instrument_id
    scopes = {
        "china_government_bond": "cn_gov_bond",
        "credit_bond": "credit_bond",
        "china_government_bond_futures": "cn_treasury_futures",
        "us_treasury": "us_treasury",
    }
    if (
        capability.instrument_code != identity
        or evidence.instrument_code != identity
        or scopes[capability.asset_scope] != data.context.asset_scope
    ):
        raise SourceBindingError("回测标的与绑定行情不一致，不得借用连续序列或别名资格")
    if evidence.data_snapshot_version != data.data_version:
        raise SourceBindingError("回测结果引用了其他行情数据版本")
    start, end = evidence.backtest_started_at, evidence.backtest_ended_at
    if (
        start is None
        or end is None
        or start.tzinfo is None
        or end.tzinfo is None
        or start > end
        or end > data.cutoff
        or start < data.market_marks()[0].observed_at
        or end > data.market_marks()[-1].available_at
    ):
        raise SourceBindingError("回测区间超出绑定行情或截止时间")
    if any(
        t.instrument_code != identity or t.filled_at.tzinfo is None or t.filled_at > data.cutoff
        for t in evidence.transactions
    ):
        raise SourceBindingError("成交记录标的或截止时间与绑定行情不一致")
    return assess_backtest(capability, execution_class, evidence)
