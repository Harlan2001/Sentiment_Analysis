from unittest.mock import MagicMock

import pytest

from scripts.t16_release_guard import ARCHIVE_SHA256, CANDIDATE, verify_preconditions

EXPECTED = ("Sentiment_analysis", "ea3504ee-fb2d-11f0-8932-fa163e50f24d", "5.7.44-log", 3306)


def evidence():
    return dict(
        application_identity=EXPECTED, candidate=CANDIDATE, archive_sha256=ARCHIVE_SHA256,
        backup_identity=EXPECTED, restore_passed=True, rollback_ready=True, writers_paused=True,
    )


def test_superseded_mysql8_target_stops_before_any_migration_query():
    conn = MagicMock()
    args = evidence()
    args["application_identity"] = (
        "Sentiment_analysis", "4abed3df-f2f8-11f1-89e6-fa163eda580b", "8.0.46", 24336
    )
    with pytest.raises(ValueError, match="Live application"):
        verify_preconditions(conn, "saas", **args)
    conn.cursor.assert_not_called()


@pytest.mark.parametrize("field,value", [
    ("candidate", "other"), ("archive_sha256", "bad"), ("restore_passed", False),
    ("rollback_ready", False), ("writers_paused", False), ("backup_identity", ("wrong",)),
])
def test_missing_release_evidence_stops_before_queries(field, value):
    conn = MagicMock()
    args = evidence()
    args[field] = value
    with pytest.raises(ValueError):
        verify_preconditions(conn, "saas", **args)
    conn.cursor.assert_not_called()


def test_exact_session_and_nullable_json_are_required():
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [EXPECTED, ("json", "YES", None)]
    result = verify_preconditions(conn, "saas", **evidence())
    assert result["column_already_present"] is True
    assert all(c.args[0].startswith("SELECT ") for c in cursor.execute.call_args_list)
    cursor.fetchone.side_effect = [("wrong",)]
    with pytest.raises(ValueError, match="session identity"):
        verify_preconditions(conn, "saas", **evidence())


def test_bigfrontend_cannot_skip_saas_acceptance():
    args = evidence()
    args["application_identity"] = args["backup_identity"] = (
        "Sentiment_analysis", "7f678dcf-c5dd-11ec-9b10-0242ac110002", "8.0.13", 3306
    )
    conn = MagicMock()
    with pytest.raises(ValueError, match="SaaS acceptance"):
        verify_preconditions(conn, "bigfrontend", **args)
    conn.cursor.assert_not_called()
