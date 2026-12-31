"""账号级首页布局的持久化访问。"""

from __future__ import annotations

import json
from typing import Any

import pymysql

from backend.repositories.base import BaseRepository, RepositoryError, serialize_row


class HomeLayoutConflictError(RepositoryError):
    """首页布局不存在或 revision 已变化。"""

    status_code = 409


class WorkbenchHomeRepository(BaseRepository):
    """每账号一行，以 revision 实现首页布局的乐观并发控制。"""

    @staticmethod
    def _select(cursor: Any, owner_username: str) -> dict[str, Any] | None:
        """读取账号自己的首页偏好和修订号，后续保存时用修订号检查并发更新。"""
        cursor.execute(
            """SELECT config_json, revision, updated_at
               FROM workbench_home_layouts WHERE owner_username = %s""",
            (owner_username,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        serialized = serialize_row(row) or {}
        return {
            "config": serialized["config_json"],
            "revision": int(serialized["revision"]),
            "updated_at": serialized["updated_at"],
        }

    def get(self, owner_username: str) -> dict[str, Any] | None:
        """读取布局；未初始化时返回 None，且不发起任何写操作。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                return self._select(cursor, owner_username)

    def save(
        self,
        owner_username: str,
        *,
        expected_revision: int,
        config: dict[str, Any],
    ) -> dict[str, Any]:
        """按 expected_revision 首次插入或条件更新，并同事务回查结果。"""
        config_json = json.dumps(config, ensure_ascii=False, separators=(",", ":"))
        with self._connection() as conn:
            with conn.cursor() as cursor:
                if expected_revision == 0:
                    try:
                        cursor.execute(
                            """INSERT INTO workbench_home_layouts
                                 (owner_username, config_json, revision)
                               VALUES (%s, %s, 1)""",
                            (owner_username, config_json),
                        )
                    except pymysql.err.IntegrityError as exc:
                        if exc.args and exc.args[0] == 1062:
                            raise HomeLayoutConflictError(
                                "首页布局已初始化，请刷新后重试"
                            ) from exc
                        raise
                else:
                    affected = cursor.execute(
                        """UPDATE workbench_home_layouts
                           SET config_json = %s, revision = %s
                           WHERE owner_username = %s AND revision = %s""",
                        (
                            config_json,
                            expected_revision + 1,
                            owner_username,
                            expected_revision,
                        ),
                    )
                    if affected == 0:
                        raise HomeLayoutConflictError("首页布局版本已变化，请刷新后重试")
                result = self._select(cursor, owner_username)
                if result is None:
                    raise RuntimeError("首页布局写入后回查失败")
            conn.commit()
        return result
