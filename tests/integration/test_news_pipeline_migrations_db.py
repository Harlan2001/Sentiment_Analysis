"""Rehearse 043/044 on a disposable schema; never rebuild the configured test DB."""

import re
import uuid
from pathlib import Path

import pymysql
import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.integration


def pre043_schema():
    """Restore only the pre-043 pipeline differences in the current complete snapshot."""
    sql = (ROOT / "sql/schema_full.sql").read_text(encoding="utf-8")
    for table in ("research_event_synthesis_task", "research_factor_analysis_task"):
        sql, count = re.subn(rf"CREATE TABLE `{table}` \(.*?\) ENGINE=.*?;", "", sql, flags=re.S)
        assert count == 1
    old = "`horizon`,`model_name`,`prompt_version`,`impact_assessment_id`)"
    assert old in sql
    return sql.replace(old, "`horizon`,`model_name`,`prompt_version`)")


@pytest.fixture
def upgrade_database(mysql_conn, test_db_name):
    assert test_db_name.endswith("_test")
    with mysql_conn.cursor() as q:
        q.execute("SELECT DATABASE()")
        assert q.fetchone()[0] == test_db_name
    name = "stage5_migration_" + uuid.uuid4().hex + "_test"
    assert re.fullmatch(r"stage5_migration_[0-9a-f]{32}_test", name)
    conn = pymysql.connect(host=mysql_conn.host, port=mysql_conn.port, user=mysql_conn.user,
                           password=mysql_conn.password, database=test_db_name, charset="utf8mb4",
                           client_flag=pymysql.constants.CLIENT.MULTI_STATEMENTS, autocommit=True)
    created = False
    try:
        with conn.cursor() as q:
            q.execute(f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
            created = True
        conn.select_db(name)
        with conn.cursor() as q:
            q.execute(pre043_schema())
            while q.nextset():
                pass
        yield conn, name
    finally:
        if created:
            with conn.cursor() as q:
                q.execute("SELECT DATABASE()")
                assert q.fetchone()[0] == name and name.endswith("_test")
                q.execute(f"DROP DATABASE `{name}`")
        conn.close()


def test_upgrade_preserves_news_and_changes_only_expected_version_index(upgrade_database):
    conn, name = upgrade_database
    with conn.cursor() as q:
        q.execute("INSERT INTO news(source,title,content,pub_time,url,global_uid) "
                  "VALUES('stage5','legacy-marker','test','2026-11-21','https://unit.invalid/migration',%s)",
                  (uuid.uuid4().hex,))
        news_id = q.lastrowid
        q.execute("SHOW INDEX FROM research_factor_event WHERE Key_name='uk_research_factor_event_dedup'")
        old_columns = [r[4] for r in q.fetchall()]
        assert "impact_assessment_id" not in old_columns
        for migration in ("043_p3_pipeline_tasks.sql", "044_event_synthesis_tasks.sql"):
            q.execute((ROOT / "sql" / migration).read_text(encoding="utf-8"))
            while q.nextset():
                pass
        q.execute("SELECT title FROM news WHERE id=%s", (news_id,))
        assert q.fetchone()[0] == "legacy-marker"
        q.execute("SHOW INDEX FROM research_factor_event WHERE Key_name='uk_research_factor_event_dedup'")
        assert [r[4] for r in q.fetchall()] == old_columns + ["impact_assessment_id"]
        q.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=%s", (name,))
        assert {"research_factor_analysis_task", "research_event_synthesis_task"} <= {r[0] for r in q.fetchall()}
        q.execute("SELECT constraint_name FROM information_schema.referential_constraints WHERE constraint_schema=%s",
                  (name,))
        assert {"fk_factor_analysis_news", "fk_factor_analysis_event", "fk_event_synthesis_news",
                "fk_event_synthesis_event", "fk_event_synthesis_p3"} <= {r[0] for r in q.fetchall()}
        # Missing referenced news/event must fail instead of creating an orphan P3 task.
        with pytest.raises(pymysql.IntegrityError):
            q.execute("""INSERT INTO research_factor_analysis_task(task_key,news_id,event_id,p2_run_id,
                owner_username,context_sha256,requested_model,reviewer_model,provider_model,
                reviewer_provider_model,pipeline_version,prompt_sha256)
                VALUES('invalid-fk',999999,999999,1,'fixture',%s,'glm','glm','local','local','test',%s)""",
                ("a" * 64, "b" * 64))
