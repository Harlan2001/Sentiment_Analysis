"""Deterministically extract inline chart payloads from Agent tool results.

All numeric series come strictly from backend tool responses, never from LLM text.
"""

from __future__ import annotations

from typing import Any, Iterable

ChatChart = dict[str, Any]
MAX_CHARTS_PER_MESSAGE = 3


def _unwrap_data(result: Any) -> Any:
    if isinstance(result, dict) and "data" in result and isinstance(result["data"], (dict, list)):
        return result["data"]
    return result


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return None


def _build_chart(
    *,
    chart_id: str,
    title: str,
    asset: str,
    unit: str,
    source: str,
    x_labels: list[str],
    series: list[dict[str, Any]],
) -> ChatChart | None:
    if len(x_labels) < 2 or not series:
        return None
    clean_series = []
    for item in series:
        vals = item.get("values") or []
        if len(vals) != len(x_labels):
            continue
        if not any(v is not None for v in vals):
            continue
        clean_series.append({"name": str(item.get("name") or title), "values": vals})
    if not clean_series:
        return None

    date_range = f"{x_labels[0]} ~ {x_labels[-1]}"
    unit_suffix = f" ({unit})" if unit else ""
    columns = ["日期", *[f"{s['name']}{unit_suffix}" for s in clean_series]]
    rows = []
    for idx, label in enumerate(x_labels):
        rows.append([label, *[s["values"][idx] for s in clean_series]])

    return {
        "id": chart_id,
        "title": title,
        "asset": asset,
        "unit": unit,
        "source": source,
        "date_range": date_range,
        "x_labels": x_labels,
        "series": clean_series,
        "table": {"columns": columns, "rows": rows},
    }


def extract_chat_charts(tool_name: str, result: Any) -> list[ChatChart]:
    """Extract up to MAX_CHARTS_PER_MESSAGE deterministic charts from a tool result."""
    payload = _unwrap_data(result)
    if not isinstance(payload, dict):
        return []

    charts: list[ChatChart] = []

    # 1. News yield window: { period, yield_series / series: [{date, value}] }
    yield_series = payload.get("yield_series") or payload.get("series")
    if isinstance(yield_series, list) and len(yield_series) >= 2 and isinstance(yield_series[0], dict):
        first = yield_series[0]
        if "date" in first and "value" in first:
            x_labels = [str(row.get("date") or "") for row in yield_series]
            values = [_as_float(row.get("value")) for row in yield_series]
            period = str(payload.get("period") or "10Y")
            chart = _build_chart(
                chart_id=f"chart:{tool_name}:yield:{period}",
                title=f"中国国债 {period} 收益率走势",
                asset="中国国债",
                unit="%",
                source="中债国债收益率",
                x_labels=x_labels,
                series=[{"name": f"{period}收益率", "values": values}],
            )
            if chart:
                charts.append(chart)
        elif "date" in first and "spread_bp" in first:
            x_labels = [str(row.get("date") or "") for row in yield_series]
            values = [_as_float(row.get("spread_bp")) for row in yield_series]
            is_ust = "us" in first or "treasury" in tool_name
            title = "中美利差走势" if is_ust else "信用利差走势"
            asset = "美债" if is_ust else "信用债"
            source = "中美利差（中债/美债）" if is_ust else "整体信用利差曲线"
            chart = _build_chart(
                chart_id=f"chart:{tool_name}:spread",
                title=title,
                asset=asset,
                unit="bp",
                source=source,
                x_labels=x_labels,
                series=[{"name": "利差", "values": values}],
            )
            if chart:
                charts.append(chart)
        elif "date" in first and "ratio" in first:
            x_labels = [str(row.get("date") or "") for row in yield_series]
            values = [_as_float(row.get("ratio")) for row in yield_series]
            variety = str(payload.get("variety") or "国债期货")
            chart = _build_chart(
                chart_id=f"chart:{tool_name}:futures:{variety}",
                title=f"{variety} 会员持仓多空比走势",
                asset="国债期货",
                unit="",
                source="中金所会员持仓",
                x_labels=x_labels,
                series=[{"name": "多空比", "values": values}],
            )
            if chart:
                charts.append(chart)

    # 2. Discover market panel yields: { yields: { items: [{ period, label, sparkline: {dates, values} }] } }
    yields_block = payload.get("yields")
    if isinstance(yields_block, dict) and isinstance(yields_block.get("items"), list):
        preferred = None
        for item in yields_block["items"]:
            if isinstance(item, dict) and item.get("period") == "10Y":
                preferred = item
                break
        if preferred is None and yields_block["items"]:
            preferred = yields_block["items"][0]
        if isinstance(preferred, dict) and isinstance(preferred.get("sparkline"), dict):
            spark = preferred["sparkline"]
            dates = [str(d) for d in (spark.get("dates") or [])]
            vals = [_as_float(v) for v in (spark.get("values") or [])]
            period = str(preferred.get("period") or "10Y")
            chart = _build_chart(
                chart_id=f"chart:{tool_name}:panel:{period}",
                title=f"中国国债 {period} 收益率走势",
                asset="中国国债",
                unit="%",
                source="中债国债收益率",
                x_labels=dates,
                series=[{"name": f"{period}收益率", "values": vals}],
            )
            if chart:
                charts.append(chart)

    # 3. Macro data series: { series: { code: [{date, value}] } } or { items: [{zbcode, name, data: [...]}] }
    macro_items = payload.get("items") or payload.get("indicators")
    if isinstance(macro_items, list) and "macro" in tool_name:
        for item in macro_items[:2]:
            if not isinstance(item, dict):
                continue
            pts = item.get("data") or item.get("points") or item.get("series")
            if not isinstance(pts, list) or len(pts) < 2:
                continue
            x_labels = [str(p.get("date") or p.get("period") or "") for p in pts if isinstance(p, dict)]
            vals = [_as_float(p.get("value")) for p in pts if isinstance(p, dict)]
            name = str(item.get("name") or item.get("zbcode") or "宏观指标")
            unit = str(item.get("unit") or "")
            chart = _build_chart(
                chart_id=f"chart:{tool_name}:{item.get('zbcode') or name}",
                title=f"{name} 历史走势",
                asset="宏观经济",
                unit=unit,
                source="国家统计局 / 宏观数据库",
                x_labels=x_labels,
                series=[{"name": name, "values": vals}],
            )
            if chart:
                charts.append(chart)

    return charts[:MAX_CHARTS_PER_MESSAGE]


def merge_chat_charts(
    current: Iterable[ChatChart],
    incoming: Iterable[ChatChart],
) -> list[ChatChart]:
    merged: list[ChatChart] = []
    seen: set[str] = set()
    for item in [*current, *incoming]:
        cid = str(item.get("id") or "")
        if not cid or cid in seen:
            continue
        seen.add(cid)
        merged.append(dict(item))
        if len(merged) >= MAX_CHARTS_PER_MESSAGE:
            break
    return merged
