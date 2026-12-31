import pymysql

from backend.common.database import is_missing_table_error
from backend.routers.news import (
    _legacy_cgb_impact,
    _parse_analysis_process,
    _select_detail_analysis,
)


def test_missing_analysis_remains_unanalyzed_instead_of_neutral():
    selected_model, selected, all_models = _select_detail_analysis([], None)

    assert selected_model is None
    assert selected == {
        "direction": None,
        "horizon": None,
        "reason": "待分析",
        "model": None,
        "analysis_process": None,
    }
    assert all_models == {}
    assert _legacy_cgb_impact(selected) is None


def test_requested_model_without_result_does_not_borrow_or_invent_direction():
    rows = [("positive", "短期", "真实分析", "glm")]

    selected_model, selected, _ = _select_detail_analysis(rows, "kimi")

    assert selected_model == "kimi"
    assert selected["direction"] is None
    assert selected["reason"] == "待分析"


def test_existing_neutral_analysis_still_maps_to_no_significant_impact():
    rows = [("中性", "短期", "已分析且未发现显著影响", "glm")]

    selected_model, selected, _ = _select_detail_analysis(rows, None)
    impact = _legacy_cgb_impact(selected)

    assert selected_model == "glm"
    assert impact is not None
    assert impact["analysis_state"] == "no_significant_impact"
    assert impact["market_effect"] == "neutral"


def test_priority_model_is_selected_without_rewriting_stored_values():
    rows = [
        ("negative", "长期", "旧模型", "doubao"),
        ("positive", "短期", "优先模型", "glm"),
    ]

    selected_model, selected, _ = _select_detail_analysis(rows, None)

    assert selected_model == "glm"
    assert selected["direction"] == "positive"
    assert selected["reason"] == "优先模型"


def test_analysis_process_is_parsed_and_corrupt_json_degrades_to_none():
    process = {"version": "news_analysis_chain_v1", "stages": []}
    rows = [("positive", "短期", "理由", "glm", '{"version": "news_analysis_chain_v1"}')]

    _, selected, _ = _select_detail_analysis(rows, None)
    assert selected["analysis_process"] == {"version": "news_analysis_chain_v1"}
    assert _parse_analysis_process(process) is process
    assert _parse_analysis_process("not-json") is None
    assert _parse_analysis_process("[]") is None
    assert _parse_analysis_process(None) is None


def test_only_mysql_missing_table_is_treated_as_expected_schema_gap():
    assert is_missing_table_error(
        pymysql.err.ProgrammingError(1146, "table does not exist")
    )
    assert not is_missing_table_error(
        pymysql.err.ProgrammingError(1054, "unknown column")
    )
