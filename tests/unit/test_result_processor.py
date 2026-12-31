"""验证新闻分析的字段校验、标准因子复用、新候选判重和数据库错误传播。"""

from unittest.mock import MagicMock

import numpy as np
import pymysql
import pytest

from backend.analysis import result_processor
from backend.analysis.result_processor import AnalysisResultProcessor
from backend.factor import factor_similarity


@pytest.fixture
def processor(monkeypatch):
    db, closest = MagicMock(), MagicMock(return_value=(None, 0.0))
    db.find_factor_id.return_value = 5
    db.factor_catalog.return_value = (("RATE", "利率", "MACRO"),)
    db.register_factor.return_value = (99, True)
    monkeypatch.setattr(result_processor, "db_factor", db)
    monkeypatch.setattr(result_processor, "closest_factor", closest)
    return AnalysisResultProcessor(model_name="test-model"), db, closest


class TestValidateAnalysisResult:
    def test_valid_result_passes(self, processor):
        proc, _, _ = processor
        ok = proc.validate_analysis_result(
            {"direction": "positive", "horizon": "短期", "reason": "x", "factors": []}
        )
        assert ok is True

    @pytest.mark.parametrize("missing", ["direction", "horizon", "reason", "factors"])
    def test_missing_required_field_rejected(self, processor, missing):
        proc, _, _ = processor
        result = {
            "direction": "positive",
            "horizon": "短期",
            "reason": "x",
            "factors": [],
        }
        del result[missing]
        assert proc.validate_analysis_result(result) is False

    def test_empty_result_rejected(self, processor):
        proc, _, _ = processor
        assert proc.validate_analysis_result({}) is False


def test_skips_empty_list_and_items_without_code(processor):
    proc, db, closest = processor
    conn = MagicMock()
    proc.process_analysis_result(1, {"factors": []}, conn)
    conn.cursor.assert_not_called()
    proc.process_analysis_result(1, {"factors": [{"name": "无名"}]}, conn)
    db.find_factor_id.assert_not_called()
    db.save_news_factor_relation.assert_not_called()
    closest.assert_not_called()


def test_existing_factor_uses_current_transaction_without_similarity(processor):
    proc, db, closest = processor
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    factor = {"code": "RATE", "name": "利率"}
    proc.process_analysis_result(1, {"factors": [factor]}, conn)
    db.find_factor_id.assert_called_once_with(cursor, "RATE")
    db.save_news_factor_relation.assert_called_once_with(cursor, 1, 5, factor, "test-model")
    db.factor_catalog.assert_not_called()
    closest.assert_not_called()


def test_new_factor_reuses_registered_id_and_derives_missing_name(processor):
    proc, db, closest = processor
    db.find_factor_id.return_value = None
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    factor = {"code": "LIQUIDITY_RISK", "is_new_discovery": True}
    proc.process_analysis_result(7, {"factors": [factor]}, conn)
    assert factor["name"] == "Liquidity Risk"
    closest.assert_called_once_with("Liquidity Risk LIQUIDITY_RISK", db.factor_catalog.return_value)
    db.save_discovery.assert_called_once_with(cursor, 7, factor, "test-model", None, 0.0)
    db.register_factor.assert_called_once_with(
        cursor, None, "LIQUIDITY_RISK", "Liquidity Risk", None
    )
    db.save_news_factor_relation.assert_called_once_with(cursor, 7, 99, factor, "test-model")
    db.find_factor_id.assert_called_once()


def test_high_similarity_keeps_discovery_without_duplicate_relation(processor):
    proc, db, closest = processor
    db.find_factor_id.return_value = None
    closest.return_value = ("RATE", 0.7)
    proc.process_analysis_result(1, {"factors": [{"code": "OTHER"}]}, MagicMock())
    db.save_discovery.assert_called_once()
    db.register_factor.assert_not_called()
    db.save_news_factor_relation.assert_not_called()


def test_model_unavailable_skips_candidate_but_links_next_known_factor(processor):
    proc, db, closest = processor
    db.find_factor_id.side_effect = [None, 5]
    closest.side_effect = FileNotFoundError("本地模型缺失")
    proc.process_analysis_result(1, {"factors": [{"code": "A"}, {"code": "B"}]}, MagicMock())
    db.save_news_factor_relation.assert_called_once()
    assert db.save_news_factor_relation.call_args.args[2] == 5
    db.register_factor.assert_not_called()


@pytest.mark.parametrize(
    "operation",
    ["factor_catalog", "register_factor", "save_discovery", "save_news_factor_relation"],
)
def test_database_failure_reaches_transaction_owner(processor, operation):
    proc, db, _ = processor
    db.find_factor_id.return_value = None
    cause = pymysql.OperationalError(1205, "数据库写入失败")
    getattr(db, operation).side_effect = cause
    with pytest.raises(pymysql.OperationalError) as exc:
        proc.process_analysis_result(1, {"factors": [{"code": "RATE"}]}, MagicMock())
    assert exc.value is cause


def test_invalid_analysis_propagates_to_transaction_owner(processor):
    proc, _, _ = processor
    with pytest.raises(AttributeError):
        proc.process_analysis_result(1, None, MagicMock())


def test_similarity_preserves_weighting_and_refreshes_changed_catalog(monkeypatch):
    engine = MagicMock()
    catalog = (("A", "甲", "MACRO"), ("B", "乙", "MACRO"))
    monkeypatch.setattr(factor_similarity, "get_embedding_model", lambda: engine)
    monkeypatch.setattr(factor_similarity.jieba, "cut", lambda text: text.split())
    engine.encode.side_effect = [np.eye(2), [[1.0, 0.0]], [[0.0, 1.0]], [[1.0, 0.0]], [[1.0, 0.0]]]
    factor_similarity._catalog_features.cache_clear()
    try:
        assert factor_similarity.closest_factor("甲", ()) == (None, 0.0)
        code, score = factor_similarity.closest_factor("甲", catalog)
        assert code == "A" and score == pytest.approx(0.85)
        assert factor_similarity.closest_factor("乙 b", catalog) == ("B", 1.0)
        assert engine.encode.call_count == 3
        assert factor_similarity.closest_factor("甲 a", catalog[:1]) == ("A", 1.0)
        assert engine.encode.call_count == 5
    finally:
        factor_similarity._catalog_features.cache_clear()
