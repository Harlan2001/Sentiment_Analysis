"""Raw, owned news fixtures shared by database and browser end-to-end checks."""

import re
import uuid

from tests.integration.factor_pipeline_fixtures import cleanup_prefix


def insert_news_case(conn, *, prefix=None, published="2026-11-22 00:00:00"):
    prefix = prefix or "t08-" + uuid.uuid4().hex
    assert re.fullmatch(r"t08-[0-9a-f]{32}", prefix)
    with conn.cursor() as cur:
        cur.execute("SELECT DATABASE()")
        assert cur.fetchone()[0].endswith("_test")
        cur.execute("""INSERT INTO news(source,title,content,pub_time,url,global_uid)
            VALUES('t08-contract-fixture',%s,%s,%s,%s,%s)""",
            (prefix, "明确标记的跨资产模拟政策证据，不是真实市场新闻", published,
             "https://unit.invalid/" + prefix, uuid.uuid4().hex))
        nid = cur.lastrowid
        cur.execute("""INSERT INTO news_content_blocks(news_id,block_type,block_order,content,image_url,image_alt)
            VALUES(%s,'image',1,'模拟图表','https://unit.invalid/image','模拟图表')""", (nid,))
    conn.commit()
    return {"news_id": nid, "prefix": prefix, "title": prefix, "published": published}


def cleanup_news_case(conn, prefix):
    cleanup_prefix(conn, prefix)
