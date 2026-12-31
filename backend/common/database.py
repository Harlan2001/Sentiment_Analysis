"""管理 MySQL 连接池。业务查询返回元组，仓储查询返回字典，两者均显式提交写入。"""

import time
from contextlib import contextmanager
from dataclasses import dataclass, field

import pymysql
from dbutils.pooled_db import PooledDB
from pymysql.constants import ER

from backend.config import DB_CHARSET

_db_pool: PooledDB | None = None
_repo_pool: PooledDB | None = None


@dataclass
class DatabaseConfig:
    """两个连接池共用连接参数，打印配置时隐藏密码。"""

    host: str
    port: int
    user: str
    password: str = field(repr=False)
    database: str
    charset: str = DB_CHARSET


def is_missing_table_error(exc: Exception) -> bool:
    """识别 MySQL 的缺表错误，避免把列名错误或连接故障当作未部署的可选表。"""
    return isinstance(exc, pymysql.ProgrammingError) and exc.args[:1] == (ER.NO_SUCH_TABLE,)


def init_database(config: DatabaseConfig, max_connections: int = 50):
    """两个新池都建好后再替换旧池，避免初始化失败时留下半套连接。"""
    main = PooledDB(
        creator=pymysql,
        maxconnections=max_connections,
        mincached=10,
        maxcached=20,
        ping=1,
        **vars(config),
    )
    try:
        repository = PooledDB(
            creator=pymysql,
            maxconnections=20,
            mincached=2,
            maxcached=10,
            ping=1,
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=False,
            **vars(config),
        )
    except Exception:
        main.close()
        raise

    _replace_pools(main, repository)


def close_database() -> None:
    """应用退出时释放当前进程的两个连接池，后续启动可重新初始化。"""
    _replace_pools(None, None)


def _replace_pools(main: PooledDB | None, repository: PooledDB | None) -> None:
    global _db_pool, _repo_pool
    old_pools = _db_pool, _repo_pool
    _db_pool, _repo_pool = main, repository
    for pool in old_pools:
        if pool is not None:
            pool.close()


@contextmanager
def _pooled_connection(*, repository: bool):
    """仅在取连接时重试瞬时故障，交给调用方后绝不重放事务。"""
    for attempt in range(3):
        try:
            # 脚本可跳过应用启动流程，第一次使用时按环境配置初始化。
            if _db_pool is None:
                from backend.config.config import MYSQL_CONFIG

                init_database(DatabaseConfig(**MYSQL_CONFIG))
            pool = _repo_pool if repository else _db_pool
            conn = pool.connection()
            break
        except (pymysql.OperationalError, pymysql.InterfaceError):
            if attempt == 2:
                raise
            time.sleep(0.5 * (attempt + 1))

    try:
        yield conn
    finally:
        conn.close()


def get_db_connection():
    """借用元组游标连接，退出上下文时归还。"""
    return _pooled_connection(repository=False)


def get_repo_connection():
    """借用字典游标连接，由仓储决定提交或回滚时机。"""
    return _pooled_connection(repository=True)


def execute_query(query: str, params: tuple | None = None, one: bool = False):
    """默认返回全部元组行，指定 one 时只读取第一行。"""
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute(query, params or ())
        return cursor.fetchone() if one else cursor.fetchall()


def execute_update(query: str, params: tuple | None = None) -> int:
    """提交单条写入，返回受影响的行数。"""
    with get_db_connection() as conn, conn.cursor() as cursor:
        rows = cursor.execute(query, params or ())
        conn.commit()
        return rows


def execute_batch(query: str, params_list: list[tuple]) -> int:
    """在一个事务中批量写入，返回受影响的行数。"""
    with get_db_connection() as conn, conn.cursor() as cursor:
        rows = cursor.executemany(query, params_list)
        conn.commit()
        return rows


def build_in_placeholders(items) -> str:
    """为 SQL ``IN`` 子句生成占位符串（如 3 项 → ``"%s,%s,%s"``）。

    注意：调用方需自行保证 items 非空（空 ``IN ()`` 是非法 SQL）。
    """
    return ",".join(["%s"] * len(items))
