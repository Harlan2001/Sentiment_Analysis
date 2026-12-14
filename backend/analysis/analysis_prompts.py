"""新闻分析三阶段 Prompt 模板。"""

from __future__ import annotations

import json
from typing import Any

CHAIN_PROMPT_VERSION = "bond_analysis_chain_v2"
ANALYSIS_PROCESS_VERSION = "news_analysis_chain_v2"

EVENT_STAGE = "event_extraction"
FACTOR_STAGE = "factor_linking"
DECISION_STAGE = "decision"

STAGE_TITLES = {
    EVENT_STAGE: "事件识别",
    FACTOR_STAGE: "因子匹配与传导",
    DECISION_STAGE: "方向与冲突汇总",
}

_DIRECTION_RULE = """方向口径（中国国债）：
- positive：债券利多 / 收益率下行
- negative：债券利空 / 收益率上行
- neutral：影响中性或证据不足
证据边界：若新闻只有境外经济数据、境外央行或境外市场事件，没有中国货币政策、
中国宏观数据、中国债市行情或跨境资金证据，不得把可能的外溢路径写成中国国债的
已识别方向；因子方向和最终 direction 必须为 neutral，并明确说明证据不足。
禁止提供投资建议。"""


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


def build_event_extraction_prompt(title: str, content: str, publish_date: Any) -> str:
    return f"""【阶段1：事件抽取】
你是中国宏观与债券市场分析专家。本阶段只做新闻事实与传导变量识别，不判断债券涨跌，不选择因子。

【当前新闻】
标题：{title}
内容：{content}
发布日期：{publish_date}

【任务】
1. 提取新闻中真实出现的具体触发点，并给出对应的原文证据；不得编造新闻之外的事实。
2. 列出可能影响债券市场的经济变量，例如流动性、通胀预期、货币政策、风险偏好、财政供给等。
3. 列出信息缺口和不确定性；若新闻缺少可用于传导分析的实质信息，将 insufficient_information 设为 true。
4. summary 用 1-3 句话概括事件；triggers 最多 20 项，没有明确触发点时可为空。

【输出要求】
仅输出一个有效 JSON 对象，不要 Markdown 代码围栏或解释文字。结构如下：
{{
  "summary": "",
  "triggers": [{{"event": "", "evidence": ""}}],
  "economic_variables": [""],
  "uncertainties": [""],
  "insufficient_information": false
}}
"""


def build_factor_linking_prompt(
    title: str,
    content: str,
    publish_date: Any,
    event_result: dict,
    factor_prompt_text: str,
) -> str:
    return f"""【阶段2：因子匹配与传导】
你是中国宏观与债券市场分析专家。请基于新闻原文和阶段1的事实抽取，选择最相关的因子并解释传导机制。

{_DIRECTION_RULE}

【当前新闻】
标题：{title}
内容：{content}
发布日期：{publish_date}

【阶段1结果】
{_json(event_result)}

【因子复用规则】
1. 必须优先从下方预定义因子列表选择 code，禁止创建同义因子。
2. 仅当现有因子无法表达该事件的“经济传导机制”、该机制未来可复用且不是一次性描述时，才允许创建新因子。
3. 禁止创建具体政策名称、具体国家+单次事件、单次新闻标签式因子。
4. 每条 factor 的 logic_impact 必须显式包含：触发事件、中间变量、利率方向；可包含多个触发事件或中间变量。
5. 只保留与本新闻有直接传导关系的因子，通常不超过 8 个，最多 30 个；没有合适因子时返回空列表。

【字段规范】
- code：语义化大写英文缩写，禁止 NEW_FACTOR_* 格式。
- name：中文名称。
- category：POLICY / MACRO / LIQUIDITY / RISK / SENTIMENT / INDUSTRY。
- type：quantitative / conceptual。
- direction：positive / negative / neutral，指该因子对中国国债的方向。
- is_new_discovery：是否为新发现候选因子。

【预定义因子列表】
{factor_prompt_text}

【输出要求】
仅输出有效 JSON，不要代码围栏或解释文字：
{{
  "factors": [{{
    "code": "",
    "name": "",
    "category": "MACRO",
    "type": "quantitative",
    "direction": "positive",
    "logic_impact": "触发事件 → 中间变量 → 利率方向",
    "is_new_discovery": false
  }}]
}}
"""


def build_decision_prompt(
    title: str,
    publish_date: Any,
    event_result: dict,
    factor_result: dict,
) -> str:
    return f"""【阶段3：方向与冲突汇总】
你是中国宏观与债券市场分析专家。请根据阶段1的事实和阶段2的因子传导，形成这条新闻对中国国债的最终判断。

{_DIRECTION_RULE}

【当前新闻】
标题：{title}
发布日期：{publish_date}

【阶段1结果】
{_json(event_result)}

【阶段2结果】
{_json(factor_result)}

【任务】
1. direction 表示主导逻辑下的最终债券方向；信息不足时为 neutral。
2. horizon：短期（事件驱动，1周-1月）/ 中期（政策或周期，1-6月）/ 长期（结构性，6月以上）。
3. reason 是完整逻辑推导链，必须包含：新闻具体触发点、对应经济变量变化、如何传导到利率。
4. dominant_logic 概括主导因素；若多个因子方向冲突，conflicts 逐项说明冲突及哪一条逻辑占主导，并在 reason 中同样说明。
5. 不得把阶段2不存在的因子当作依据，不得提供投资建议。

【输出要求】
仅输出有效 JSON，不要代码围栏或解释文字：
{{
  "direction": "positive|negative|neutral",
  "horizon": "短期|中期|长期",
  "reason": "",
  "dominant_logic": "",
  "conflicts": [""]
}}
"""


def build_repair_prompt(stage: str, violations: str) -> str:
    return f"""上一次【{stage}】输出未通过结构校验。请仅修正下列问题，并重新输出完整、合法的 JSON 对象；不要输出解释或 Markdown 围栏。

校验问题：
{violations}
"""
