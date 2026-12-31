"""Agent 会话上下文和助手消息状态持久化。"""

from __future__ import annotations

import json
from typing import Any

import pymysql

from backend.agent.chat_entities import extract_chat_entities
from backend.repositories.base import serialize_row
from backend.repositories.chat_attachment_repository import ChatAttachmentRepository
from backend.repositories.conversation_repository import ConversationRepository
from backend.repositories.workbench_repository import WorkbenchNotFoundError


class MessageRepository(ConversationRepository):
    """Agent 会话上下文与助手消息状态持久化，复用通用会话能力。"""

    def get_chat_attachment_context(self, username: str, conversation_id: str, query: str) -> str:
        return ChatAttachmentRepository.from_environment().get_attachment_context(
            username, conversation_id, query
        )

    def get_agent_history(self, username: str, conversation_id: str, limit: int) -> list[dict[str, str]]:
        """只取已完成且有正文的历史消息，按对话顺序还原模型上下文。"""
        self.get_conversation(username, conversation_id)
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT role, content FROM (
                           SELECT id, role, content, created_at FROM workbench_messages
                           WHERE conversation_id = %s AND status = 'completed' AND content <> ''
                           ORDER BY created_at DESC, id DESC LIMIT %s
                       ) recent ORDER BY created_at ASC, id ASC""",
                    (conversation_id, limit),
                )
                rows = cursor.fetchall()
        return [{"role": row["role"], "content": row["content"]} for row in rows]

    def finish_assistant_message(
        self,
        assistant_message_id: str,
        content: str,
        status: str,
        error_code: str | None = None,
        thinking: str | None = None,
        charts: list[dict[str, Any]] | None = None,
        citations: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """在 SSE 结束、失败或断连时保存完整或部分助手内容、思维链、内嵌图表及引用。"""
        charts_payload = json.dumps(charts, ensure_ascii=False) if charts else None
        citations_payload = json.dumps(citations, ensure_ascii=False) if citations else None
        with self._connection() as conn:
            with conn.cursor() as cursor:
                try:
                    cursor.execute(
                        """UPDATE workbench_messages
                             SET content = %s, thinking = %s, charts_json = %s, citations_json = %s,
                                 status = %s, error_code = %s, completed_at = CURRENT_TIMESTAMP(6)
                           WHERE id = %s AND role = 'assistant'""",
                        (content, thinking, charts_payload, citations_payload, status, error_code, assistant_message_id),
                    )
                except pymysql.err.OperationalError as exc:
                    if exc.args and exc.args[0] == 1054:
                        cursor.execute(
                            """UPDATE workbench_messages
                                 SET content = %s, thinking = %s, status = %s, error_code = %s, completed_at = CURRENT_TIMESTAMP(6)
                               WHERE id = %s AND role = 'assistant'""",
                            (content, thinking, status, error_code, assistant_message_id),
                        )
                    else:
                        raise
                cursor.execute(
                    """SELECT m.*, c.project_id FROM workbench_messages m
                         INNER JOIN workbench_conversations c ON c.id = m.conversation_id
                         WHERE m.id = %s""",
                    (assistant_message_id,),
                )
                message = cursor.fetchone()
                if not message:
                    raise WorkbenchNotFoundError("助手消息不存在")
                cursor.execute(
                    """UPDATE workbench_conversations
                         SET last_message_at = CURRENT_TIMESTAMP(6), updated_at = CURRENT_TIMESTAMP(6)
                       WHERE id = %s""",
                    (message["conversation_id"],),
                )
                if message.get("project_id"):
                    cursor.execute("UPDATE workbench_projects SET updated_at = CURRENT_TIMESTAMP(6) WHERE id = %s", (message["project_id"],))
                message.pop("project_id", None)
            conn.commit()
        serialized = serialize_row(message) or {}
        if "charts_json" in serialized:
            serialized["charts"] = serialized.pop("charts_json") or []
        elif charts:
            serialized["charts"] = charts
        if "citations_json" in serialized:
            serialized["citations"] = serialized.pop("citations_json") or []
        elif citations:
            serialized["citations"] = citations
        if serialized.get("role") == "assistant":
            serialized["entities"] = extract_chat_entities(str(serialized.get("content") or ""))
        return serialized

    def mark_streaming_messages_interrupted(self) -> int:
        """服务重启后不让旧的 streaming 状态永久卡住。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                affected = cursor.execute(
                    """UPDATE workbench_messages
                         SET status = 'interrupted', completed_at = CURRENT_TIMESTAMP(6)
                       WHERE role = 'assistant' AND status = 'streaming'"""
                )
            conn.commit()
        return affected
