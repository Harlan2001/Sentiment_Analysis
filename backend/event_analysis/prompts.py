"""P2 公共事件规范化与四资产独立影响提示词。"""

from __future__ import annotations

from typing import Any

PROMPT_BATCH_VERSION = "event-impact-v1"
NORMALIZE_PROMPT_VERSION = "event-normalize-v1"
ASSET_PROMPT_VERSIONS = {
    "cgb": "cgb-impact-v1",
    "credit": "credit-impact-v1",
    "futures": "futures-impact-v1",
    "ust": "ust-impact-v1",
}

COMMON_RULES = """
你是固定收益事件研究分析器。只能使用给定证据和截至时间内可获得的信息。
严格区分事实、观点、预测、市场预期、已确认的未来安排；不得虚构行情、数值、引文或来源。
证据不足时必须输出 insufficient_evidence；没有影响记录不等于中性。
每条结论必须引用 evidence_id，并给出传导路径、失效条件、期限、强度与置信度。
只返回一个 JSON 对象，不要 Markdown。
""".strip()


def normalization_messages(news: dict[str, Any], evidence_id: int) -> list[dict[str, str]]:
    content = (news.get("content") or "")[:16000]
    return [
        {"role": "system", "content": COMMON_RULES},
        {
            "role": "user",
            "content": f"""把下面证据规范化为一个公共事件。重复报道应形成同一 canonical_title；实质性新进展保留为事件族中的新事件。
输出字段：canonical_title,event_type,fact_state,summary,event_time(ISO或null),event_time_precision,family_title,is_material_update。
fact_state 只能是 fact/opinion/prediction/market_expectation/confirmed_arrangement。
证据ID：E{evidence_id}
标题：{news.get('title') or ''}
发布时间：{news.get('pub_time') or ''}
来源：{news.get('source') or ''}
正文：{content}""",
        },
    ]


_ASSET_RULES = {
    "cgb": """独立分析中国国债收益率。target_metric 固定 yield；instrument_id 使用 2Y/5Y/10Y/30Y 或 ALL。收益率下行=bullish，上行=bearish。""",
    "credit": """独立分析信用债，target_metric 优先 credit_spread。必须在 decomposition 中分别说明 risk_free_rate、credit_spread、credit_risk、liquidity、supply_demand。信用利差上行=bearish，下行=bullish；不得仅因总收益率下行推断信用改善。""",
    "futures": """独立分析中国国债期货价格，target_metric 固定 futures_price，instrument_id 只能是 TS/TF/T/TL/ALL。中国国债收益率下行对应期货价格上涨，收益率上行对应期货价格下跌。会员持仓只是持仓结构证据，不得当成价格收益或伪造 OHLC。""",
    "ust": """独立分析美债收益率，target_metric 固定 yield，并分别考虑 2Y、10Y、30Y；可返回多个 impacts。考虑美联储、通胀、就业、增长、供给/拍卖和避险，不得照搬中国债市结论。收益率下行=bullish，上行=bearish。""",
}


def asset_messages(
    asset_scope: str,
    event: dict[str, Any],
    evidence: dict[str, Any],
    *,
    data_cutoff: str,
) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": f"{COMMON_RULES}\n{_ASSET_RULES[asset_scope]}"},
        {
            "role": "user",
            "content": f"""事件：{event}
证据：E{evidence['id']} | {evidence.get('title')} | {evidence.get('excerpt')}
数据截止：{data_cutoff}
输出 {{"impacts": [...]}}。每项字段：instrument_id,target_metric,target_direction(up/down/flat或null),market_effect(bullish/bearish/neutral或null),analysis_state,horizon,strength,confidence,reason,transmission_path,decomposition,invalidations,evidence_refs。
analysis_state 只能是 not_analyzed/no_significant_impact/insufficient_evidence/impact_identified/analysis_failed。无显著影响用 flat/neutral；其余无结论状态的方向必须为 null。""",
        },
    ]
