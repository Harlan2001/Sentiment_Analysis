"""从两套生产库和测试库只读导出表结构，并生成一致性报告。

默认读取:
    release/bigfrontend.env  -> sql/prod/schema_bigfrontend.sql
    release/Saas.env         -> sql/prod/schema_saas.sql
    （若 Saas.env 不存在，会尝试 release/saas.env）
    release/test.env         -> sql/prod/schema_test.sql
    差异报告                  -> sql/prod/schema_diff_report.md

默认比较大前台/SaaS、大前台/测试库、SaaS/测试库三组组合。只比较两套生产库时
加 --skip-test-db。测试库仅在三库模式的专用目标中允许使用 *_test 库名；单库
兼容模式仍拒绝 *_test，防止把测试库误当生产快照导出。

SaaS 需要跳板机时，默认从被 .gitignore 忽略的 release/schema_export.local.env
读取 SAAS_SSH_HOST/PORT/USER/PASSWORD/KEY_FILE；也可用 --saas-ssh-env 指定。
若当前机器可直连 SaaS，使用 --no-saas-ssh。大前台和测试库默认直连，也可在
对应 env 中配置 MYSQL_SSH_*（语义相同）。

用法（三库）:
    uv run python scripts/export_prod_schema.py --confirm-prod
    uv run python scripts/export_prod_schema.py --confirm-prod --check
    uv run python scripts/export_prod_schema.py --confirm-prod \
        --output-dir sql/prod --bigfrontend-env release/bigfrontend.env \
        --saas-env release/Saas.env --test-env release/test.env
    uv run python scripts/export_prod_schema.py --confirm-prod --skip-test-db

单库兼容用法:
    uv run python scripts/export_prod_schema.py --confirm-prod \
        --env-file release/bigfrontend.env --output sql/schema_full.sql
    uv run python scripts/export_prod_schema.py --db Sentiment_analysis \
        --confirm-prod --output sql/schema_full.sql

安全护栏（用户明示"数据库操作一定要注意"）:
    - 仅执行 information_schema / VERSION 查询和 SHOW CREATE TABLE，不修改数据或结构。
    - 必须显式传 --confirm-prod。
    - 单库模式和生产目标拒绝以 _test 结尾的库名以及 MySQL 系统库；只有三库模式
      中明确标记为“测试库”的目标允许 *_test。
    - 不打印密码；报告只包含库名、版本和结构元数据，不包含连接密码。

比较口径:
    - 比较基础表的表选项、列定义、索引、外键、CHECK、分区。
    - 忽略 AUTO_INCREMENT 当前值、整数显示宽度（tinyint(1) 除外）、
      MySQL 8 的 DEFAULT_GENERATED 标记，以及仅由加列历史造成的物理列顺序差异。
    - 跨 MySQL 5.7 比较时忽略索引 A/D 方向元数据：5.7 会忽略 DESC。
    - 不忽略字符集/排序规则、默认值、注释、生成表达式等实质定义。
    - 不比较视图、触发器、存储过程、事件、账号权限和表内数据。
"""

from __future__ import annotations

import argparse
import datetime
import getpass
import html
import json
import os
import re
import socket
import sys
import threading
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, NoReturn

import pymysql
from dotenv import dotenv_values, load_dotenv
from pymysql.cursors import DictCursor

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_BIGFRONTEND_ENV = BASE_DIR / "release" / "bigfrontend.env"
DEFAULT_SAAS_ENV = BASE_DIR / "release" / "Saas.env"
DEFAULT_SAAS_ENV_LOWER = BASE_DIR / "release" / "saas.env"
DEFAULT_TEST_ENV = BASE_DIR / "release" / "test.env"
DEFAULT_SAAS_SSH_ENV = BASE_DIR / "release" / "schema_export.local.env"
DEFAULT_OUTPUT_DIR = BASE_DIR / "sql" / "prod"
DEFAULT_SINGLE_OUTPUT = BASE_DIR / "sql" / "schema_full.sql"

_DB_IDENT_RE = re.compile(r"^[A-Za-z0-9_]+$")
_SYSTEM_DBS = {"information_schema", "mysql", "performance_schema", "sys"}
_MISSING = object()

_OPTION_FIELDS = (
    ("engine", "引擎"),
    ("collation", "排序规则"),
    ("row_format", "行格式"),
    ("comment", "表注释"),
    ("create_options", "CREATE_OPTIONS"),
)
_COLUMN_FIELDS = (
    ("column_type", "类型"),
    ("nullable", "允许 NULL"),
    ("default", "默认值"),
    ("extra", "EXTRA"),
    ("comment", "注释"),
    ("charset", "字符集"),
    ("collation", "排序规则"),
    ("generation_expression", "生成表达式"),
)
_INDEX_FIELDS = (
    ("non_unique", "非唯一索引"),
    ("index_type", "索引类型"),
    ("comment", "索引注释"),
    ("visible", "可见"),
    ("columns", "索引列/顺序/前缀长度"),
)
_FK_FIELDS = (
    ("columns", "本表列/顺序"),
    ("ref_schema", "引用库"),
    ("ref_table", "引用表"),
    ("ref_columns", "引用列/顺序"),
    ("on_update", "ON UPDATE"),
    ("on_delete", "ON DELETE"),
    ("match_option", "MATCH OPTION"),
)


def _fail(msg: str) -> NoReturn:
    print(f"[拒绝] {msg}", file=sys.stderr)
    raise SystemExit(1)


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(BASE_DIR).as_posix()
    except (OSError, ValueError):
        return str(path)


def _quote_ident(ident: str) -> str:
    """转义库名/表名中的反引号（表名来自 information_schema）。"""
    return "`" + str(ident).replace("`", "``") + "`"


def _validate_db_name(db_name: str, *, allow_test: bool = False) -> None:
    if not db_name:
        _fail("数据库名不能为空")
    if db_name.endswith("_test") and not allow_test:
        _fail(
            f"目标库名 {db_name!r} 以 _test 结尾，疑似测试库。"
            "该入口只用于生产库或单库生产快照，拒绝操作；"
            "三库模式会通过独立的测试库目标显式允许它。"
        )
    if db_name in _SYSTEM_DBS:
        _fail(f"目标库名 {db_name!r} 是系统库，拒绝操作。")
    if not _DB_IDENT_RE.match(db_name):
        _fail(f"数据库名含非法字符: {db_name!r}")


def _parse_port(raw: str, source: str) -> int:
    try:
        port = int(str(raw).strip())
    except (TypeError, ValueError):
        _fail(f"{source} 的 MYSQL_PORT 不是整数: {raw!r}")
    if not 1 <= port <= 65535:
        _fail(f"{source} 的 MYSQL_PORT 超出范围: {port}")
    return port


def _as_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _norm_space(value: Any) -> str:
    return " ".join(str(value or "").split())


def _normalize_column_type(value: Any) -> str:
    """去掉整数显示宽度；tinyint(1) 可能被连接器当作布尔，保留。"""
    # 不要折叠空白：ENUM/SET 的字符串值里可能有空格。
    text = str(value or "").strip()
    if text.lower().startswith(("enum(", "set(")):
        return text

    def _replace_width(match: re.Match[str]) -> str:
        kind = match.group(1).lower()
        width = match.group(2)
        return f"{kind}(1)" if kind == "tinyint" and width == "1" else kind

    text = re.sub(
        r"\b(tinyint|smallint|mediumint|int|integer|bigint)\((\d+)\)",
        _replace_width,
        text,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\byear\(\d+\)", "year", text, flags=re.IGNORECASE)


def _normalize_extra(value: Any) -> str:
    # MySQL 8 会为表达式默认值附加 DEFAULT_GENERATED；5.7 没有该标记。
    parts = str(value or "").lower().split()
    return " ".join(part for part in parts if part != "default_generated")


def _normalize_fk_rule(value: Any) -> str:
    rule = str(value or "").upper()
    # MySQL 中 NO ACTION 与 RESTRICT 等价，避免版本展示差异。
    return "RESTRICT" if rule in {"", "NO ACTION", "RESTRICT"} else rule


@dataclass
class SshConfig:
    host: str
    port: int
    user: str
    password: str = field(repr=False)
    key_file: str = ""


@dataclass
class DbTarget:
    label: str
    host: str
    port: int
    user: str
    database: str
    password: str = field(repr=False)
    source: str = ""
    ssh: SshConfig | None = None


@dataclass
class SchemaSnapshot:
    label: str
    database: str
    version: str
    source: str
    tables: dict[str, dict[str, Any]]


@dataclass
class Difference:
    table: str
    category: str
    object_name: str
    field: str
    a: Any
    b: Any


@dataclass
class CompareResult:
    only_a: list[str]
    only_b: list[str]
    changes: list[Difference]

    @property
    def changed_tables(self) -> list[str]:
        return sorted({change.table for change in self.changes})

    @property
    def has_differences(self) -> bool:
        return bool(self.only_a or self.only_b or self.changes)

    @property
    def identical_count(self) -> int:
        return max(self.common_count - len(self.changed_tables), 0)

    common_count: int = 0


def _read_env_values(path: Path, *, required: bool = True) -> dict[str, str]:
    if not path.is_file():
        if not required:
            return {}
        _fail(f"环境文件不存在: {_display_path(path)}")
    try:
        raw = dotenv_values(path, interpolate=False, encoding="utf-8-sig")
    except Exception as exc:  # noqa: BLE001 - 只需把解析错误转成清晰提示
        _fail(f"无法解析 {_display_path(path)}: {exc}")
    return {key: value if value is not None else "" for key, value in raw.items()}


def _parse_ssh_config(
    values: dict[str, str],
    source: str,
    prefix: str = "MYSQL_SSH",
) -> SshConfig | None:
    host = values.get(f"{prefix}_HOST", "").strip()
    if not host:
        return None
    user = values.get(f"{prefix}_USER", "").strip()
    if not user:
        _fail(f"{source} 设置了 {prefix}_HOST，但缺少 {prefix}_USER")
    return SshConfig(
        host=host,
        port=_parse_port(values.get(f"{prefix}_PORT", "22"), source),
        user=user,
        password=values.get(f"{prefix}_PASSWORD", ""),
        key_file=values.get(f"{prefix}_KEY_FILE", "").strip(),
    )


def _target_from_env_file(label: str, path: Path, *, allow_test: bool = False) -> DbTarget:
    values = _read_env_values(path)
    source = _display_path(path)
    missing = [
        key
        for key in ("MYSQL_HOST", "MYSQL_USER", "MYSQL_DATABASE")
        if not values.get(key, "").strip()
    ]
    if missing:
        _fail(f"{source} 缺少必要配置: {', '.join(missing)}")

    database = values["MYSQL_DATABASE"].strip()
    _validate_db_name(database, allow_test=allow_test)
    return DbTarget(
        label=label,
        host=values["MYSQL_HOST"].strip(),
        port=_parse_port(values.get("MYSQL_PORT", "3306"), source),
        user=values["MYSQL_USER"].strip(),
        password=values.get("MYSQL_PASSWORD", ""),
        database=database,
        source=source,
        ssh=_parse_ssh_config(values, source),
    )


def _single_target(args: argparse.Namespace) -> DbTarget:
    if args.env_file:
        path = Path(args.env_file)
        target = _target_from_env_file(args.name or path.stem, path)
    else:
        database = args.db if args.db is not None else (_env("MYSQL_DATABASE") or "Sentiment_analysis")
        _validate_db_name(database)
        target = DbTarget(
            label=args.name or "production",
            host=args.host if args.host is not None else _env("MYSQL_HOST", "127.0.0.1"),
            port=_parse_port(
                str(args.port) if args.port is not None else _env("MYSQL_PORT", "3306"),
                "命令行/进程环境",
            ),
            user=args.user if args.user is not None else _env("MYSQL_USER", "root"),
            password=(
                args.password
                if args.password is not None
                else os.getenv("MYSQL_PASSWORD", "")
            ),
            database=database,
            source="命令行/进程环境",
        )

    overrides: dict[str, Any] = {}
    if args.db is not None:
        _validate_db_name(args.db)
        overrides["database"] = args.db
    for attr in ("host", "user", "password"):
        value = getattr(args, attr)
        if value is not None:
            overrides[attr] = value
    if args.port is not None:
        overrides["port"] = _parse_port(str(args.port), "命令行")
    return replace(target, **overrides) if overrides else target


def _pipe_socket_or_channel(source: Any, destination: Any) -> None:
    """单向转发直到 EOF；任一侧结束后关闭整条连接。"""
    try:
        while True:
            data = source.recv(65536)
            if not data:
                break
            destination.sendall(data)
    except Exception:  # noqa: BLE001 - 转发线程中的网络错误不应冒泡到主线程
        pass
    finally:
        for endpoint in (source, destination):
            try:
                endpoint.close()
            except Exception:  # noqa: BLE001
                pass


@contextmanager
def _ssh_local_forward(
    ssh: SshConfig,
    remote_host: str,
    remote_port: int,
) -> Iterator[int]:
    """在本机随机端口监听，经 SSH 跳板机转发到 remote_host:remote_port。"""
    try:
        import paramiko
    except ImportError:
        _fail("SSH 隧道需要 paramiko；请先运行 uv sync --locked（或 uv add --dev paramiko）")

    print(f"[SSH] 连接跳板机 {ssh.user}@{ssh.host}:{ssh.port} ...")
    client = paramiko.SSHClient()
    try:
        try:
            client.load_system_host_keys()
        except OSError:
            pass
        # 首次连接未知主机时自动登记；已知主机密钥变化仍会拒绝连接。
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        password = ssh.password or None
        connect_kwargs: dict[str, Any] = {
            "hostname": ssh.host,
            "port": ssh.port,
            "username": ssh.user,
            "timeout": 15,
            "allow_agent": False,
            "look_for_keys": False,
        }
        if ssh.key_file:
            connect_kwargs["key_filename"] = os.path.expanduser(ssh.key_file)
        if password:
            connect_kwargs["password"] = password
        if not password and not ssh.key_file:
            if sys.stdin.isatty():
                password = getpass.getpass(f"[SSH] {ssh.user}@{ssh.host} 密码: ")
                connect_kwargs["password"] = password or None
            else:
                # 非交互环境允许 ssh-agent / 默认密钥；密码应通过本地 env 文件提供。
                connect_kwargs["allow_agent"] = True
                connect_kwargs["look_for_keys"] = True

        try:
            client.connect(**connect_kwargs)
        except (paramiko.SSHException, OSError) as exc:
            _fail(f"SSH 跳板机连接失败: {exc}")

        transport = client.get_transport()
        if transport is None:
            _fail("SSH 连接已建立，但未取得 transport")
        transport.set_keepalive(30)

        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(5)
        local_port = listener.getsockname()[1]
        stop_event = threading.Event()

        def _accept_loop() -> None:
            while not stop_event.is_set():
                try:
                    local_sock, peer = listener.accept()
                except OSError:
                    return
                try:
                    channel = transport.open_channel(
                        "direct-tcpip",
                        (remote_host, remote_port),
                        peer,
                        timeout=15,
                    )
                except Exception:  # noqa: BLE001
                    local_sock.close()
                    continue
                threading.Thread(
                    target=_pipe_socket_or_channel,
                    args=(local_sock, channel),
                    daemon=True,
                ).start()
                threading.Thread(
                    target=_pipe_socket_or_channel,
                    args=(channel, local_sock),
                    daemon=True,
                ).start()

        accept_thread = threading.Thread(
            target=_accept_loop,
            name="mysql-ssh-forward",
            daemon=True,
        )
        accept_thread.start()
        print(
            f"[SSH] 隧道已建立: 127.0.0.1:{local_port} "
            f"-> {ssh.host}:{ssh.port} -> {remote_host}:{remote_port}"
        )
        try:
            yield local_port
        finally:
            stop_event.set()
            try:
                listener.close()
            except OSError:
                pass
            accept_thread.join(timeout=2)
    finally:
        client.close()


def _connect(
    target: DbTarget,
    connect_host: str | None = None,
    connect_port: int | None = None,
) -> pymysql.connections.Connection:
    host = connect_host or target.host
    port = connect_port or target.port
    if target.ssh:
        route = f"经 SSH 隧道 {host}:{port} -> {target.host}:{target.port}"
    else:
        route = f"{target.host}:{target.port}"
    print(f"[连接] {target.label}: {target.database} @ {route}（仅只读）")
    try:
        return pymysql.connect(
            host=host,
            port=port,
            user=target.user,
            password=target.password,
            charset="utf8mb4",
            cursorclass=DictCursor,
            connect_timeout=10,
            read_timeout=180,
        )
    except pymysql.MySQLError as exc:
        _fail(f"连接 {target.label} 失败: {exc}")


def collect_snapshot(target: DbTarget) -> SchemaSnapshot:
    stack = ExitStack()
    try:
        connect_host, connect_port = target.host, target.port
        if target.ssh:
            connect_host = "127.0.0.1"
            connect_port = stack.enter_context(
                _ssh_local_forward(target.ssh, target.host, target.port)
            )
        conn = _connect(target, connect_host, connect_port)
        stack.callback(conn.close)
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION() AS version")
            version = _as_text(cur.fetchone()["version"]) or "unknown"

            cur.execute(
                "SELECT TABLE_NAME AS name, ENGINE AS engine, "
                "TABLE_COLLATION AS collation, TABLE_COMMENT AS comment, "
                "ROW_FORMAT AS row_format, CREATE_OPTIONS AS create_options "
                "FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA=%s AND TABLE_TYPE='BASE TABLE' ORDER BY TABLE_NAME",
                (target.database,),
            )
            table_rows = cur.fetchall()
            if not table_rows:
                _fail(f"库 {target.database} 中没有找到任何基础表，检查库名与连接权限")

            tables: dict[str, dict[str, Any]] = {}
            for row in table_rows:
                name = row["name"]
                tables[name] = {
                    "options": {
                        "engine": _norm_space(row["engine"]).lower(),
                        "collation": _norm_space(row["collation"]).lower(),
                        "row_format": _norm_space(row["row_format"]).upper(),
                        "comment": _as_text(row["comment"]) or "",
                        "create_options": _norm_space(row["create_options"]),
                    },
                    "columns": {},
                    "column_order": [],
                    "indexes": {},
                    "foreign_keys": {},
                    "checks": {},
                    "partitions": [],
                    "create_sql": "",
                }

            cur.execute(
                "SELECT TABLE_NAME AS table_name, COLUMN_NAME AS name, "
                "COLUMN_TYPE AS column_type, IS_NULLABLE AS nullable, "
                "COLUMN_DEFAULT AS default_value, EXTRA AS extra, "
                "COLUMN_COMMENT AS comment, CHARACTER_SET_NAME AS charset_name, "
                "COLLATION_NAME AS collation_name, "
                "GENERATION_EXPRESSION AS generation_expression "
                "FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA=%s ORDER BY TABLE_NAME, ORDINAL_POSITION",
                (target.database,),
            )
            for row in cur.fetchall():
                table = tables.get(row["table_name"])
                if table is None:
                    continue
                name = row["name"]
                charset = (_as_text(row["charset_name"]) or "").lower() or None
                collation = (_as_text(row["collation_name"]) or "").lower() or None
                generation = (_as_text(row["generation_expression"]) or "").strip() or None
                table["columns"][name] = {
                    "column_type": _normalize_column_type(row["column_type"]),
                    "nullable": row["nullable"] == "YES",
                    "default": _as_text(row["default_value"]),
                    "extra": _normalize_extra(row["extra"]),
                    "comment": _as_text(row["comment"]) or "",
                    "charset": charset,
                    "collation": collation,
                    "generation_expression": generation,
                }
                table["column_order"].append(name)

            # STATISTICS.EXPRESSION / IS_VISIBLE 只存在于较新的 MySQL 8。
            cur.execute(
                "SELECT COLUMN_NAME AS name FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA='information_schema' AND TABLE_NAME='STATISTICS'"
            )
            stat_columns = {str(row["name"]).upper() for row in cur.fetchall()}
            expression_select = (
                "EXPRESSION AS expression"
                if "EXPRESSION" in stat_columns
                else "NULL AS expression"
            )
            visible_select = (
                "IS_VISIBLE AS is_visible"
                if "IS_VISIBLE" in stat_columns
                else "'YES' AS is_visible"
            )
            cur.execute(
                "SELECT TABLE_NAME AS table_name, INDEX_NAME AS index_name, "
                "NON_UNIQUE AS non_unique, SEQ_IN_INDEX AS seq, "
                "COLUMN_NAME AS column_name, SUB_PART AS sub_part, "
                "INDEX_TYPE AS index_type, COLLATION AS collation, "
                "INDEX_COMMENT AS index_comment, "
                f"{expression_select}, {visible_select} "
                "FROM information_schema.STATISTICS "
                "WHERE TABLE_SCHEMA=%s ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX",
                (target.database,),
            )
            for row in cur.fetchall():
                table = tables.get(row["table_name"])
                if table is None:
                    continue
                index_name = row["index_name"]
                index = table["indexes"].setdefault(
                    index_name,
                    {
                        "non_unique": bool(row["non_unique"]),
                        "index_type": _norm_space(row["index_type"]).upper(),
                        "comment": _as_text(row["index_comment"]) or "",
                        "visible": str(row["is_visible"] or "YES").upper() != "NO",
                        "columns": [],
                    },
                )
                index["columns"].append(
                    {
                        "name": row["column_name"],
                        "sub_part": row["sub_part"],
                        "collation": (_as_text(row["collation"]) or "").upper() or None,
                        "expression": (_as_text(row["expression"]) or "").strip() or None,
                    }
                )

            cur.execute(
                "SELECT kcu.TABLE_NAME AS table_name, "
                "kcu.CONSTRAINT_NAME AS constraint_name, "
                "kcu.COLUMN_NAME AS column_name, "
                "kcu.REFERENCED_TABLE_SCHEMA AS ref_schema, "
                "kcu.REFERENCED_TABLE_NAME AS ref_table, "
                "kcu.REFERENCED_COLUMN_NAME AS ref_column, "
                "rc.UPDATE_RULE AS on_update, rc.DELETE_RULE AS on_delete, "
                "rc.MATCH_OPTION AS match_option "
                "FROM information_schema.KEY_COLUMN_USAGE kcu "
                "JOIN information_schema.REFERENTIAL_CONSTRAINTS rc "
                "ON rc.CONSTRAINT_SCHEMA=kcu.CONSTRAINT_SCHEMA "
                "AND rc.TABLE_NAME=kcu.TABLE_NAME "
                "AND rc.CONSTRAINT_NAME=kcu.CONSTRAINT_NAME "
                "WHERE kcu.TABLE_SCHEMA=%s AND kcu.REFERENCED_TABLE_NAME IS NOT NULL "
                "ORDER BY kcu.TABLE_NAME, kcu.CONSTRAINT_NAME, kcu.ORDINAL_POSITION",
                (target.database,),
            )
            for row in cur.fetchall():
                table = tables.get(row["table_name"])
                if table is None:
                    continue
                name = row["constraint_name"]
                ref_schema = _as_text(row["ref_schema"])
                if ref_schema == target.database:
                    ref_schema = "<self>"
                fk = table["foreign_keys"].setdefault(
                    name,
                    {
                        "columns": [],
                        "ref_schema": ref_schema,
                        "ref_table": row["ref_table"],
                        "ref_columns": [],
                        "on_update": _normalize_fk_rule(row["on_update"]),
                        "on_delete": _normalize_fk_rule(row["on_delete"]),
                        "match_option": _norm_space(row["match_option"]).upper(),
                    },
                )
                fk["columns"].append(row["column_name"])
                fk["ref_columns"].append(row["ref_column"])

            cur.execute(
                "SELECT 1 AS supported FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA='information_schema' "
                "AND TABLE_NAME='CHECK_CONSTRAINTS'"
            )
            if cur.fetchone():
                cur.execute(
                    "SELECT tc.TABLE_NAME AS table_name, "
                    "cc.CONSTRAINT_NAME AS constraint_name, "
                    "cc.CHECK_CLAUSE AS check_clause "
                    "FROM information_schema.CHECK_CONSTRAINTS cc "
                    "JOIN information_schema.TABLE_CONSTRAINTS tc "
                    "ON tc.CONSTRAINT_SCHEMA=cc.CONSTRAINT_SCHEMA "
                    "AND tc.CONSTRAINT_NAME=cc.CONSTRAINT_NAME "
                    "AND tc.CONSTRAINT_TYPE='CHECK' "
                    "WHERE cc.CONSTRAINT_SCHEMA=%s",
                    (target.database,),
                )
                for row in cur.fetchall():
                    table = tables.get(row["table_name"])
                    if table is None:
                        continue
                    name = row["constraint_name"]
                    table["checks"][name] = {
                        "clause": (_as_text(row["check_clause"]) or "").strip()
                    }

            cur.execute(
                "SELECT TABLE_NAME AS table_name, PARTITION_NAME AS partition_name, "
                "SUBPARTITION_NAME AS subpartition_name, "
                "PARTITION_METHOD AS partition_method, "
                "SUBPARTITION_METHOD AS subpartition_method, "
                "PARTITION_EXPRESSION AS partition_expression, "
                "PARTITION_DESCRIPTION AS partition_description "
                "FROM information_schema.PARTITIONS "
                "WHERE TABLE_SCHEMA=%s AND PARTITION_NAME IS NOT NULL "
                "ORDER BY TABLE_NAME, PARTITION_ORDINAL_POSITION, "
                "SUBPARTITION_ORDINAL_POSITION",
                (target.database,),
            )
            for row in cur.fetchall():
                table = tables.get(row["table_name"])
                if table is None:
                    continue
                table["partitions"].append(
                    {
                        "name": row["partition_name"],
                        "subpartition": row["subpartition_name"],
                        "method": _norm_space(row["partition_method"]).upper(),
                        "submethod": _norm_space(row["subpartition_method"]).upper(),
                        "expression": (_as_text(row["partition_expression"]) or "").strip(),
                        "description": (_as_text(row["partition_description"]) or "").strip(),
                    }
                )

            for name, table in tables.items():
                cur.execute(
                    f"SHOW CREATE TABLE "
                    f"{_quote_ident(target.database)}.{_quote_ident(name)}"
                )
                row = cur.fetchone() or {}
                create_sql = next(
                    (value for key, value in row.items() if str(key).lower() == "create table"),
                    None,
                )
                if not create_sql:
                    _fail(f"无法通过 SHOW CREATE TABLE 读取表 {name!r}")
                table["create_sql"] = create_sql.rstrip().rstrip(";") + ";"
    except pymysql.MySQLError as exc:
        _fail(f"读取 {target.label} 结构失败: {exc}")
    finally:
        # 先关闭 MySQL 连接（后注册的 callback），再关闭 SSH 隧道。
        stack.close()

    print(f"[完成] {target.label}: MySQL {version}，{len(tables)} 张表")
    return SchemaSnapshot(
        label=target.label,
        database=target.database,
        version=version,
        source=target.source,
        tables=tables,
    )


def _compare_fields(
    changes: list[Difference],
    table: str,
    category: str,
    object_name: str,
    record_a: dict[str, Any],
    record_b: dict[str, Any],
    fields: tuple[tuple[str, str], ...],
) -> None:
    for key, label in fields:
        if record_a.get(key) != record_b.get(key):
            changes.append(
                Difference(
                    table=table,
                    category=category,
                    object_name=object_name,
                    field=label,
                    a=record_a.get(key),
                    b=record_b.get(key),
                )
            )


def _index_for_comparison(
    index: dict[str, Any], *, ignore_direction: bool
) -> dict[str, Any]:
    """跨 5.7/8.0 比较时去除索引方向噪音，不修改采集到的原始快照。"""
    if not ignore_direction:
        return index
    comparable = dict(index)
    comparable["columns"] = [
        {**column, "collation": "A"}
        if column.get("collation") in {"A", "D"}
        else dict(column)
        for column in index.get("columns", [])
    ]
    return comparable


def compare_snapshots(a: SchemaSnapshot, b: SchemaSnapshot) -> CompareResult:
    tables_a, tables_b = a.tables, b.tables
    # MySQL 5.7 解析 DESC 但忽略它，STATISTICS.COLLATION 始终为 A。
    ignore_index_direction = a.version.startswith("5.7") or b.version.startswith("5.7")
    only_a = sorted(set(tables_a) - set(tables_b))
    only_b = sorted(set(tables_b) - set(tables_a))
    changes: list[Difference] = []

    for table_name in sorted(set(tables_a) & set(tables_b)):
        table_a = tables_a[table_name]
        table_b = tables_b[table_name]

        _compare_fields(
            changes, table_name, "表选项", "", table_a["options"], table_b["options"],
            _OPTION_FIELDS,
        )

        columns_a = table_a["columns"]
        columns_b = table_b["columns"]
        for name in sorted(set(columns_a) - set(columns_b)):
            changes.append(
                Difference(table_name, "列", name, "完整定义", columns_a[name], _MISSING)
            )
        for name in sorted(set(columns_b) - set(columns_a)):
            changes.append(
                Difference(table_name, "列", name, "完整定义", _MISSING, columns_b[name])
            )
        for name in sorted(set(columns_a) & set(columns_b)):
            _compare_fields(
                changes, table_name, "列", name, columns_a[name], columns_b[name],
                _COLUMN_FIELDS,
            )

        # 不比较物理列顺序：历史 ADD COLUMN 路径可能不同，而业务 SQL 均使用显式列名；
        # 为消除这种差异重建生产表没有实际收益。

        indexes_a = table_a["indexes"]
        indexes_b = table_b["indexes"]
        for name in sorted(set(indexes_a) - set(indexes_b)):
            changes.append(
                Difference(table_name, "索引", name, "完整定义", indexes_a[name], _MISSING)
            )
        for name in sorted(set(indexes_b) - set(indexes_a)):
            changes.append(
                Difference(table_name, "索引", name, "完整定义", _MISSING, indexes_b[name])
            )
        for name in sorted(set(indexes_a) & set(indexes_b)):
            _compare_fields(
                changes,
                table_name,
                "索引",
                name,
                _index_for_comparison(
                    indexes_a[name], ignore_direction=ignore_index_direction
                ),
                _index_for_comparison(
                    indexes_b[name], ignore_direction=ignore_index_direction
                ),
                _INDEX_FIELDS,
            )

        fks_a = table_a["foreign_keys"]
        fks_b = table_b["foreign_keys"]
        for name in sorted(set(fks_a) - set(fks_b)):
            changes.append(
                Difference(table_name, "外键", name, "完整定义", fks_a[name], _MISSING)
            )
        for name in sorted(set(fks_b) - set(fks_a)):
            changes.append(
                Difference(table_name, "外键", name, "完整定义", _MISSING, fks_b[name])
            )
        for name in sorted(set(fks_a) & set(fks_b)):
            _compare_fields(
                changes, table_name, "外键", name, fks_a[name], fks_b[name], _FK_FIELDS
            )

        checks_a = table_a["checks"]
        checks_b = table_b["checks"]
        for name in sorted(set(checks_a) - set(checks_b)):
            changes.append(
                Difference(table_name, "CHECK", name, "约束表达式", checks_a[name], _MISSING)
            )
        for name in sorted(set(checks_b) - set(checks_a)):
            changes.append(
                Difference(table_name, "CHECK", name, "约束表达式", _MISSING, checks_b[name])
            )
        for name in sorted(set(checks_a) & set(checks_b)):
            if checks_a[name] != checks_b[name]:
                changes.append(
                    Difference(
                        table_name, "CHECK", name, "约束表达式",
                        checks_a[name].get("clause"), checks_b[name].get("clause"),
                    )
                )

        if table_a["partitions"] != table_b["partitions"]:
            changes.append(
                Difference(
                    table_name, "分区", "", "分区定义",
                    table_a["partitions"], table_b["partitions"],
                )
            )

    return CompareResult(
        only_a=only_a,
        only_b=only_b,
        changes=changes,
        common_count=len(set(tables_a) & set(tables_b)),
    )


def render_schema_sql(snapshot: SchemaSnapshot, generated_at: str) -> str:
    lines = [
        "-- 数据库表结构只读快照（由 scripts/export_prod_schema.py 生成）",
        f"-- 环境: {snapshot.label}",
        f"-- 来源: {snapshot.source}",
        f"-- 数据库: {snapshot.database}; MySQL: {snapshot.version}",
        f"-- 生成时间: {generated_at}",
        "-- 警告: 含 DROP TABLE，禁止导入任何生产库；仅供结构审阅或重建测试库。",
        "SET NAMES utf8mb4;",
        "SET FOREIGN_KEY_CHECKS=0;",
        "",
    ]
    for name in sorted(snapshot.tables):
        lines.append(f"DROP TABLE IF EXISTS {_quote_ident(name)};")
    lines.append("")
    for name in sorted(snapshot.tables):
        lines.append(snapshot.tables[name]["create_sql"])
        lines.append("")
    lines.append("SET FOREIGN_KEY_CHECKS=1;")
    return "\n".join(lines) + "\n"


def _code(value: Any) -> str:
    return f"<code>{html.escape(str(value))}</code>"


def _format_value(value: Any) -> str:
    if value is _MISSING:
        return "（不存在）"
    if value is None:
        text = "NULL"
    elif value is True:
        text = "true"
    elif value is False:
        text = "false"
    elif isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    else:
        text = str(value)
    if text == "":
        text = '""（空字符串）'
    text = text.replace("\r", "\\r").replace("\n", "\\n")
    return _code(text)


def render_multi_report(
    comparisons: list[tuple[SchemaSnapshot, SchemaSnapshot, CompareResult]],
    generated_at: str,
) -> str:
    has_differences = any(result.has_differences for _, _, result in comparisons)
    conclusion = "**不一致**" if has_differences else "**一致**"
    snapshots: dict[str, SchemaSnapshot] = {}
    for a, b, _ in comparisons:
        snapshots.setdefault(a.label, a)
        snapshots.setdefault(b.label, b)

    lines = [
        "# 数据库表结构一致性报告",
        "",
        f"- 生成时间: {generated_at}",
        f"- 结论: {conclusion}",
    ]
    for snapshot in snapshots.values():
        lines.append(
            f"- {snapshot.label}: 数据库 {_code(snapshot.database)}，"
            f"MySQL {_code(snapshot.version)}，{len(snapshot.tables)} 张基础表，"
            f"来源 {_code(snapshot.source)}"
        )
    lines.extend(
        [
            "",
            "## 比较口径",
            "",
            "- 比较表选项、列定义、索引、外键、CHECK 和分区。",
            "- 忽略 AUTO_INCREMENT 当前值、整数显示宽度（保留 tinyint(1)）、"
            "MySQL 8 的 DEFAULT_GENERATED 标记，以及外键 NO ACTION/RESTRICT 的等价写法。",
            "- 不比较物理列顺序（历史加列路径可能不同，不影响显式列名 SQL）；"
            "跨 MySQL 5.7 比较时忽略索引 A/D 方向元数据（5.7 会忽略 DESC）。",
            "- 不忽略排序规则、字符集、默认值、注释、生成表达式等实质定义。",
            "- 不比较视图、触发器、存储过程、事件、账号权限和表内数据。"
            f"完整原始 DDL 见同目录 {len(snapshots)} 份 schema SQL。",
            "",
            "## 汇总",
            "",
            "| 比较组合 | 仅前者表 | 仅后者表 | 定义不同共同表 | 差异条目 | 一致共同表 |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for a, b, result in comparisons:
        lines.append(
            f"| {a.label} ↔ {b.label} | {len(result.only_a)} | {len(result.only_b)} | "
            f"{len(result.changed_tables)} | {len(result.changes)} | "
            f"{result.identical_count} |"
        )

    if not has_differences:
        lines.extend(["", "所有比较组合在上述比较口径下均未发现结构差异。"])
        return "\n".join(lines) + "\n"

    for a, b, result in comparisons:
        lines.extend(["", f"## {a.label} ↔ {b.label}", ""])
        if not result.has_differences:
            lines.append("该组合没有发现结构差异。")
            continue

        if result.only_a:
            lines.extend(["", f"### 仅{a.label}存在的表（{len(result.only_a)}）", ""])
            lines.extend(f"- {_code(name)}" for name in result.only_a)
        if result.only_b:
            lines.extend(["", f"### 仅{b.label}存在的表（{len(result.only_b)}）", ""])
            lines.extend(f"- {_code(name)}" for name in result.only_b)

        if result.changes:
            lines.extend(
                ["", f"### 共同表差异（{len(result.changed_tables)} 张）", ""]
            )
            by_table: dict[str, list[Difference]] = {}
            for change in result.changes:
                by_table.setdefault(change.table, []).append(change)

            for table_name in sorted(by_table):
                lines.extend(["", f"#### 表 {_code(table_name)}", ""])
                for change in by_table[table_name]:
                    subject = change.category
                    if change.object_name:
                        subject += f" {_code(change.object_name)}"
                    lines.append(
                        f"- **{subject} · {change.field}**："
                        f"{a.label} {_format_value(change.a)}；"
                        f"{b.label} {_format_value(change.b)}"
                    )

    lines.extend(
        [
            "",
            "---",
            "",
            "请逐项确认差异是否来自尚未在任一环境执行的迁移；"
            "不要直接把含 DROP TABLE 的快照导入生产库。",
        ]
    )
    return "\n".join(lines) + "\n"


def render_report(
    a: SchemaSnapshot,
    b: SchemaSnapshot,
    result: CompareResult,
    generated_at: str,
) -> str:
    """保留双库报告入口；三库模式使用 render_multi_report。"""
    return render_multi_report([(a, b, result)], generated_at)


def _write_text(path: Path, content: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
    except OSError as exc:
        _fail(f"写入 {_display_path(path)} 失败: {exc}")


def _resolve_saas_env(args: argparse.Namespace) -> Path:
    if args.saas_env:
        return Path(args.saas_env)
    if DEFAULT_SAAS_ENV.is_file():
        return DEFAULT_SAAS_ENV
    if DEFAULT_SAAS_ENV_LOWER.is_file():
        return DEFAULT_SAAS_ENV_LOWER
    _fail(
        "找不到 SaaS 环境文件: "
        f"{_display_path(DEFAULT_SAAS_ENV)} 或 {_display_path(DEFAULT_SAAS_ENV_LOWER)}"
    )


def _apply_saas_ssh_config(target: DbTarget, args: argparse.Namespace) -> DbTarget:
    """叠加本地 SSH 配置；默认读取被 .gitignore 忽略的 schema_export.local.env。"""
    if args.no_saas_ssh:
        return replace(target, ssh=None)

    path = Path(args.saas_ssh_env) if args.saas_ssh_env else DEFAULT_SAAS_SSH_ENV
    values = _read_env_values(path, required=args.saas_ssh_env is not None)
    for key in ("HOST", "PORT", "USER", "PASSWORD", "KEY_FILE"):
        env_name = f"SAAS_SSH_{key}"
        value = os.getenv(env_name)
        if value:
            values[f"SAAS_SSH_{key}"] = value

    source = _display_path(path)
    ssh = _parse_ssh_config(values, source, "SAAS_SSH")
    if ssh is None:
        ssh = _parse_ssh_config(values, source, "MYSQL_SSH")
    return replace(target, ssh=ssh) if ssh is not None else target


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="只读导出大前台/京东云 SaaS/测试库结构并生成差异报告",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--confirm-prod",
        action="store_true",
        help="确认明知这是连接生产/测试库做只读导出",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="存在结构差异时退出码为 1（默认只生成报告并返回 0）",
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help=f"多库模式输出目录（默认 {_display_path(DEFAULT_OUTPUT_DIR)}）",
    )
    parser.add_argument("--bigfrontend-env", default=None, help="大前台 env 文件")
    parser.add_argument("--saas-env", default=None, help="SaaS env 文件")
    parser.add_argument(
        "--test-env",
        default=None,
        help=f"测试库 env 文件（默认 {_display_path(DEFAULT_TEST_ENV)}）",
    )
    parser.add_argument(
        "--skip-test-db",
        action="store_true",
        help="只导出并比较两套生产库，不读取测试库",
    )
    parser.add_argument(
        "--saas-ssh-env",
        default=None,
        help=f"SaaS 跳板机配置文件（默认 {_display_path(DEFAULT_SAAS_SSH_ENV)}，存在时自动读取）",
    )
    parser.add_argument(
        "--no-saas-ssh",
        action="store_true",
        help="直连 SaaS 数据库，不使用跳板机（适用于已在可直连内网运行时）",
    )

    single = parser.add_argument_group("单库兼容模式")
    single.add_argument("--env-file", default=None, help="只导出该 env 文件对应的库")
    single.add_argument("--name", default=None, help="快照环境名称")
    single.add_argument(
        "--output",
        default=None,
        help=f"单库 DDL 输出路径（默认 {_display_path(DEFAULT_SINGLE_OUTPUT)}）",
    )
    single.add_argument("--db", default=None, help="覆盖数据库名")
    single.add_argument("--host", default=None, help="覆盖 MySQL host")
    single.add_argument("--port", type=int, default=None, help="覆盖 MySQL port")
    single.add_argument("--user", default=None, help="覆盖 MySQL user")
    single.add_argument(
        "--password",
        default=None,
        help="覆盖密码；不推荐在命令行直接传（会进入 shell 历史）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if not args.confirm_prod:
        _fail("必须显式加 --confirm-prod（你是要连生产/测试库做只读导出，请确认）")

    single_mode = any(
        value is not None
        for value in (
            args.env_file,
            args.output,
            args.db,
            args.host,
            args.port,
            args.user,
            args.password,
        )
    )

    if single_mode:
        target = _single_target(args)
        snapshot = collect_snapshot(target)
        output = Path(args.output) if args.output else DEFAULT_SINGLE_OUTPUT
        generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _write_text(output, render_schema_sql(snapshot, generated_at))
        print(f"[导出] {len(snapshot.tables)} 张表 -> {_display_path(output)}")
        print("[提醒] 只读操作完成；快照含 DROP TABLE，请勿导入生产库。")
        return 0

    big_path = Path(args.bigfrontend_env) if args.bigfrontend_env else DEFAULT_BIGFRONTEND_ENV
    saas_path = _resolve_saas_env(args)
    big_target = _target_from_env_file("大前台", big_path)
    saas_target = _target_from_env_file("京东云 SaaS", saas_path)
    saas_target = _apply_saas_ssh_config(saas_target, args)
    test_target = None
    if not args.skip_test_db:
        test_path = Path(args.test_env) if args.test_env else DEFAULT_TEST_ENV
        if args.test_env is None and not test_path.is_file():
            _fail(
                f"找不到测试库环境文件: {_display_path(test_path)}；"
                "请创建该文件，或用 --test-env 指定，或加 --skip-test-db 仅比较生产库"
            )
        test_target = _target_from_env_file("测试库", test_path, allow_test=True)

    big_snapshot = collect_snapshot(big_target)
    saas_snapshot = collect_snapshot(saas_target)
    test_snapshot = collect_snapshot(test_target) if test_target is not None else None

    comparisons = [(big_snapshot, saas_snapshot, compare_snapshots(big_snapshot, saas_snapshot))]
    if test_snapshot is not None:
        comparisons.extend(
            [
                (
                    big_snapshot,
                    test_snapshot,
                    compare_snapshots(big_snapshot, test_snapshot),
                ),
                (
                    saas_snapshot,
                    test_snapshot,
                    compare_snapshots(saas_snapshot, test_snapshot),
                ),
            ]
        )
    has_differences = any(result.has_differences for _, _, result in comparisons)
    generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    output_dir = Path(args.output_dir)
    big_output = output_dir / "schema_bigfrontend.sql"
    saas_output = output_dir / "schema_saas.sql"
    test_output = output_dir / "schema_test.sql"
    report_output = output_dir / "schema_diff_report.md"

    _write_text(big_output, render_schema_sql(big_snapshot, generated_at))
    _write_text(saas_output, render_schema_sql(saas_snapshot, generated_at))
    if test_snapshot is not None:
        _write_text(test_output, render_schema_sql(test_snapshot, generated_at))
    _write_text(
        report_output,
        render_multi_report(comparisons, generated_at),
    )

    print(f"[导出] 大前台 DDL -> {_display_path(big_output)}")
    print(f"[导出] SaaS DDL   -> {_display_path(saas_output)}")
    if test_snapshot is not None:
        print(f"[导出] 测试库 DDL -> {_display_path(test_output)}")
    print(f"[比对] 报告       -> {_display_path(report_output)}")
    for a, b, result in comparisons:
        if result.has_differences:
            print(
                f"[比对] {a.label} vs {b.label} 不一致: "
                f"仅前者 {len(result.only_a)} 张，仅后者 {len(result.only_b)} 张，"
                f"共同表定义差异 {len(result.changed_tables)} 张，"
                f"差异条目 {len(result.changes)} 条。"
            )
        else:
            print(
                f"[比对] {a.label} vs {b.label} 一致: "
                f"{result.identical_count} 张共同表结构无实质差异。"
            )
    if has_differences:
        if args.check:
            print("[比对] --check: 至少一组存在差异，退出码 1。")
            return 1
    print("[提醒] 只读操作完成；快照均含 DROP TABLE，请勿导入生产库。")
    return 0


if __name__ == "__main__":
    load_dotenv(BASE_DIR / ".env")
    raise SystemExit(main())
