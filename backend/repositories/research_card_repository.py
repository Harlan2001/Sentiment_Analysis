"""工作台研究卡与归档报告持久化仓储。"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.repositories.base import BaseRepository, serialize_row
from backend.repositories.workbench_repository import WorkbenchNotFoundError

ASSET_LABELS: dict[str, str] = {
    "cn_gov_bond": "中国国债",
    "credit_bond": "信用债",
    "treasury_futures": "国债期货",
    "us_treasury": "美债",
    "all": "跨资产 / 债市综合",
}


def build_research_card_report(
    *,
    title: str,
    asset_label: str,
    date_range: str | None,
    conclusion_markdown: str,
    citations: list[dict[str, Any]],
    charts: list[dict[str, Any]],
    created_at_iso: str,
    owner_username: str | None = None,
) -> str:
    """生成可归档至文件库、可下载复查的标准 Markdown 研究报告。"""
    lines = [
        f"# {title}",
        "",
        f"- **适用资产**：{asset_label}",
        f"- **观察区间**：{date_range or '未限定'}",
        f"- **生成时间**：{created_at_iso}",
    ]
    if owner_username:
        lines.append(f"- **归档账号**：{owner_username}")
    lines.extend([
        "",
        "## 研究结论",
        "",
        conclusion_markdown.strip(),
    ])

    if charts:
        lines.extend(["", "## 关联数据图表", ""])
        for chart in charts:
            c_title = chart.get("title") or "走势图"
            c_range = chart.get("date_range") or ""
            c_source = chart.get("source") or ""
            c_unit = chart.get("unit") or ""
            lines.append(f"- **{c_title}**（{c_range}，单位：{c_unit or '无'}，来源：{c_source or '库内数据'}）")

    if citations:
        lines.extend(["", "## 证据与引用来源", ""])
        lines.append("| 编号 | 来源类型 | 标题 | 发布方 | 时间 | 定位/链接 |")
        lines.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
        for idx, item in enumerate(citations, start=1):
            source_type = "网页" if item.get("source_type") == "web" else "库内新闻"
            c_title = str(item.get("title") or "").replace("|", "\\|")
            publisher = str(item.get("publisher") or item.get("source") or "—").replace("|", "\\|")
            pub_time = str(item.get("published_at") or item.get("publish_time") or "—")
            if item.get("source_type") == "web":
                loc = str(item.get("url") or "—")
            else:
                loc = f"新闻ID：{item.get('news_id')}" if item.get("news_id") else "—"
            lines.append(f"| [{idx}] | {source_type} | {c_title} | {publisher} | {pub_time} | {loc} |")

    attribution = f"导出账号：{owner_username} · " if owner_username else ""
    lines.extend([
        "",
        "---",
        f"*{attribution}生成时间：{created_at_iso}*",
        "*免责与版权声明：本报告由 BondSense 投研工作台基于公开信息与 AI 辅助生成，仅供机构/专业内部投研复查与参考，不构成任何投资建议、收益承诺或交易指令。请核对原始数据与出处，未经授权禁止对外传播或二次分发。*",
        "",
    ])
    return "\n".join(lines)


class ResearchCardRepository(BaseRepository):
    """研究卡 CRUD（按 owner_username 严格隔离）。"""

    def create_card(
        self,
        username: str,
        *,
        title: str,
        conclusion_markdown: str,
        asset_key: str | None = None,
        asset_label: str | None = None,
        date_range: str | None = None,
        conversation_id: str | None = None,
        message_id: str | None = None,
        citations: list[dict[str, Any]] | None = None,
        charts: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """保存对话研究卡并关联来源消息及文件库归档，保持记录归属一致。"""
        card_id = str(uuid.uuid4())
        resolved_asset_key = (asset_key or "all").strip()[:64]
        resolved_asset_label = (asset_label or ASSET_LABELS.get(resolved_asset_key) or "债市综合").strip()[:80]
        clean_title = title.strip()[:200]
        clean_date_range = date_range.strip()[:80] if date_range else None
        clean_citations = citations or []
        clean_charts = charts or []
        now_iso = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        report_md = build_research_card_report(
            title=clean_title,
            asset_label=resolved_asset_label,
            date_range=clean_date_range,
            conclusion_markdown=conclusion_markdown,
            citations=clean_citations,
            charts=clean_charts,
            created_at_iso=now_iso,
            owner_username=username,
        )

        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO workbench_research_cards (
                           id, owner_username, conversation_id, message_id,
                           title, asset_key, asset_label, date_range,
                           conclusion_markdown, citations_json, charts_json, report_markdown
                       ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (
                        card_id,
                        username,
                        conversation_id,
                        message_id,
                        clean_title,
                        resolved_asset_key,
                        resolved_asset_label,
                        clean_date_range,
                        conclusion_markdown.strip(),
                        json.dumps(clean_citations, ensure_ascii=False),
                        json.dumps(clean_charts, ensure_ascii=False),
                        report_md,
                    ),
                )
                cursor.execute(
                    "SELECT * FROM workbench_research_cards WHERE id = %s AND owner_username = %s",
                    (card_id, username),
                )
                row = cursor.fetchone()
            conn.commit()
        return self._format_card(row)

    def list_cards(self, username: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT * FROM workbench_research_cards
                        WHERE owner_username = %s
                        ORDER BY created_at DESC, id DESC
                        LIMIT %s""",
                    (username, limit),
                )
                rows = cursor.fetchall()
        return [self._format_card(row) for row in rows]

    def get_card(self, username: str, card_id: str) -> dict[str, Any]:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT * FROM workbench_research_cards
                        WHERE id = %s AND owner_username = %s""",
                    (card_id, username),
                )
                row = cursor.fetchone()
        if not row:
            raise WorkbenchNotFoundError("研究卡不存在或无权访问")
        return self._format_card(row)

    def delete_card(self, username: str, card_id: str) -> dict[str, Any]:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                affected = cursor.execute(
                    """DELETE FROM workbench_research_cards
                        WHERE id = %s AND owner_username = %s""",
                    (card_id, username),
                )
            conn.commit()
        if not affected:
            raise WorkbenchNotFoundError("研究卡不存在或无权访问")
        return {"id": card_id, "deleted": True}

    @staticmethod
    def _format_card(row: dict[str, Any] | None) -> dict[str, Any]:
        item = serialize_row(row) or {}
        if "citations_json" in item:
            item["citations"] = item.pop("citations_json") or []
        else:
            item.setdefault("citations", [])
        if "charts_json" in item:
            item["charts"] = item.pop("charts_json") or []
        else:
            item.setdefault("charts", [])
        item["file_library_id"] = f"research_card:{item.get('id')}"
        return item
