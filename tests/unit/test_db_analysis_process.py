"""analysis.process_json 持久化序列化测试。"""

import json
from unittest.mock import MagicMock

import pytest

from backend.common.db_analysis import _insert_analysis_row


@pytest.mark.parametrize(
    ("process", "expected"),
    [
        (None, None),
        ({"version": "v1", "stages": []}, json.dumps({"version": "v1", "stages": []}, ensure_ascii=False)),
        ('{"version":"v1"}', '{"version":"v1"}'),
    ],
)
def test_insert_analysis_row_serializes_process_json(process, expected):
    cur = MagicMock()
    result = {
        "direction": "positive",
        "horizon": "短期",
        "reason": "理由",
        "analysis_process": process,
    }

    _insert_analysis_row(cur, 7, result, "glm")

    sql, params = cur.execute.call_args.args
    assert "process_json" in sql
    assert params[4] == expected
    assert params[5] == "glm"


def test_insert_analysis_row_clears_previous_process_when_absent():
    cur = MagicMock()

    _insert_analysis_row(
        cur,
        7,
        {"direction": "neutral", "horizon": "短期", "reason": "信息不足"},
        "glm",
    )

    params = cur.execute.call_args.args[1]
    assert params[4] is None
