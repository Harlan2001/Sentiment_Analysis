"""研究卡导出 Markdown 报告合规免责与归属标注单测。"""

from backend.repositories.research_card_repository import build_research_card_report


def test_research_card_report_includes_attribution_and_disclaimer():
    report = build_research_card_report(
        title="10Y 国债走势复盘",
        asset_label="中国国债",
        date_range="2026-12-01 ~ 2026-12-10",
        conclusion_markdown="资金面偏宽松，长端收益率下行。",
        citations=[],
        charts=[],
        created_at_iso="2026-12-10 15:00:00",
        owner_username="analyst_01",
    )
    assert "归档账号" in report
    assert "导出账号：analyst_01" in report
    assert "不构成任何投资建议" in report
    assert "未经授权禁止对外传播或二次分发" in report
