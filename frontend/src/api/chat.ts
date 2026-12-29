import { authHeaders, invalidateAuthentication, request } from './client'
import type { Conversation, Project } from './projects'
export type { Conversation } from './projects'

// 与主前端同域：开发环境经 Vite 代理转发，部署时可由同域反向代理提供此路径。
const apiBaseUrl = ''

type ListData<T> = { items: T[]; next_cursor?: string | null }

export type ChatEntityAsset = 'cn_gov_bond' | 'credit_bond' | 'treasury_futures' | 'us_treasury'

export type ChatEntity = {
  id: string
  asset: ChatEntityAsset
  label: string
  match_text: string
  term?: string | null
  variety?: string | null
}

export type ChatChart = {
  id: string
  title: string
  asset: string
  unit: string
  source: string
  date_range: string
  x_labels: string[]
  series: Array<{ name: string; values: Array<number | null> }>
  table: {
    columns: string[]
    rows: Array<Array<string | number | null>>
  }
}

export type ChatCitation = {
  index?: number
  citation_id?: string
  source_type: 'news' | 'web'
  news_id?: number
  title: string
  publisher?: string | null
  source?: string | null
  publish_time?: string | null
  published_at?: string | null
  fetched_at?: string | null
  url?: string | null
  source_url?: string | null
  snippet?: string | null
}

export type ResearchCard = {
  id: string
  owner_username?: string
  conversation_id?: string | null
  message_id?: string | null
  title: string
  asset_key?: string | null
  asset_label?: string | null
  date_range?: string | null
  conclusion_markdown: string
  citations: ChatCitation[]
  charts: ChatChart[]
  report_markdown: string
  file_library_id?: string
  created_at: string
  updated_at?: string | null
}

export type Message = {
  id: string
  role: 'user' | 'assistant'
  content: string
  thinking?: string
  status: 'pending' | 'streaming' | 'completed' | 'failed' | 'interrupted'
  error_code?: string | null
  skill_names?: string[]
  attachments?: ChatAttachment[]
  entities?: ChatEntity[]
  charts?: ChatChart[]
  citations?: ChatCitation[]
  created_at: string
  completed_at?: string | null
}

export type ChatAttachment = {
  id: string
  original_filename: string
  size_bytes: number
  page_count: number | null
}

export type ChatAttachmentPreview = ChatAttachment & {
  created_at?: string | null
  chunks: Array<{
    chunk_index: number
    source_location: string
    content: string
  }>
}

type StreamEvent =
  | { event: 'message.accepted'; data: { message: Message } }
  | { event: 'assistant.started'; data: { message_id: string } }
  | { event: 'assistant.thinking'; data: { message_id: string; kind: 'reasoning' | 'tool_start' | 'tool_done'; delta?: string; tool_name?: string; duration_ms?: number } }
  | { event: 'assistant.delta'; data: { message_id: string; delta: string } }
  | { event: 'assistant.completed'; data: { message: Message } }
  | { event: 'assistant.failed'; data: { message: Message; error: { code: string; message: string } } }
  | { event: 'memory.saved'; data: { memory: { id: string; title: string } } }
  | { event: 'memory.candidate'; data: { memory: { id: string; title: string } } }
  | { event: 'memory.removed'; data: { query: string; deleted: number } }
  | { event: 'stream.done'; data: { conversation_id: string } }

/** 侧边栏数据：项目树（含最近会话）+ 最近会话 */
export function getSidebar() {
  return request<{
    projects: Array<Project & { recent_conversations: Conversation[] }>
    recent_conversations: Conversation[]
    current_user?: { username?: string }
  }>('/sapi/workbench/sidebar', { cache: 'no-store' })
}

export function getConversations(limit = 50) {
  return request<ListData<Conversation>>(`/sapi/workbench/conversations?limit=${limit}`, { cache: 'no-store' })
}

export function getConversation(conversationId: string) {
  return request<{ conversation: Conversation; messages: Message[] }>(`/sapi/workbench/conversations/${conversationId}`)
}

export function createConversation(input: { project_id?: string; source: 'home' | 'sidebar' | 'project' }) {
  return request<Conversation>('/sapi/workbench/conversations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export async function uploadChatAttachment(conversationId: string, file: File): Promise<ChatAttachment> {
  const form = new FormData()
  form.append('file', file)
  const response = await fetch(apiBaseUrl + `/sapi/workbench/conversations/${conversationId}/attachments`, {
    method: 'POST',
    headers: authHeaders(),
    body: form,
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    const detail = payload?.detail || '上传附件失败'
    invalidateAuthentication(response.status, detail)
    throw new Error(detail)
  }
  const payload = await response.json()
  return payload.data as ChatAttachment
}

export function attachChatLibraryFile(conversationId: string, sourceKey: string, sourceRef: string) {
  return request<ChatAttachment>(`/sapi/workbench/conversations/${conversationId}/attachments/from-library`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ source_key: sourceKey, source_ref: sourceRef }),
  })
}

export function getChatAttachmentPreview(conversationId: string, attachmentId: string) {
  return request<ChatAttachmentPreview>(
    `/sapi/workbench/conversations/${conversationId}/attachments/${attachmentId}/preview`,
  )
}

export function createResearchCard(input: {
  title: string
  conclusion_markdown: string
  asset_key?: string
  asset_label?: string
  date_range?: string
  conversation_id?: string
  message_id?: string
  citations?: ChatCitation[]
  charts?: ChatChart[]
}) {
  return request<ResearchCard>('/sapi/workbench/research-cards', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function listResearchCards(limit = 50) {
  return request<{ items: ResearchCard[]; total: number }>(`/sapi/workbench/research-cards?limit=${limit}`)
}

export function getResearchCard(cardId: string) {
  return request<ResearchCard>(`/sapi/workbench/research-cards/${cardId}`)
}

export function deleteResearchCard(cardId: string) {
  return request<{ id: string; deleted: boolean }>(`/sapi/workbench/research-cards/${cardId}`, {
    method: 'DELETE',
  })
}

export async function sendMessage(
  conversationId: string,
  content: string,
  clientMessageId: string,
  onEvent: (event: StreamEvent) => void,
  skillIds: string[] = [],
  attachmentIds: string[] = [],
) {
  const response = await fetch(apiBaseUrl + `/sapi/workbench/conversations/${conversationId}/messages`, {
    method: 'POST',
    headers: { ...authHeaders(), 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({ content, client_message_id: clientMessageId, skill_ids: skillIds, attachment_ids: attachmentIds }),
  })
  if (!response.ok || !response.body) {
    const payload = await response.json().catch(() => null)
    const detail = payload?.detail || '发送消息失败'
    invalidateAuthentication(response.status, detail)
    throw new Error(detail)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const result = await reader.read()
    if (result.done) break
    buffer += decoder.decode(result.value, { stream: true })
    const frames = buffer.split(/\r?\n\r?\n/)
    buffer = frames.pop() || ''
    frames.forEach((frame) => {
      const eventName = frame.match(/^event:\s*(.+)$/m)?.[1]
      const dataText = frame.match(/^data:\s*(.+)$/m)?.[1]
      if (!eventName || !dataText) return
      try {
        onEvent({ event: eventName, data: JSON.parse(dataText) } as StreamEvent)
      } catch {
        // 单个不完整或未知事件不应中断已建立的会话流。
      }
    })
  }
}

export async function sendVisitorMessage(
  content: string,
  history: Array<{ role: 'user' | 'assistant'; content: string }>,
  onDelta: (delta: string) => void,
) {
  const response = await fetch(apiBaseUrl + '/sapi/workbench/conversations/visitor-chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({ content, history: history.slice(-10) }),
  })
  if (!response.ok || !response.body) throw new Error('发送消息失败')

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const result = await reader.read()
    if (result.done) break
    buffer += decoder.decode(result.value, { stream: true })
    const frames = buffer.split(/\r?\n\r?\n/)
    buffer = frames.pop() || ''
    for (const frame of frames) {
      const eventName = frame.match(/^event:\s*(.+)$/m)?.[1]
      const dataText = frame.match(/^data:\s*(.+)$/m)?.[1]
      if (!eventName || !dataText) continue
      const data = JSON.parse(dataText)
      if (eventName === 'assistant.delta') onDelta(data.delta)
      if (eventName === 'assistant.failed') throw new Error(data.error?.message || '发送消息失败')
    }
  }
}
