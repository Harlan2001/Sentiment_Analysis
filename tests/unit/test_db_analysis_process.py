"""analysis.process_json 持久化序列化测试。"""

import json
from unittest.mock import MagicMock

import pytest

from backend.common.db_analysis import AnalysisQueries


@pytest.mark.parametrize(
    ("process", "expected"),
    [
        (None, None),
        ({"version": "v1", "stages": []}, json.dumps({"version": "v1", "stages": []}, ensure_ascii=False)),
        ('{"version":"v1"}', '{"version":"v1"}'),
    ],
)
def test_insert_analysis_row_serializes_process_json(process, expected):
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    result = {
        "direction": "positive",
        "horizon": "短期",
        "reason": "理由",
        "analysis_process": process,
    }

    AnalysisQueries.save_analysis_result(7, result, "glm", conn)
    conn.commit.assert_not_called()

    sql, params = cur.execute.call_args.args
    assert "process_json" in sql
    assert params[4] == expected
    assert params[5] == "glm"


def test_insert_analysis_row_clears_previous_process_when_absent():
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value

    AnalysisQueries.save_analysis_result(
        7,
        {"direction": "neutral", "horizon": "短期", "reason": "信息不足"},
        "glm",
        conn,
    )

    params = cur.execute.call_args.args[1]
    assert params[4] is None
