"""按用户保存关注标的和排序，隔离不同账号的关注列表。"""

from __future__ import annotations

import json
import uuid
from typing import Any, Literal

from backend.repositories.base import serialize_row
from backend.repositories.workbench_repository import (
    WorkbenchNotFoundError,
    WorkbenchRepository,
)

WatchlistObjectType = Literal["news", "event", "factor", "asset", "instrument", "macro_signal"]


def _row_metadata(row: dict[str, Any]) -> dict[str, Any]:
    """将 ``metadata_json`` 列重命名为 ``metadata`` 并保证为结构。

    ``serialize_row`` 已把 JSON 字符串解析为结构，此处仅做键名迁移；
    对残留字符串（极少见的非法 JSON）再兜底解析一次。
    """
    metadata = row.pop("metadata_json", None) or {}
    return json.loads(metadata) if isinstance(metadata, str) else metadata


class WatchlistRepository(WorkbenchRepository):
    """个人多资产研究关注列表的增删查。"""

    def list_items(
        self,
        username: str,
        *,
        asset_type: str | None = None,
        object_type: WatchlistObjectType | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        """读取用户关注项及相关状态，按固定条件过滤并保持展示顺序。"""
        conditions = ["owner_username = %s", "deleted_at IS NULL"]
        params: list[Any] = [username]
        if asset_type:
            conditions.append("asset_type = %s")
            params.append(asset_type)
        if object_type:
            conditions.append("object_type = %s")
            params.append(object_type)
        if search:
            conditions.append("(title LIKE %s OR object_id LIKE %s OR instrument_id LIKE %s)")
            term = f"%{search}%"
            params.extend((term, term, term))
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""SELECT * FROM workbench_watchlist_items
                        WHERE {' AND '.join(conditions)}
                        ORDER BY updated_at DESC, id DESC""",  # noqa: S608 -- 只拼接预定义的 SQL 条件
                    tuple(params),
                )
                rows = cursor.fetchall()
        for row in rows:
            row["metadata"] = _row_metadata(row)
        return [serialize_row(row) or {} for row in rows]

    def add_item(
        self,
        username: str,
        object_type: WatchlistObjectType,
        object_id: str,
        title: str,
        source_url: str | None,
        metadata: dict[str, Any],
        asset_type: str | None = None,
        instrument_id: str | None = None,
        object_version: str | None = None,
        reference_type: str | None = None,
        reference_id: str | None = None,
    ) -> dict[str, Any]:
        """按用户和关注目标新增或复用关注项，返回数据库记录的最终状态。"""
        item_id = str(uuid.uuid4())
        metadata_json = json.dumps(metadata, ensure_ascii=False, separators=(",", ":"))
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO workbench_watchlist_items
                         (id, owner_username, object_type, object_id, title, source_url, metadata_json,
                          asset_type, instrument_id, object_version, reference_type, reference_id)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                       ON DUPLICATE KEY UPDATE
                         title = VALUES(title), source_url = VALUES(source_url),
                         metadata_json = VALUES(metadata_json), deleted_at = NULL,
                         asset_type = VALUES(asset_type), instrument_id = VALUES(instrument_id),
                         object_version = VALUES(object_version), reference_type = VALUES(reference_type),
                         reference_id = VALUES(reference_id),
                         updated_at = CURRENT_TIMESTAMP(6)""",
                    (
                        item_id, username, object_type, object_id, title, source_url, metadata_json,
                        asset_type, instrument_id, object_version, reference_type, reference_id,
                    ),
                )
                cursor.execute(
                    """SELECT * FROM workbench_watchlist_items
                       WHERE owner_username = %s AND object_type = %s AND object_id = %s""",
                    (username, object_type, object_id),
                )
                row = cursor.fetchone()
            conn.commit()
        row["metadata"] = _row_metadata(row)
        return serialize_row(row) or {}

    def remove_item(self, username: str, item_id: str) -> dict[str, bool]:
        """在用户范围内移除指定关注项，保留其他用户对同一目标的关注。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """UPDATE workbench_watchlist_items
                       SET deleted_at = CURRENT_TIMESTAMP(6), updated_at = CURRENT_TIMESTAMP(6)
                       WHERE id = %s AND owner_username = %s AND deleted_at IS NULL""",
                    (item_id, username),
                )
                if cursor.rowcount != 1:
                    raise WorkbenchNotFoundError("关注项不存在或无权操作")
            conn.commit()
        return {"deleted": True}
