"""管理仓储连接和回滚，统一处理行序列化、业务异常和回收站操作。"""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any, ClassVar, Iterator

from backend.common.database import get_repo_connection


def serialize_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """将 DictCursor 行转换为可 JSON 化字典。

    - ``date`` / ``datetime`` → ISO 字符串
    - ``*_json`` 列（字符串）→ 尝试反序列化为结构
    """
    if row is None:
        return None
    result: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, (date, datetime)):
            result[key] = value.isoformat()
        elif key.endswith("_json") and isinstance(value, str):
            try:
                result[key] = json.loads(value)
            except json.JSONDecodeError:
                result[key] = value
        else:
            result[key] = value
    return result


def json_default(value: Any) -> str:
    """``json.dumps`` 的 ``default`` 钩子：``date`` / ``datetime`` 序列化为 ISO 字符串。"""
    return value.isoformat() if isinstance(value, (date, datetime)) else str(value)


class RepositoryError(Exception):
    """各仓储用状态码标明业务错误，路由层将其统一转换为 HTTP 响应。"""

    status_code: int = 400


class ExecutionLeaseError(RepositoryError):
    """执行租约已失效，禁止旧执行器覆盖新结果。"""

    status_code = 409


class BaseRepository:
    """共享仓储连接，业务操作自行提交，异常退出时统一回滚。"""

    @classmethod
    def from_environment(cls) -> "BaseRepository":
        return cls()

    @contextmanager
    def _connection(self) -> Iterator[Any]:
        with get_repo_connection() as connection:
            try:
                yield connection
            except BaseException:
                connection.rollback()
                raise


class RecycleBinMixin:
    """按用户隔离回收站记录，统一执行软删除、恢复和永久删除。

    子类指定表名、列表列名、时间表达式和错误类型，声明哪些任务状态禁止删除。
    恢复记录时可通过 recycle_restore_suffix 同步更新业务字段，再按 recycle_getter 回查。
    """

    recycle_table: ClassVar[str]
    recycle_now: ClassVar[str] = "CURRENT_TIMESTAMP(6)"
    recycle_restore_suffix: ClassVar[str] = ""
    recycle_list_columns: ClassVar[tuple[str, ...]]
    recycle_in_flight: ClassVar[frozenset[str]] = frozenset()
    recycle_not_found: ClassVar[type[Exception]] = RuntimeError
    recycle_conflict: ClassVar[type[Exception]] = RuntimeError
    recycle_not_found_msg: ClassVar[str]
    recycle_in_flight_msg: ClassVar[str]
    recycle_not_in_trash_msg: ClassVar[str]
    recycle_restore_miss_msg: ClassVar[str]
    recycle_getter: ClassVar[str] = "get_task"

    def list_deleted_tasks(self, owner_username: str, limit: int = 100) -> list[dict[str, Any]]:
        columns = ", ".join(self.recycle_list_columns)
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""SELECT {columns} FROM {self.recycle_table}
                         WHERE owner_username = %s AND deleted_at IS NOT NULL
                         ORDER BY deleted_at DESC, id DESC LIMIT %s""",
                    (owner_username, limit),
                )
                rows = cursor.fetchall()
        return [serialize_row(row) or {} for row in rows]

    def soft_delete_task(self, owner_username: str, task_id: Any) -> dict[str, bool]:
        """加锁核对任务归属和运行状态，允许删除时仅写入回收站时间。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""SELECT status FROM {self.recycle_table}
                         WHERE id = %s AND owner_username = %s AND deleted_at IS NULL FOR UPDATE""",
                    (task_id, owner_username),
                )
                item = cursor.fetchone()
                if not item:
                    raise self.recycle_not_found(self.recycle_not_found_msg)
                if item["status"] in self.recycle_in_flight:
                    raise self.recycle_conflict(self.recycle_in_flight_msg)
                cursor.execute(
                    f"""UPDATE {self.recycle_table}
                         SET deleted_at = {self.recycle_now}
                         WHERE id = %s AND owner_username = %s""",
                    (task_id, owner_username),
                )
            conn.commit()
        return {"deleted": True}

    def restore_task(self, owner_username: str, task_id: Any) -> dict[str, Any]:
        """仅恢复当前用户已删除的任务，并回查恢复后的完整记录。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""UPDATE {self.recycle_table}
                         SET deleted_at = NULL{self.recycle_restore_suffix}
                         WHERE id = %s AND owner_username = %s AND deleted_at IS NOT NULL""",
                    (task_id, owner_username),
                )
                restored = cursor.rowcount == 1
            conn.commit()
        if not restored:
            raise self.recycle_not_found(self.recycle_not_in_trash_msg)
        record = getattr(self, self.recycle_getter)(owner_username, task_id)
        if not record:
            raise RuntimeError(self.recycle_restore_miss_msg)
        return record

    def permanently_delete_task(self, owner_username: str, task_id: Any) -> dict[str, bool]:
        """仅永久删除已进入当前用户回收站的指定任务。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""DELETE FROM {self.recycle_table}
                         WHERE id = %s AND owner_username = %s AND deleted_at IS NOT NULL""",
                    (task_id, owner_username),
                )
                deleted = cursor.rowcount == 1
            conn.commit()
        if not deleted:
            raise self.recycle_not_found(self.recycle_not_in_trash_msg)
        return {"deleted": True}

    def permanently_delete_all_deleted_tasks(self, owner_username: str) -> int:
        """只清空当前账号已移入回收站的任务，返回实际删除条数。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                deleted = cursor.execute(
                    f"""DELETE FROM {self.recycle_table}
                         WHERE owner_username = %s AND deleted_at IS NOT NULL""",
                    (owner_username,),
                )
            conn.commit()
        return int(deleted)
