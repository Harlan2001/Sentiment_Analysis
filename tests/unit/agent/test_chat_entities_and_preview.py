"""四资产对话实体识别与附件原文预览接口单元测试。"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.agent.chat_entities import extract_chat_entities
from backend.app import app
from backend.config.config import API_PREFIX
from backend.repositories.workbench_repository import WorkbenchNotFoundError


def test_extract_chat_entities_recognizes_four_assets_without_false_overlap():
    text = (
        "近期10年期美债收益率上行带动中美利差走阔，"
        "同时国债期货TL合约与T主力持仓分歧加大，"
        "10年期信用利差小幅收窄，30年期国债与10Y国债窄幅震荡。"
    )
    entities = extract_chat_entities(text)
    ids = [item["id"] for item in entities]
    assert "us_treasury:10Y" in ids
    assert "treasury_futures:TL" in ids
    assert "treasury_futures:T" in ids
    assert "credit_bond:10Y" in ids
    assert "cn_gov_bond:30Y" in ids
    assert "cn_gov_bond:10Y" in ids


def test_extract_chat_entities_does_not_misclassify_us_treasury_or_futures_as_cn_gov_bond():
    assert [e["asset"] for e in extract_chat_entities("美国国债近期波动较大")] == ["us_treasury"]
    assert [e["asset"] for e in extract_chat_entities("国债期货会员多空比回升")] == ["treasury_futures"]


def test_extract_chat_entities_ignores_unrecognized_single_issuers():
    assert extract_chat_entities("某地方城投债与万科公司债今日成交清淡。") == []


def test_attachment_preview_endpoint_returns_chunks_and_404():
    mock_repo = MagicMock()
    mock_repo.get_attachment_preview.return_value = {
        "id": "att-1",
        "original_filename": "policy.pdf",
        "size_bytes": 2048,
        "page_count": 2,
        "chunks": [
            {"chunk_index": 0, "source_location": "第 1 页", "content": "货币政策保持稳健"},
        ],
    }

    client = TestClient(app)
    with patch("backend.auth.dependencies.AUTH_ENABLED", False), \
         patch("backend.routers.workbench_conversations.ChatAttachmentRepository.from_environment", return_value=mock_repo):
        ok_resp = client.get(f"{API_PREFIX}/workbench/conversations/conv-1/attachments/att-1/preview")
        assert ok_resp.status_code == 200
        assert ok_resp.json()["data"]["original_filename"] == "policy.pdf"
        assert ok_resp.json()["data"]["chunks"][0]["source_location"] == "第 1 页"

        mock_repo.get_attachment_preview.side_effect = WorkbenchNotFoundError("附件不存在或无权查看")
        miss_resp = client.get(f"{API_PREFIX}/workbench/conversations/conv-1/attachments/missing/preview")
        assert miss_resp.status_code == 404
