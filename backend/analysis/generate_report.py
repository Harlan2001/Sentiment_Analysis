"""按发布日期汇总新闻分析和收益率走势，生成并保存债券预测报告。"""

import argparse
import json
import logging
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from backend.analysis.forecast_contract import attach_forecast_context
from backend.common.database import DatabaseConfig, get_db_connection, init_database
from backend.common.db_analysis import AnalysisQueries
from backend.common.db_news import NewsQueries
from backend.common.db_yield import get_yield_data_and_market_summary
from backend.common.llm_call import get_llm_client
from backend.common.llm_json import extract_json_string
from backend.common.llm_logger import log_llm_usage
from backend.common.task_logging import add_task_event, finish_task_run, start_task_run
from backend.config.config import (
    MYSQL_CONFIG,
    get_analysis_model_info,
    get_default_analysis_model_name,
)

# 日志配置
logger = logging.getLogger(__name__)

# 常量配置
MODEL_NAME = get_default_analysis_model_name()
MODEL_PROVIDER_MODEL = get_analysis_model_info(MODEL_NAME)["provider_model"]
PROMPT_VERSION = "v2.4"  # v2.4: 明确10Y收益率口径，增加结构化驱动、证据ID与失效条件

# 复用共享缓存客户端（避免每次调用/每个报告日期重建 httpx 连接）
llm_client = get_llm_client()
if llm_client is None:
    raise RuntimeError("LLM 客户端未初始化（缺少 LLM_API_KEY / LLM_BASE_URL）")

# 报告生成时向前回溯的新闻天数（含 report_date 当天）
NEWS_LOOKBACK_DAYS = 3
# 送入 LLM 的最大新闻条数
MAX_NEWS_IN_PROMPT = 20


def _truncate_text(text: str, limit: int) -> str:
    """统一文本截断逻辑，避免重复处理。"""
    if not text:
        return ""
    return f"{text[:limit]}..." if len(text) > limit else text


def construct_enhanced_prompt(
    news_texts: List[Dict[str, Any]],
    yield_data: Dict[str, List[Dict[str, float]]],
    market_summary: Dict[str, Any],
    report_date: str,
    news_start_date: str = "",
    news_end_date: str = "",
) -> str:
    """
    构建增强版大模型提示词，根据数据可用性动态调整报告要求。

    参数:
        news_texts: 新闻分析数据列表。
        yield_data: 收益率数据字典。
        market_summary: 市场摘要统计。
        report_date: 报告日期。

    返回:
        格式化后的提示词文本。
    """
    # 新闻部分 - 包含详细的分析信息，标注每条新闻的日期
    news_date_label = (
        f"{news_start_date} 至 {news_end_date}"
        if news_start_date and news_end_date
        else report_date
    )
    news_section = "\n\n".join(
        [
            f"【新闻{i+1}】[新闻ID:{news.get('id', '未提供')}] [{news.get('pub_date', report_date)}] {news['title']}\n"
            f"方向: {news['direction']}\n"
            f"时间范围: {news['horizon']}\n"
            f"逻辑: {_truncate_text(news['reason'], 200)}\n"
            for i, news in enumerate(news_texts[:MAX_NEWS_IN_PROMPT])
        ]
    )

    # 收益率部分
    yield_section = ""
    for period, points in yield_data.items():
        if points:
            latest = points[-1]
            if len(points) >= 2:
                prev = points[-2]
                change = latest["value"] - prev["value"]
                change_str = f"+{change:.2f}" if change > 0 else f"{change:.2f}"
                yield_section += f"{period}: {latest['value']}% (日变动: {change_str}bp, 日期: {latest['date']})\n"
            else:
                yield_section += (
                    f"{period}: {latest['value']}% (日期: {latest['date']})\n"
                )

    # 市场摘要部分
    summary_section = ""
    for period, data in market_summary.items():
        summary_section += (
            f"{period}国债: 最新{data['latest']}% | 5日变动{data['change']:+.2f}bp | "
            f"趋势: {data['trend']} | 波动率: {data['volatility']:.2f}\n"
        )

    # --- 数据可用性判断 ---
    has_yield_data = bool(yield_section)
    has_market_summary = bool(summary_section)
    has_news = bool(news_section)

    # --- 根据数据可用性生成差异化的报告指令 ---
    if has_market_summary and has_yield_data:
        data_context = (
            "以下提供了近期市场概况、收益率详细数据和新闻事件分析。"
            "请完全基于这些数据生成分析报告——你有足够的素材来完成一份有价值的分析。"
        )
        technical_requirement = """### 2. 技术分析
    基于上方提供的各期限收益率数据，分析：（1）收益率曲线形态——从1年/2年/5年/10年的期限结构判断陡峭化或平坦化趋势；（2）期限利差变化——如10Y-2Y、10Y-1Y的近期走势及其含义；（3）各期限的短期趋势——结合5日变动方向和波动率判断市场情绪。引用具体数据，不用编造支撑阻力位或历史分位数——从数据中你能看到什么就写什么。"""
        factor_requirement = """### 3. 因子分析
    从上方新闻事件中提取对市场有影响的因子信号，按以下维度组织：（1）政策因子——新闻中涉及的货币/财政/监管政策动向，仅引用新闻实际提及的内容；（2）资金与流动性——新闻中涉及的资金面、公开市场操作、回购等信息；（3）外部环境——新闻中涉及的国际市场、汇率、地缘等因素；（4）市场情绪——从新闻方向（看多/看空/中性）和收益率波动中推断的市场风险偏好。对新闻中未涉及的因子维度，简要说明"本期新闻未覆盖该维度"即可。"""
        output_instruction = "分析内容需详尽充实，每个章节用一段完整的文字表述，不要拆分为多个子字段。严禁整段空泛的拒绝性表述（如'无法分析''数据不足无法完成'），数据能支撑什么就分析什么。"
    elif has_news:
        data_context = (
            "⚠️ 注意：本次分析缺少收益率数据和市场摘要（可能为非交易日），"
            "以下仅提供了新闻事件分析数据。请基于新闻事件进行定性分析。"
        )
        technical_requirement = """### 2. 技术分析
    由于缺少实际收益率数据，本节简要说明「因本日为节假日/非交易日，无行情数据，技术分析无法进行」，不得超过3句话。"""
        factor_requirement = """### 3. 因子分析
    基于上方提供的新闻事件，分析其中涉及的宏观、政策、资金面、外部环境因子的潜在影响。仅分析新闻中实际提及的因子，不得自行引入新闻未涉及的因子或数据。"""
        output_instruction = (
            "数据缺失的章节简短诚实说明即可，不要编造填充；有数据的章节可正常展开分析"
        )
    else:
        data_context = (
            "⚠️ 注意：本次分析无市场数据、无收益率数据、无新闻数据，无法进行有效分析。"
        )
        technical_requirement = """### 2. 技术分析
    因无数据，本节填写「无可用数据，分析跳过」。"""
        factor_requirement = """### 3. 因子分析
    因无数据，本节填写「无可用数据，分析跳过」。"""
        output_instruction = (
            "数据缺失的章节简短诚实说明即可，不要编造填充；有数据的章节可正常展开分析"
        )

    prompt = f"""# 中国债券市场预测分析报告生成任务

作为专业的债券市场分析师，请基于以下市场数据，生成一份市场预测报告。

**预测标的固定为中债 10Y 国债到期收益率。** 全文「上涨/下跌」「上行/下行」均指 10Y 国债收益率方向，不是债券价格方向；日/周/月分别对应 T+1/T+5/T+20 个交易日。其他期限仅用于曲线和技术分析。

{data_context}

## 分析日期
{report_date}

## 近期市场概况（近5个交易日）
{summary_section if summary_section else "（无数据 — 可能为非交易日或数据未更新）"}

## 新闻事件详细分析（{news_date_label}，共 {len(news_texts[:MAX_NEWS_IN_PROMPT])} 条）
{news_section if news_section else "（无新闻数据）"}

## 收益率详细数据
{yield_section if yield_section else "（无数据 — 可能为非交易日或数据未更新）"}

---

## 报告内容要求

### 1. 市场概览
基于上述数据综合分析当前市场总体走势、市场情绪、主要驱动因素、关键风险点。{"" if has_market_summary else "如无行情数据，可简要说明市场处于休市状态，聚焦新闻事件中的情绪信号。"}

{technical_requirement}

{factor_requirement}

### 4. 预测结果
对日/周/月三个周期，分别给出 10Y 收益率上涨概率和下跌概率（精确到小数点后2位）、对应方向的条件变动基点数、置信度（0-1）、核心假设条件、观点失效条件，并用一句话说明该周期判断的「分析理由」（基于哪些新闻/期限数据）。{"若无行情数据，所有预测的置信度不得超过0.55，并在假设条件中明确标注「基于非交易日新闻情绪推断，无实际行情数据支撑」。严禁编造任何具体数值。" if not has_yield_data else "基于收益率近期趋势和新闻方向综合判断。置信度应根据数据充分性合理设定：趋势明确的周期可给0.65-0.80，不确定性高的周期控制在0.50-0.60。"}

### 5. 核心驱动与证据
提炼最多4条真正影响10Y收益率判断的驱动，每条包含类型、收益率影响方向、适用周期、理由和证据新闻ID。证据新闻ID只能原样引用上方输入中明确提供的数字ID；没有新闻证据时返回空数组，不得编造ID或根据标题猜测。适用周期只能使用「日」「周」「月」。不能把没有直接关系的所有新闻都列为证据。

### 6. 情景分析
分析基准情景、牛市情景、熊市情景及黑天鹅风险，各含发生概率、情景描述、可观察的触发条件和应对关注。牛市/熊市指债券价格语境时必须明确写出对应10Y收益率方向。不要编造未提供的数据阈值。

### 7. 策略建议
给出利率债策略、信用债策略、久期管理、杠杆和套息策略的综合建议。内容仅作研究参考，不写无条件加仓或自动交易指令，应说明建议成立依赖的条件。

### 8. 风险提示
列出主要风险因素、需关注的关键数据和事件，以及已有数据能够支持的预警条件。

---

## 分析准则（必须遵守）

1. **基于数据，充分分析**：你手中的收益率曲线数据和AI预分析的新闻事件，已经足以完成一份有深度的市场分析报告。请充分挖掘这些数据的价值——从期限利差看市场预期，从波动率看不确定性，从新闻方向看情绪变化，从政策新闻看监管意图。
2. **定量预测引用数据**：预测中的基点变动、概率等定量输出，应基于上方提供的收益率变动趋势推算，不得凭空编造。例如"10Y收益率近5日上行0.02bp，波动率0.01，结合新闻面偏中性的情绪，预计日度波动在±2bp以内"是可接受的推导。
3. **定性判断标注来源**：基于新闻事实的推断，应标注「据[日期]XX新闻推断」；从收益率数据中观察到的结论，引用具体期限和变动值。
4. **禁止编造外部数据**：不得在报告中引入未经提供的具体数值——如"CPI同比1.5%""PMI为49.8""DR007在2.0%"等。如果某个维度本期数据不可得，如实说明即可，但这不影响你用已有数据完成其他维度的分析。

---

**输出要求：**
1. 只输出纯 JSON，不要任何解释、markdown 标记、代码块或说明文字
2. 所有键名必须使用中文
3. {output_instruction}

请严格按照以下 JSON 结构输出：
{{
  "市场概览": "详细的市场综述文本...",
  "技术分析": "详细的技术分析文本...",
  "因子分析": "详细的因子分析文本...",
  "预测结果": {{
    "日": {{"上涨概率": 0.55, "下跌概率": 0.45, "上涨基点": 3.5, "下跌基点": -2.5, "置信度": 0.72, "假设条件": ["假设1", "假设2"], "失效条件": ["可观察的失效条件"], "分析理由": "依据当日XX新闻与近5日10Y走势判断"}},
    "周": {{"上涨概率": 0.60, "下跌概率": 0.40, "上涨基点": 8.2, "下跌基点": -5.8, "置信度": 0.68, "假设条件": ["假设1", "假设2"], "失效条件": ["可观察的失效条件"], "分析理由": "依据本周XX驱动因素判断"}},
    "月": {{"上涨概率": 0.65, "下跌概率": 0.35, "上涨基点": 15.5, "下跌基点": -10.2, "置信度": 0.62, "假设条件": ["假设1", "假设2"], "失效条件": ["可观察的失效条件"], "分析理由": "依据本月资金面与政策预期判断"}}
  }},
  "核心驱动": [
    {{"类型": "资金面", "方向": "下行", "适用周期": ["日", "周"], "理由": "驱动收益率判断的具体逻辑", "证据新闻ID": []}}
  ],
  "情景分析": {{
    "基准": {{"概率": 0.50, "描述": "基准情景描述", "触发条件": "可观察的触发条件", "应对关注": "需要跟踪的市场变化"}},
    "牛市": {{"概率": 0.25, "描述": "债券牛市及对应10Y收益率方向", "触发条件": "可观察的触发条件", "应对关注": "需要跟踪的市场变化"}},
    "熊市": {{"概率": 0.20, "描述": "债券熊市及对应10Y收益率方向", "触发条件": "可观察的触发条件", "应对关注": "需要跟踪的市场变化"}},
    "黑天鹅": {{"概率": 0.05, "描述": "黑天鹅风险描述", "触发条件": "可观察的触发条件", "应对关注": "需要跟踪的市场变化"}}
  }},
  "策略建议": "详细的策略建议文本...",
  "风险提示": "详细的风险提示文本...",
  "报告摘要": "本报告核心结论摘要...",
  "生成时间": "{report_date}"
}}"""
    return prompt.strip()


def call_llm(prompt: str) -> str:
    """请求模型生成预测报告，记录调用用量并返回原始 JSON 文本。"""
    t0 = time.time()
    try:
        call_params = dict(
            model=MODEL_PROVIDER_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "你是专业的中国债券市场分析师，擅长从收益率曲线和新闻事件中挖掘市场信号。你的分析原则：充分使用已提供的数据（收益率序列+新闻分析）完成深度分析；从数据中推导结论，不编造外部数据；当某维度缺少数据时如实标注但不影响其他维度的正常展开；绝不整体拒绝分析任务。",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=1.0,
            max_tokens=4000,
        )
        if MODEL_PROVIDER_MODEL.lower().startswith("deepseek"):
            call_params["response_format"] = {"type": "json_object"}
            call_params["extra_body"] = {"enable_thinking": False}
        response = llm_client.chat.completions.create(**call_params)

        latency_ms = int((time.time() - t0) * 1000)
        choice = response.choices[0]
        if choice.finish_reason == "length":
            logger.warning(
                "大模型返回被截断（finish_reason=length），max_tokens 可能不足"
            )

        content = choice.message.content or ""

        # 记录 Token 消耗
        if response.usage:
            log_llm_usage(
                call_source="analysis",
                model_name=MODEL_NAME,
                provider_model=MODEL_PROVIDER_MODEL,
                response=response,
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
                total_tokens=response.usage.total_tokens,
                success=True,
                latency_ms=latency_ms,
            )

        return extract_json_string(content)

    except Exception as e:
        latency_ms = int((time.time() - t0) * 1000)
        logger.error("大模型调用失败: %s", e)
        log_llm_usage(
            call_source="analysis",
            model_name=MODEL_NAME,
            provider_model=MODEL_PROVIDER_MODEL,
            success=False,
            error_message=str(e),
            error=e,
            latency_ms=latency_ms,
        )
        return ""


def save_enhanced_forecast(
    report_date: str,
    model_name: str,
    prompt_version: str,
    forecast_data: Dict,
    *,
    test_only: bool = False,
) -> bool:
    """
    将增强预测结果保存到数据库。

    参数:
        report_date: 基于 news.pub_time 的报告日期。
        model_name: 模型名称。
        prompt_version: 提示词版本。
        forecast_data: 完整预测结果字典。

    返回:
        保存成功返回 True。
    """
    with get_db_connection() as conn:
        try:
            cur = conn.cursor()

            forecast_type = "full_report_test" if test_only else "full_report"
            # 测试报告使用独立类型，禁止覆盖正式 full_report。
            cur.execute(
                """
                SELECT id FROM forecast_report
                WHERE trade_date = %s AND forecast_type = %s
            """,
                (report_date, forecast_type),
            )

            if cur.fetchone():
                logger.info("%s 的完整报告已存在，执行更新", report_date)
                # 更新已有记录
                cur.execute(
                    """
                    UPDATE forecast_report
                    SET prediction = %s, model_name = %s, prompt_version = %s, updated_at = NOW()
                    WHERE trade_date = %s AND forecast_type = %s
                """,
                    (
                        json.dumps(forecast_data, ensure_ascii=False),
                        model_name,
                        prompt_version,
                        report_date,
                        forecast_type,
                    ),
                )
            else:
                # 插入新记录 - 保存完整报告
                cur.execute(
                    """
                    INSERT INTO forecast_report
                    (trade_date, model_name, prompt_version, forecast_type, prediction, created_at)
                    VALUES (%s, %s, %s, %s, %s, NOW())
                """,
                    (
                        report_date,
                        model_name,
                        prompt_version,
                        forecast_type,
                        json.dumps(forecast_data, ensure_ascii=False),
                    ),
                )

            conn.commit()
            logger.info("%s 的增强预测报告保存成功", report_date)
            return True

        except Exception as e:
            logger.error("保存预测报告失败: %s", e)
            return False


def generate_for_news_date(report_date: str, *, test_only: bool = False) -> bool:
    """按新闻发布日期生成并保存单日预测报告。

    新闻范围向前回溯 NEWS_LOOKBACK_DAYS 天，避免单天新闻量过少或质量过低。
    """
    logger.info("开始生成 %s 的报告（新闻回溯 %d 天）", report_date, NEWS_LOOKBACK_DAYS)

    # 计算新闻查询范围
    end_dt = datetime.strptime(report_date, "%Y-%m-%d")
    start_dt = end_dt - timedelta(days=NEWS_LOOKBACK_DAYS)
    news_start_date = start_dt.strftime("%Y-%m-%d")
    news_end_date = report_date

    # 获取多日新闻与分析数据（自动去重，取最高优先级模型）
    news_data = AnalysisQueries.get_news_analysis_by_date_range(
        start_date=news_start_date,
        end_date=news_end_date,
        limit=MAX_NEWS_IN_PROMPT,
    )
    if not news_data:
        logger.warning(
            "%s（范围 %s~%s）无新闻数据，跳过",
            report_date,
            news_start_date,
            news_end_date,
        )
        return False

    logger.info(
        "%s 获取到 %d 条新闻（%s~%s）",
        report_date,
        len(news_data),
        news_start_date,
        news_end_date,
    )

    yield_bundle = get_yield_data_and_market_summary(
        end_date=report_date,
        lookback_days=30,
        summary_days=5,
    )
    yield_data = yield_bundle.get("yield_data", {})
    market_summary = yield_bundle.get("market_summary", {})

    # 构造提示词
    prompt = construct_enhanced_prompt(
        news_data,
        yield_data,
        market_summary,
        report_date,
        news_start_date=news_start_date,
        news_end_date=news_end_date,
    )

    # 调用大模型
    response = call_llm(prompt)
    if not response:
        logger.error("%s 的大模型返回为空", report_date)
        return False

    try:
        forecast_data = json.loads(response)
    except json.JSONDecodeError as e:
        logger.error(f"{report_date} JSON 解析失败: {str(e)}")
        logger.error(f"{report_date} 模型最终返回内容: {response}")  # 必加，方便调试
        return False

    if not isinstance(forecast_data, dict):
        logger.error("%s 的大模型返回校验失败（期望 JSON 对象）", report_date)
        logger.error("%s 模型最终返回内容: %s", report_date, response)  # 必加，方便调试
        return False

    attach_forecast_context(forecast_data, news_data, yield_data)
    forecast_data.setdefault("生成时间", datetime.now().strftime("%Y-%m-%d"))
    if test_only:
        forecast_data["test_only"] = True

    # 保存报告
    success = save_enhanced_forecast(
        report_date,
        MODEL_NAME,
        PROMPT_VERSION,
        forecast_data,
        test_only=test_only,
    )

    if success:
        logger.info("%s 的增强预测报告已保存", report_date)
    else:
        logger.error("%s 的增强预测报告保存失败", report_date)

    return success


def _parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="按新闻发布日期生成预测报告")
    parser.add_argument(
        "--start-date",
        help="起始日期，格式 YYYY-MM-DD（闭区间）",
    )
    parser.add_argument(
        "--end-date",
        help="结束日期，格式 YYYY-MM-DD（闭区间）",
    )
    parser.add_argument(
        "--test-only",
        action="store_true",
        help="将结果隔离保存为 full_report_test，不覆盖正式 full_report",
    )
    return parser.parse_args()


def _validate_date_str(date_str: Optional[str], field_name: str) -> None:
    """校验日期参数格式。"""
    if not date_str:
        return
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"{field_name} 格式错误，应为 YYYY-MM-DD: {date_str}") from exc


def main() -> None:
    """按有新闻的日期逐日生成报告，为每个日期记录结果并汇总任务状态。"""
    args = _parse_args()
    _validate_date_str(args.start_date, "start-date")
    _validate_date_str(args.end_date, "end-date")
    if args.start_date and args.end_date and args.start_date > args.end_date:
        raise ValueError("start-date 不能晚于 end-date")

    db_config = DatabaseConfig(**MYSQL_CONFIG)
    init_database(db_config)
    logger.info("数据库初始化成功")

    news_dates = NewsQueries.get_news_pub_dates_in_range(
        args.start_date, args.end_date
    )

    task_payload = {
        "date_source": "news.pub_time",
        "news_dates": news_dates,
        "start_date": args.start_date,
        "end_date": args.end_date,
    }

    with get_db_connection() as task_conn:
        task_run_id = start_task_run(
            task_conn,
            task_name="generate_forecast_report",
            task_type="news_pub_time",
            payload=task_payload,
        )
        task_conn.commit()

        try:
            if not news_dates:
                logger.error("未找到新闻发布日期")
                finish_task_run(
                    task_conn,
                    task_run_id,
                    status="failed",
                    error_message="未找到新闻发布日期",
                )
                task_conn.commit()
                return

            logger.info("开始基于 %d 个新闻日期生成报告", len(news_dates))

            success_count = 0
            for report_date in news_dates:
                ok = generate_for_news_date(report_date, test_only=args.test_only)
                add_task_event(
                    task_conn,
                    task_run_id=task_run_id,
                    event_type="news_date_generated",
                    news_id=None,
                    status="success" if ok else "failed",
                    message=f"generate report for {report_date}",
                    payload={"report_date": report_date, "success": ok},
                )
                task_conn.commit()
                if ok:
                    success_count += 1

            logger.info(
                "新闻日期报告生成完成: 成功=%d, 失败=%d",
                success_count,
                len(news_dates) - success_count,
            )
            finish_task_run(
                task_conn,
                task_run_id,
                status=(
                    "completed"
                    if success_count == len(news_dates)
                    else "completed_with_errors"
                ),
                total_count=len(news_dates),
                processed_count=success_count,
                result={"news_dates": news_dates},
            )
            task_conn.commit()
        except Exception as e:
            logger.exception("报告生成流程失败")
            finish_task_run(
                task_conn,
                task_run_id,
                status="failed",
                error_message=str(e),
            error=e,
            )
            task_conn.commit()


if __name__ == "__main__":
    from backend.common.logging_config import setup_logging

    setup_logging()
    main()
