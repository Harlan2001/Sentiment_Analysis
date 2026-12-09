from __future__ import annotations

from contextlib import nullcontext
from unittest.mock import MagicMock

import pytest

from backend.repositories.research_report_repository import ResearchReportRepository


@pytest.mark.parametrize("status", ["analyzed", None])
def test_filter_facets_binds_status_to_every_query(monkeypatch, status):
    cursor = MagicMock()
    cursor.fetchall.side_effect = [
        [{"institution": "示例证券"}],
        [{"industry": "固收,利率"}],
    ]
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor

    repository = ResearchReportRepository()
    monkeypatch.setattr(repository, "_connection", lambda: nullcontext(connection))

    result = repository.get_filter_facets(status=status)

    assert result["institutions"] == ["示例证券"]
    assert set(result["industries"]) == {"固收", "利率"}
    assert cursor.execute.call_count == 2
    expected_params = (status,) if status else ()
    for call in cursor.execute.call_args_list:
        sql, params = call.args
        assert params == expected_params
        assert ("status = %s" in sql) is bool(status)
