"""工作台项目、会话与消息持久化。"""

from __future__ import annotations

import base64
import json
import uuid
from datetime import date, datetime
from typing import Any

from backend.repositories.base import BaseRepository, RepositoryError, serialize_row


class WorkbenchNotFoundError(RepositoryError):
    """资源不存在或当前用户无权访问。"""

    status_code = 404


class WorkbenchPermissionError(RepositoryError):
    """当前用户缺少写入权限。"""

    status_code = 403


class WorkbenchConflictError(RepositoryError):
    """会话状态或幂等键冲突。"""

    status_code = 409


class WorkbenchCursorError(RepositoryError):
    """分页游标格式无效。"""

    status_code = 400


def _encode_cursor(sort_value: Any, item_id: str) -> str:
    if isinstance(sort_value, (datetime, date)):
        sort_value = sort_value.isoformat()
    raw = json.dumps([sort_value, item_id], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _decode_cursor(cursor: str | None) -> tuple[str, str] | None:
    """解析复合分页游标并校验结构，把格式错误统一映射为无效游标。"""
    if not cursor:
        return None
    try:
        value = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode())
        if not isinstance(value, list) or len(value) != 2 or not all(isinstance(item, str) for item in value):
            raise ValueError
        return value[0], value[1]
    except ValueError as exc:
        raise WorkbenchCursorError("分页游标无效") from exc


class WorkbenchRepository(BaseRepository):
    """管理工作台的项目和会话，并按成员角色校验读写权限。"""

    @staticmethod
    def _is_project_manager(role: str | None) -> bool:
        """兼容迁移执行前仍存储为 owner 的项目。"""
        return role in {"manager", "owner"}

    @staticmethod
    def _is_project_editor(role: str | None) -> bool:
        """旧 viewer 会由迁移转成 editor；迁移前按新编辑者权限处理。"""
        return role in {"editor", "viewer"}

    @staticmethod
    def _project_for_user(cursor, username: str, project_id: str) -> dict[str, Any] | None:
        cursor.execute(
            """SELECT p.*, pm.role
               FROM workbench_projects p
               INNER JOIN workbench_project_members pm ON pm.project_id = p.id
               WHERE p.id = %s AND pm.username = %s AND p.deleted_at IS NULL""",
            (project_id, username),
        )
        project = cursor.fetchone()
        if project and project.get("role") == "owner":
            project["role"] = "manager"
        elif project and project.get("role") == "viewer":
            project["role"] = "editor"
        return project

    @staticmethod
    def _conversation_for_user(cursor, username: str, conversation_id: str) -> dict[str, Any] | None:
        """联合会话所有权和项目成员角色判断可见性，为后续操作补充项目权限。"""
        cursor.execute(
            """SELECT c.*, pm.role AS project_role
               FROM workbench_conversations c
               LEFT JOIN workbench_project_members pm
                 ON pm.project_id = c.project_id AND pm.username = %s
               WHERE c.id = %s
                 AND c.deleted_at IS NULL
                 AND ((c.project_id IS NULL AND c.owner_username = %s)
                      OR (c.project_id IS NOT NULL AND
                          pm.role IN ('manager', 'owner', 'editor', 'viewer') AND
                          (pm.role IN ('manager', 'owner') OR c.owner_username = %s)))""",
            (username, conversation_id, username, username),
        )
        conversation = cursor.fetchone()
        if conversation and conversation.get("project_id"):
            role = conversation.get("project_role")
            if not (
                WorkbenchRepository._is_project_manager(role)
                or WorkbenchRepository._is_project_editor(role)
            ):
                return None
        if conversation and conversation.get("project_role") == "owner":
            conversation["project_role"] = "manager"
        elif conversation and conversation.get("project_role") == "viewer":
            conversation["project_role"] = "editor"
        return conversation

    @staticmethod
    def _require_project_write(project: dict[str, Any]) -> None:
        if not WorkbenchRepository._is_project_manager(project.get("role")):
            raise WorkbenchPermissionError("只有项目管理者可以修改项目设置")

    @staticmethod
    def _require_project_conversation_create(project: dict[str, Any]) -> None:
        role = project.get("role")
        if not (
            WorkbenchRepository._is_project_manager(role)
            or WorkbenchRepository._is_project_editor(role)
        ):
            raise WorkbenchPermissionError("当前用户没有创建项目会话的权限")

    @staticmethod
    def _require_conversation_write(conversation: dict[str, Any], username: str) -> None:
        """区分项目查看权限和会话写入权限，管理者不能代替其他成员续写对话。"""
        if conversation.get("project_id"):
            role = conversation.get("project_role")
            if not (
                WorkbenchRepository._is_project_manager(role)
                or WorkbenchRepository._is_project_editor(role)
            ):
                raise WorkbenchPermissionError("当前用户没有项目会话写入权限")
            if conversation.get("owner_username") != username:
                raise WorkbenchPermissionError("其他成员的项目会话仅供管理者查看")
        if not conversation.get("project_id") and conversation.get("owner_username") != username:
            raise WorkbenchPermissionError("当前用户没有会话写入权限")

    def create_project(self, username: str, name: str, description: str | None) -> dict[str, Any]:
        """创建项目并将发起用户登记为项目所有者。"""
        project_id = str(uuid.uuid4())
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO workbench_projects (id, owner_username, name, description, visibility)
                       VALUES (%s, %s, %s, %s, 'private')""",
                    (project_id, username, name, description),
                )
                cursor.execute(
                    """INSERT INTO workbench_project_members (project_id, username, role)
                       VALUES (%s, %s, 'manager')""",
                    (project_id, username),
                )
            conn.commit()
        return self.get_project(username, project_id)

    def get_project(self, username: str, project_id: str) -> dict[str, Any]:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                project = self._project_for_user(cursor, username, project_id)
        if not project:
            raise WorkbenchNotFoundError("项目不存在或当前用户无权访问")
        project["unread_count"] = 0
        return serialize_row(project) or {}

    def list_projects(self, username: str, limit: int, cursor: str | None = None) -> dict[str, Any]:
        """按成员关系查询当前用户可访问的项目，附带角色和项目统计。"""
        decoded = _decode_cursor(cursor)
        params: list[Any] = [username]
        page_sql = ""
        if decoded:
            page_sql = "AND (p.updated_at < %s OR (p.updated_at = %s AND p.id < %s))"
            params.extend([decoded[0], decoded[0], decoded[1]])
        params.append(limit + 1)
        with self._connection() as conn:
            with conn.cursor() as db_cursor:
                db_cursor.execute(
                    f"""SELECT p.*, pm.role
                         FROM workbench_projects p
                         INNER JOIN workbench_project_members pm ON pm.project_id = p.id
                         WHERE pm.username = %s AND p.deleted_at IS NULL {page_sql}
                         ORDER BY p.updated_at DESC, p.id DESC
                         LIMIT %s""",
                    tuple(params),
                )
                rows = db_cursor.fetchall()
        has_more = len(rows) > limit
        rows = rows[:limit]
        for row in rows:
            if row.get("role") == "owner":
                row["role"] = "manager"
            elif row.get("role") == "viewer":
                row["role"] = "editor"
            row["unread_count"] = 0
        return {
            "items": [serialize_row(row) for row in rows],
            "next_cursor": _encode_cursor(rows[-1]["updated_at"], rows[-1]["id"]) if has_more and rows else None,
        }

    def update_project(self, username: str, project_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """核对项目角色后修改项目基本资料，重新读取最新状态。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                project = self._project_for_user(cursor, username, project_id)
                if not project:
                    raise WorkbenchNotFoundError("项目不存在或当前用户无权访问")
                self._require_project_write(project)
                fields = []
                params: list[Any] = []
                for field in ("name", "description"):
                    if field in changes:
                        fields.append(f"{field} = %s")
                        params.append(changes[field])
                fields.append("updated_at = CURRENT_TIMESTAMP(6)")
                params.append(project_id)
                cursor.execute(f"UPDATE workbench_projects SET {', '.join(fields)} WHERE id = %s", tuple(params))
            conn.commit()
        return self.get_project(username, project_id)

    def soft_delete_project(self, username: str, project_id: str) -> dict[str, Any]:
        """仅允许项目管理者将项目移入回收站，保留恢复所需的关联记录。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                project = self._project_for_user(cursor, username, project_id)
                if not project:
                    raise WorkbenchNotFoundError("项目不存在或当前用户无权访问")
                if not self._is_project_manager(project.get("role")):
                    raise WorkbenchPermissionError("只有项目管理者才能删除项目")
                cursor.execute(
                    "UPDATE workbench_projects SET deleted_at = NOW(6) WHERE id = %s",
                    (project_id,),
                )
                cursor.execute(
                    """UPDATE workbench_conversations
                         SET deleted_at = NOW(6)
                       WHERE project_id = %s AND deleted_at IS NULL""",
                    (project_id,),
                )
            conn.commit()
        return {"deleted": True}

    def restore_project(self, username: str, project_id: str) -> dict[str, Any]:
        """核对回收站项目的管理权限，再恢复项目及相关可见状态。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT p.*, pm.role
                       FROM workbench_projects p
                       INNER JOIN workbench_project_members pm ON pm.project_id = p.id
                       WHERE p.id = %s AND pm.username = %s AND p.deleted_at IS NOT NULL""",
                    (project_id, username),
                )
                project = cursor.fetchone()
                if not project:
                    raise WorkbenchNotFoundError("项目不存在或当前用户无权访问")
                if not self._is_project_manager(project.get("role")):
                    raise WorkbenchPermissionError("只有项目管理者才能恢复项目")
                cursor.execute(
                    "UPDATE workbench_projects SET deleted_at = NULL WHERE id = %s",
                    (project_id,),
                )
                cursor.execute(
                    """UPDATE workbench_conversations
                         SET deleted_at = NULL
                       WHERE project_id = %s""",
                    (project_id,),
                )
            conn.commit()
        return self.get_project(username, project_id)

    def permanently_delete_project(self, username: str, project_id: str) -> dict[str, bool]:
        """只允许永久删除已经进入回收站的项目。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT p.id, pm.role FROM workbench_projects p
                       INNER JOIN workbench_project_members pm ON pm.project_id = p.id
                       WHERE p.id = %s AND pm.username = %s AND p.deleted_at IS NOT NULL""",
                    (project_id, username),
                )
                project = cursor.fetchone()
                if not project:
                    raise WorkbenchNotFoundError("项目不存在或不在最近删除中")
                if not self._is_project_manager(project.get("role")):
                    raise WorkbenchPermissionError("只有项目管理者才能永久删除项目")
                cursor.execute(
                    "SELECT id FROM workbench_conversations WHERE project_id = %s", (project_id,)
                )
                conversation_ids = [row["id"] for row in cursor.fetchall()]
                # 项目删除受会话外键限制，会话删除时消息则随之级联删除。
                cursor.execute("DELETE FROM workbench_conversations WHERE project_id = %s", (project_id,))
                cursor.execute("DELETE FROM workbench_project_memories WHERE project_id = %s", (project_id,))
                cursor.execute("DELETE FROM workbench_projects WHERE id = %s", (project_id,))
            conn.commit()
        from backend.repositories.chat_attachment_repository import purge_conversation_files

        for conversation_id in conversation_ids:
            purge_conversation_files(conversation_id)
        return {"deleted": True}

    def create_conversation(self, username: str, project_id: str | None, title: str | None, source: str) -> dict[str, Any]:
        """创建独立或项目会话，关联项目时先核对当前用户是否可访问。"""
        conversation_id = str(uuid.uuid4())
        with self._connection() as conn:
            with conn.cursor() as cursor:
                if project_id:
                    project = self._project_for_user(cursor, username, project_id)
                    if not project:
                        raise WorkbenchNotFoundError("项目不存在或当前用户无权访问")
                    self._require_project_conversation_create(project)
                cursor.execute(
                    """INSERT INTO workbench_conversations
                         (id, owner_username, project_id, title, module_type, source, status)
                       VALUES (%s, %s, %s, %s, 'chat', %s, 'active')""",
                    (conversation_id, username, project_id, title, source),
                )
                if project_id:
                    cursor.execute("UPDATE workbench_projects SET updated_at = CURRENT_TIMESTAMP(6) WHERE id = %s", (project_id,))
            conn.commit()
        return self.get_conversation(username, conversation_id)

    def get_conversation(self, username: str, conversation_id: str) -> dict[str, Any]:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                conversation = self._conversation_for_user(cursor, username, conversation_id)
        if not conversation:
            raise WorkbenchNotFoundError("会话不存在或当前用户无权访问")
        conversation.pop("project_role", None)
        return serialize_row(conversation) or {}
