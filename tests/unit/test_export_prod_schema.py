from __future__ import annotations

import copy

import pytest

from scripts import export_prod_schema as schema_export


def make_column(**overrides):
    column = {
        "column_type": "bigint unsigned",
        "nullable": False,
        "default": None,
        "extra": "auto_increment",
        "comment": "",
        "charset": None,
        "collation": None,
        "generation_expression": None,
    }
    column.update(overrides)
    return column


def make_table(columns=None, column_order=None, **overrides):
    if columns is None:
        columns = {"id": make_column()}
    table = {
        "options": {
            "engine": "innodb",
            "collation": "utf8mb4_unicode_ci",
            "row_format": "DYNAMIC",
            "comment": "",
            "create_options": "",
        },
        "columns": columns,
        "column_order": column_order or list(columns),
        "indexes": {},
        "foreign_keys": {},
        "checks": {},
        "partitions": [],
        "create_sql": "",
    }
    table.update(overrides)
    return table


def make_snapshot(label, tables):
    return schema_export.SchemaSnapshot(
        label=label,
        database="Sentiment_analysis",
        version="8.0.40",
        source=f"release/{label}.env",
        tables=tables,
    )


def test_normalize_column_type_ignores_integer_width_but_keeps_tinyint1_and_enum():
    normalize = schema_export._normalize_column_type

    assert normalize("bigint(20) unsigned") == "bigint unsigned"
    assert normalize("int(11)") == "int"
    assert normalize("tinyint(4)") == "tinyint"
    assert normalize("tinyint(1)") == "tinyint(1)"
    assert normalize("decimal(18,2)") == "decimal(18,2)"
    assert normalize("enum('A  B','int(11)')") == "enum('A  B','int(11)')"


def test_identical_snapshots_have_no_differences():
    tables = {"news": make_table()}
    a = make_snapshot("大前台", tables)
    b = make_snapshot("SaaS", copy.deepcopy(tables))

    result = schema_export.compare_snapshots(a, b)

    assert not result.has_differences
    assert result.only_a == []
    assert result.only_b == []
    assert result.changes == []
    assert result.identical_count == 1


def test_compare_reports_missing_tables_and_column_definition_changes():
    a = make_snapshot(
        "大前台",
        {
            "news": make_table(),
            "only_big": make_table(),
        },
    )
    changed_column = make_column(default="0", comment="差异注释")
    b = make_snapshot(
        "SaaS",
        {
            "news": make_table(columns={"id": changed_column}),
            "only_saas": make_table(),
        },
    )

    result = schema_export.compare_snapshots(a, b)

    assert result.only_a == ["only_big"]
    assert result.only_b == ["only_saas"]
    fields = {
        change.field
        for change in result.changes
        if change.table == "news" and change.category == "列"
    }
    assert {"默认值", "注释"} <= fields
    assert result.changed_tables == ["news"]
    assert result.has_differences


def test_inserted_column_does_not_create_false_order_changes():
    columns_a = {"id": make_column(), "created_at": make_column(column_type="datetime")}
    columns_b = {
        "id": make_column(),
        "new_col": make_column(column_type="varchar(20)"),
        "created_at": make_column(column_type="datetime"),
    }
    a = make_snapshot("大前台", {"news": make_table(columns_a, ["id", "created_at"])})
    b = make_snapshot(
        "SaaS", {"news": make_table(columns_b, ["id", "new_col", "created_at"])}
    )

    result = schema_export.compare_snapshots(a, b)

    assert any(change.object_name == "new_col" for change in result.changes)
    assert not any(change.field == "相对顺序" for change in result.changes)


def test_common_column_reorder_is_ignored():
    columns = {
        "id": make_column(),
        "title": make_column(column_type="varchar(200)"),
        "created_at": make_column(column_type="datetime"),
    }
    a = make_snapshot(
        "大前台", {"news": make_table(columns, ["id", "title", "created_at"])}
    )
    b = make_snapshot(
        "SaaS", {"news": make_table(columns, ["id", "created_at", "title"])}
    )

    result = schema_export.compare_snapshots(a, b)

    assert not result.has_differences
    assert not [change for change in result.changes if change.category == "列顺序"]


def test_index_direction_is_ignored_across_mysql57_and8():
    descending = {
        "non_unique": True,
        "index_type": "BTREE",
        "comment": "",
        "visible": True,
        "columns": [
            {"name": "owner_username", "sub_part": None, "collation": "A", "expression": None},
            {"name": "created_at", "sub_part": None, "collation": "D", "expression": None},
        ],
    }
    ascending = copy.deepcopy(descending)
    ascending["columns"][1]["collation"] = "A"
    a = make_snapshot("大前台", {"cards": make_table(indexes={"idx": descending})})
    b = make_snapshot("SaaS", {"cards": make_table(indexes={"idx": ascending})})
    b.version = "5.7.44"

    result = schema_export.compare_snapshots(a, b)

    assert not result.has_differences


def test_index_direction_still_compared_between_mysql8_environments():
    descending = {
        "non_unique": True,
        "index_type": "BTREE",
        "comment": "",
        "visible": True,
        "columns": [
            {"name": "created_at", "sub_part": None, "collation": "D", "expression": None},
        ],
    }
    ascending = copy.deepcopy(descending)
    ascending["columns"][0]["collation"] = "A"
    a = make_snapshot("大前台", {"cards": make_table(indexes={"idx": descending})})
    b = make_snapshot("SaaS", {"cards": make_table(indexes={"idx": ascending})})

    result = schema_export.compare_snapshots(a, b)

    assert any(change.field == "索引列/顺序/前缀长度" for change in result.changes)


def test_compare_reports_index_and_foreign_key_changes():
    index = {
        "non_unique": True,
        "index_type": "BTREE",
        "comment": "",
        "visible": True,
        "columns": [
            {"name": "title", "sub_part": 100, "collation": "A", "expression": None}
        ],
    }
    fk = {
        "columns": ["parent_id"],
        "ref_schema": "<self>",
        "ref_table": "parent",
        "ref_columns": ["id"],
        "on_update": "RESTRICT",
        "on_delete": "RESTRICT",
        "match_option": "SIMPLE",
    }
    a = make_snapshot(
        "大前台", {"news": make_table(indexes={"idx_title": index}, foreign_keys={"fk": fk})}
    )
    changed_index = copy.deepcopy(index)
    changed_index["columns"][0]["sub_part"] = 200
    changed_fk = copy.deepcopy(fk)
    changed_fk["on_delete"] = "CASCADE"
    b = make_snapshot(
        "SaaS",
        {"news": make_table(indexes={"idx_title": changed_index}, foreign_keys={"fk": changed_fk})},
    )

    result = schema_export.compare_snapshots(a, b)

    assert any(change.category == "索引" and change.field == "索引列/顺序/前缀长度" for change in result.changes)
    assert any(change.category == "外键" and change.field == "ON DELETE" for change in result.changes)


def test_env_file_preserves_password_and_hides_it_from_repr(tmp_path):
    env_path = tmp_path / "bigfrontend.env"
    env_path.write_text(
        "MYSQL_HOST=127.0.0.1\n"
        "MYSQL_PORT=3306\n"
        "MYSQL_USER=root\n"
        'MYSQL_PASSWORD="p@$s word"\n'
        "MYSQL_DATABASE=Sentiment_analysis\n",
        encoding="utf-8",
    )

    target = schema_export._target_from_env_file("大前台", env_path)

    assert target.password == "p@$s word"
    assert "p@$s word" not in repr(target)


def test_parse_ssh_config_preserves_password_and_hides_it_from_repr():
    ssh = schema_export._parse_ssh_config(
        {
            "SAAS_SSH_HOST": "bastion.example",
            "SAAS_SSH_PORT": "2222",
            "SAAS_SSH_USER": "root",
            "SAAS_SSH_PASSWORD": "secret",
        },
        "test.env",
        "SAAS_SSH",
    )

    assert ssh is not None
    assert ssh.host == "bastion.example"
    assert ssh.port == 2222
    assert ssh.user == "root"
    assert ssh.password == "secret"
    assert "secret" not in repr(ssh)


def test_env_file_rejects_test_database_by_default(tmp_path):
    env_path = tmp_path / "test.env"
    env_path.write_text(
        "MYSQL_HOST=127.0.0.1\n"
        "MYSQL_USER=root\n"
        "MYSQL_DATABASE=Sentiment_analysis_test\n",
        encoding="utf-8",
    )

    with pytest.raises(SystemExit):
        schema_export._target_from_env_file("test", env_path)


def test_env_file_allows_test_database_for_explicit_test_target(tmp_path):
    env_path = tmp_path / "test.env"
    env_path.write_text(
        "MYSQL_HOST=10.253.50.134\n"
        "MYSQL_PORT=3306\n"
        "MYSQL_USER=root\n"
        "MYSQL_PASSWORD=secret\n"
        "MYSQL_DATABASE=Sentiment_analysis_test\n",
        encoding="utf-8",
    )

    target = schema_export._target_from_env_file("测试库", env_path, allow_test=True)

    assert target.database == "Sentiment_analysis_test"
    assert target.password == "secret"
    assert "secret" not in repr(target)


def test_main_dual_mode_writes_snapshots_and_check_returns_1(tmp_path, monkeypatch):
    big_env = tmp_path / "bigfrontend.env"
    saas_env = tmp_path / "saas.env"
    for env_path in (big_env, saas_env):
        env_path.write_text(
            "MYSQL_HOST=127.0.0.1\nMYSQL_USER=root\n"
            "MYSQL_DATABASE=Sentiment_analysis\n",
            encoding="utf-8",
        )

    def fake_collect(target):
        tables = {"news": make_table()}
        if target.label == "京东云 SaaS":
            tables["saas_only"] = make_table()
        return make_snapshot(target.label, tables)

    monkeypatch.setattr(schema_export, "collect_snapshot", fake_collect)
    output_dir = tmp_path / "out"

    exit_code = schema_export.main(
        [
            "--confirm-prod",
            "--check",
            "--no-saas-ssh",
            "--skip-test-db",
            "--bigfrontend-env",
            str(big_env),
            "--saas-env",
            str(saas_env),
            "--output-dir",
            str(output_dir),
        ]
    )

    assert exit_code == 1
    assert (output_dir / "schema_bigfrontend.sql").is_file()
    assert (output_dir / "schema_saas.sql").is_file()
    assert not (output_dir / "schema_test.sql").exists()
    report = (output_dir / "schema_diff_report.md").read_text(encoding="utf-8")
    assert "saas_only" in report


def test_main_three_mode_writes_test_snapshot_and_three_comparisons(tmp_path, monkeypatch):
    big_env = tmp_path / "bigfrontend.env"
    saas_env = tmp_path / "saas.env"
    test_env = tmp_path / "test.env"
    for env_path in (big_env, saas_env):
        env_path.write_text(
            "MYSQL_HOST=127.0.0.1\nMYSQL_USER=root\n"
            "MYSQL_DATABASE=Sentiment_analysis\n",
            encoding="utf-8",
        )
    test_env.write_text(
        "MYSQL_HOST=10.253.50.134\nMYSQL_USER=root\n"
        "MYSQL_DATABASE=Sentiment_analysis_test\n",
        encoding="utf-8",
    )

    def fake_collect(target):
        tables = {"news": make_table()}
        if target.label == "测试库":
            tables["test_only"] = make_table()
        return make_snapshot(target.label, tables)

    monkeypatch.setattr(schema_export, "collect_snapshot", fake_collect)
    output_dir = tmp_path / "out"

    exit_code = schema_export.main(
        [
            "--confirm-prod",
            "--no-saas-ssh",
            "--bigfrontend-env",
            str(big_env),
            "--saas-env",
            str(saas_env),
            "--test-env",
            str(test_env),
            "--output-dir",
            str(output_dir),
        ]
    )

    assert exit_code == 0
    assert (output_dir / "schema_test.sql").is_file()
    report = (output_dir / "schema_diff_report.md").read_text(encoding="utf-8")
    assert "大前台 ↔ 京东云 SaaS" in report
    assert "大前台 ↔ 测试库" in report
    assert "京东云 SaaS ↔ 测试库" in report
    assert "test_only" in report
    assert "| 大前台 ↔ 测试库 | 0 | 1 |" in report


def test_report_contains_conclusion_and_difference_details():
    a = make_snapshot("大前台", {"news": make_table(), "only_big": make_table()})
    b = make_snapshot("京东云 SaaS", {"news": make_table()})
    result = schema_export.compare_snapshots(a, b)

    report = schema_export.render_report(a, b, result, "2026-12-09 12:00:00")

    assert "**不一致**" in report
    assert "only_big" in report
    assert "仅大前台存在的表" in report
    assert "不比较物理列顺序" in report
    assert "不比较视图、触发器" in report
