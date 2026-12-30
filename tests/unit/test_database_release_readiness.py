"""Release audit must stop on target mismatch and always roll back, without writes."""

from unittest.mock import MagicMock

import pytest

from scripts.audit_database_release_readiness import (
    audit,
    compare_schema,
    expected_schema,
    validate_target,
)


@pytest.mark.parametrize("name", ["Sentiment_analysis", "foo", "a_test`;DROP DATABASE x"])
def test_implicit_production_or_unsafe_identifiers_are_rejected(name):
    with pytest.raises(ValueError):
        validate_target(name, "expected", False)


def test_explicit_identity_and_test_target_are_required():
    validate_target("Sentiment_analysis_test", "expected", False)
    validate_target("Sentiment_analysis", "expected", True)
    with pytest.raises(ValueError):
        validate_target("other_production", "expected", True)
    with pytest.raises(ValueError):
        validate_target("Sentiment_analysis_test", "", False)


@pytest.mark.parametrize(
    "actual",
    [{"db": "Sentiment_analysis", "uuid": "expected"},
     {"db": "Sentiment_analysis_test", "uuid": "unexpected"}],
)
def test_wrong_database_or_server_stops_before_content_queries_and_rolls_back(actual):
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = actual
    with pytest.raises(ValueError, match="mismatch"):
        audit(connection, "Sentiment_analysis_test", "expected", {})
    assert [c.args[0] for c in cursor.execute.call_args_list] == [
        "START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY",
        "SELECT DATABASE() AS db, @@server_uuid AS uuid, @@version AS version, @@port AS port",
    ]
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_successful_audit_only_selects_and_rolls_back():
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = {"db": "tiny_test", "uuid": "expected"}
    cursor.fetchall.side_effect = [[], []]
    result = audit(connection, "tiny_test", "expected", {})
    statements = [c.args[0] for c in cursor.execute.call_args_list]
    assert all(s.startswith("SELECT ") for s in statements[1:])
    assert result["database_writes_executed"] == 0
    assert result["readiness"] == "evidence_only_not_release_approval"
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_schema_diff_detects_type_nullability_columns_tables_and_indexes():
    expected = expected_schema("""CREATE TABLE `logs` (
  `id` bigint(20) unsigned NOT NULL,
  `audit_json` json DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB;
CREATE TABLE `missing_table` (
  `id` int NOT NULL
) ENGINE=InnoDB;
""")
    actual = [
        {"table_name": "logs", "column_name": "id", "column_type": "bigint unsigned",
         "is_nullable": "NO"},
        {"table_name": "logs", "column_name": "audit_json", "column_type": "text",
         "is_nullable": "NO"},
        {"table_name": "logs", "column_name": "extra", "column_type": "int",
         "is_nullable": "YES"},
    ]
    result = compare_schema(expected, actual, [])
    assert result["missing_tables"] == ["missing_table"]
    assert result["extra_columns"] == ["logs.extra"]
    assert result["missing_index_names"] == ["logs.PRIMARY"]
    assert [c["column"] for c in result["changed_column_types_or_nullability"]] == [
        "logs.audit_json"
    ]
    assert compare_schema(expected, actual[:1], [])["missing_columns"] == ["logs.audit_json"]


def test_empty_schema_cannot_generate_a_false_pass():
    with pytest.raises(ValueError):
        expected_schema("-- no tables")








def test_cli_process_environment_wins_over_env_file(monkeypatch, tmp_path):
    import json
    import sys

    from scripts import audit_database_release_readiness as module

    env_file = tmp_path / "local.env"
    env_file.write_text("MYSQL_HOST=wrong-host\nMYSQL_USER=fixture\nMYSQL_PASSWORD=fixture\n")
    output = tmp_path / "audit.json"
    monkeypatch.setenv("MYSQL_HOST", "explicit-host")
    monkeypatch.setattr(sys, "argv", [
        "audit", "--env-file", str(env_file), "--database", "tiny_test",
        "--expected-server-uuid", "expected", "--output", str(output),
    ])
    connect = MagicMock()
    monkeypatch.setattr(module.pymysql, "connect", connect)
    audit_stub = MagicMock(return_value={"database_writes_executed": 0})
    monkeypatch.setattr(module, "audit", audit_stub)
    module.main()
    assert connect.call_args.kwargs["host"] == "explicit-host"
    assert audit_stub.call_args.args[1:3] == ("tiny_test", "expected")
    assert json.loads(output.read_text())["database_writes_executed"] == 0
