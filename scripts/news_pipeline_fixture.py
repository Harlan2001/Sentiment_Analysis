"""Seed/clean one owned news fixture for Playwright, only on an explicit *_test target."""

import argparse
import json
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pymysql


def connection_config():
    database = os.environ.get("MYSQL_TEST_DATABASE", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+_test", database) or os.environ.get("MYSQL_DATABASE") != database:
        raise ValueError("MYSQL_DATABASE 和 MYSQL_TEST_DATABASE 必须显式指向同一 *_test 库")
    return {"host": os.environ["MYSQL_HOST"], "port": int(os.environ["MYSQL_PORT"]),
            "user": os.environ["MYSQL_USER"], "password": os.environ["MYSQL_PASSWORD"],
            "database": database, "charset": "utf8mb4", "autocommit": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--create", action="store_true")
    action.add_argument("--cleanup", metavar="OWNED_PREFIX")
    args = parser.parse_args()
    config = connection_config()
    from tests.integration.news_pipeline_helpers import cleanup_news_case, insert_news_case

    with pymysql.connect(**config) as conn:
        with conn.cursor() as q:
            q.execute("SELECT DATABASE()")
            if q.fetchone()[0] != config["database"]:
                raise ValueError("实际连接库不一致")
        if args.create:
            published = max(datetime(2026, 11, 22), datetime.now(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None))
            print(json.dumps(insert_news_case(conn, published=published.strftime("%Y-%m-%d %H:%M:%S"))))
        else:
            cleanup_news_case(conn, args.cleanup)
            print(json.dumps({"cleaned": args.cleanup}))


if __name__ == "__main__":
    main()
