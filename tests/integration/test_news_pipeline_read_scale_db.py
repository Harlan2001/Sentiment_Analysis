"""Read-only projection scaling on owned synthetic news; no models or global truncation."""

import time
import uuid

import pytest

from backend.repositories.news_research_repository import NewsResearchRepository

pytestmark = pytest.mark.integration


def test_current_window_reads_all_pages_with_batched_queries(mysql_conn, test_db_name, record_property):
    assert test_db_name.endswith("_test")
    source = "stage5-scale-" + uuid.uuid4().hex
    reader = NewsResearchRepository()
    original = reader._rows
    calls = []

    def rows(*args, **kwargs):
        calls.append(args[1])
        return original(*args, **kwargs)

    reader._rows = rows
    query_counts = []
    created = 0
    try:
        for size in (1, 10, 501):
            with mysql_conn.cursor() as q:
                q.executemany("""INSERT INTO news(source,title,content,pub_time,url,global_uid)
                    VALUES(%s,%s,'explicit scale fixture','2026-11-22',%s,%s)""",
                    [(source, f"{source}-{n}", f"https://unit.invalid/{source}/{n}", uuid.uuid4().hex)
                     for n in range(created, size)])
            mysql_conn.commit()
            created = size
            calls.clear()
            start = time.perf_counter()
            items = reader.news_window(start="2026-11-22", end="2026-12-31", source=source)
            elapsed = round(time.perf_counter() - start, 3)
            assert len(items) == size and len({n["id"] for n in items}) == size
            assert all(n["score_status"] == "pending" and n["importance_score"] is None for n in items)
            query_counts.append(len(calls))
            record_property(f"rows_{size}_queries", len(calls))
            record_property(f"rows_{size}_seconds", elapsed)
        assert query_counts[1] == query_counts[0]
        assert query_counts[2] <= query_counts[0] * 3  # Page-sized growth, not one query per news.
    finally:
        with mysql_conn.cursor() as q:
            q.execute("DELETE FROM news WHERE source=%s", (source,))
        mysql_conn.commit()
