import {
  createConversation,
  createResearchCard,
  sendMessage,
  type ChatChart,
  type ChatCitation,
  type ChatEntity,
} from '@/api/chat'
import { ComplianceDisclaimer } from '@/components/ComplianceDisclaimer'
import { ChatInlineChartCard } from '@/features/chat/ChatInlineChart'
import { FormEvent, useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { Link } from 'react-router-dom'
import remarkGfm from 'remark-gfm'
import type { SingleAssetScope } from '../MarketAssetResearchView'

function mapEntityToInstrument(entity: ChatEntity): {
  asset: SingleAssetScope
  opts: { tenor?: string; variety?: string }
} {
  if (entity.asset === 'credit_bond') return { asset: 'credit', opts: { tenor: entity.term || '10Y' } }
  if (entity.asset === 'treasury_futures') return { asset: 'futures', opts: { variety: entity.variety || 'T' } }
  if (entity.asset === 'us_treasury') return { asset: 'ust', opts: { tenor: entity.term || '10Y' } }
  return { asset: 'cgb', opts: { tenor: entity.term || '10Y' } }
}

interface InlineMsg {
  id: string
  role: 'user' | 'assistant'
  content: string
  rawPrompt?: string
  status?: 'streaming' | 'done' | 'error'
  toolHint?: string
  savedCard?: boolean
  charts?: ChatChart[]
  citations?: ChatCitation[]
  entities?: ChatEntity[]
}

export function InlineAiDock({
  assetKey,
  assetLabel,
  tenor,
  metricLabel,
  asOf,
  externalPrompt,
  onExternalPromptConsumed,
  onOpenNews,
  onSelectInstrument,
}: {
  assetKey: SingleAssetScope
  assetLabel: string
  tenor?: string
  metricLabel: string
  asOf: string
  externalPrompt?: { id: number; text: string } | null
  onExternalPromptConsumed?: () => void
  onOpenNews?: (newsId: number) => void
  onSelectInstrument?: (asset: SingleAssetScope, opts: { tenor?: string; variety?: string }) => void
}) {
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState<InlineMsg[]>([])
  const [sending, setSending] = useState(false)
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [savingId, setSavingId] = useState<string | null>(null)
  const [activeWebCitation, setActiveWebCitation] = useState<ChatCitation | null>(null)
  const convIdRef = useRef<string | null>(null)
  const lastExternalIdRef = useRef<number>(0)
  const threadRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const el = threadRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages])

  const sendQuestion = async (question: string, alreadyHasContext = false) => {
    const trimmed = question.trim()
    if (!trimmed || sending) return

    setSending(true)
    setInput('')
    setActiveWebCitation(null)
    const displayText = alreadyHasContext ? trimmed.replace(/^\[研究上下文[^\]]*\]\s*/, '') : trimmed
    const userMsgId = `u-${Date.now()}`
    const asstMsgId = `a-${Date.now() + 1}`
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: 'user', content: displayText, rawPrompt: trimmed, status: 'done' },
      {
        id: asstMsgId,
        role: 'assistant',
        content: '',
        rawPrompt: trimmed,
        status: 'streaming',
        toolHint: '正在连接投研助手...',
      },
    ])

    try {
      let cid = convIdRef.current
      if (!cid) {
        const conv = await createConversation({ source: 'home' })
        cid = conv.id
        convIdRef.current = cid
        setConversationId(cid)
      }
      const payload = alreadyHasContext
        ? trimmed
        : `[研究上下文 | 资产：${assetLabel}${tenor ? ` · ${tenor}` : ''} | 指标：${metricLabel} | 数据截至：${asOf}]\n${trimmed}`
      await sendMessage(cid, payload, `mkt-${Date.now()}`, (ev) => {
        if (ev.event === 'assistant.thinking') {
          const hint = ev.data.tool_name ? `正在调用 ${ev.data.tool_name}...` : '正在分析...'
          setMessages((prev) => prev.map((m) => (m.id === asstMsgId ? { ...m, toolHint: hint } : m)))
        } else if (ev.event === 'assistant.delta') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId ? { ...m, content: m.content + ev.data.delta, toolHint: undefined } : m
            )
          )
        } else if (ev.event === 'assistant.completed') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId
                ? {
                    ...m,
                    content: ev.data.message.content || m.content,
                    charts: ev.data.message.charts ?? [],
                    citations: ev.data.message.citations ?? [],
                    entities: ev.data.message.entities ?? [],
                    status: 'done',
                    toolHint: undefined,
                  }
                : m
            )
          )
        } else if (ev.event === 'assistant.failed') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId
                ? { ...m, content: ev.data.error?.message || '生成失败', status: 'error', toolHint: undefined }
                : m
            )
          )
        }
      })
      setMessages((prev) =>
        prev.map((m) =>
          m.id === asstMsgId && m.status === 'streaming' ? { ...m, status: 'done', toolHint: undefined } : m
        )
      )
    } catch (err) {
      const msg = err instanceof Error ? err.message : '发送失败，请稍后重试'
      setMessages((prev) =>
        prev.map((m) => (m.id === asstMsgId ? { ...m, content: msg, status: 'error', toolHint: undefined } : m))
      )
    } finally {
      setSending(false)
    }
  }

  useEffect(() => {
    if (!externalPrompt || externalPrompt.id === lastExternalIdRef.current) return
    lastExternalIdRef.current = externalPrompt.id
    void sendQuestion(externalPrompt.text, true)
    onExternalPromptConsumed?.()
  }, [externalPrompt])

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault()
    void sendQuestion(input)
  }

  const [saveFeedback, setSaveFeedback] = useState<{ id: string; text: string; isError?: boolean } | null>(null)

  const handleSaveCard = async (msg: InlineMsg) => {
    if (!msg.content || savingId) return
    setSavingId(msg.id)
    setSaveFeedback(null)
    try {
      const created = await createResearchCard({
        title: `${assetLabel}${tenor ? ` ${tenor}` : ''} 看板研判`,
        conclusion_markdown: msg.content,
        asset_key: assetKey,
        asset_label: assetLabel,
        date_range: asOf,
        conversation_id: conversationId ?? undefined,
        citations: msg.citations ?? [],
        charts: msg.charts ?? [],
      })
      setMessages((prev) => prev.map((m) => (m.id === msg.id ? { ...m, savedCard: true } : m)))
      setSaveFeedback({
        id: msg.id,
        text: created?.id ? '已归档至文件库' : '已保存研究卡',
      })
    } catch (err) {
      setSaveFeedback({
        id: msg.id,
        text: err instanceof Error ? err.message : '保存失败，请确认已登录后重试',
        isError: true,
      })
    } finally {
      setSavingId(null)
    }
  }

  const quickPrompts = [
    `总结 ${assetLabel}${tenor ? ` ${tenor}` : ''} 近期核心驱动`,
    `当前 ${metricLabel} 处于什么历史位置？`,
    `结合最新政策和新闻，给下一步关注点与反向风险`,
  ]

  const handleNewChat = () => {
    if (sending) return
    setMessages([])
    setConversationId(null)
    setActiveWebCitation(null)
    convIdRef.current = null
  }

  return (
    <div className="tv-inline-ai">
      <div className="tv-inline-ai-head">
        <span>
          上下文：{assetLabel}
          {tenor ? ` · ${tenor}` : ''}
        </span>
        <div className="tv-inline-ai-head-actions">
          {messages.length > 0 && (
            <button type="button" className="tv-clear-link" onClick={handleNewChat} disabled={sending}>
              + 新对话
            </button>
          )}
          {conversationId && <Link to={`/chat/${conversationId}`}>全屏对话 ↗</Link>}
        </div>
      </div>

      <div className="tv-inline-ai-thread" ref={threadRef}>
        {messages.length === 0 ? (
          <div className="tv-inline-ai-empty">
            <p>不离开当前看板直接向 AI 提问，自动附带当前资产与指标上下文；回答支持走势小图、原文引用与资产联动。</p>
            <div className="tv-ai-chips">
              {quickPrompts.map((p) => (
                <button key={p} type="button" onClick={() => void sendQuestion(p)}>
                  {p}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => (
            <div key={m.id} className={`tv-inline-msg is-${m.role}`}>
              <div className="tv-inline-msg-body">
                {m.content ? (
                  m.role === 'assistant' ? (
                    <div className="tv-inline-md">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
                    </div>
                  ) : (
                    m.content
                  )
                ) : m.toolHint ? (
                  <em className="tv-inline-hint">{m.toolHint}</em>
                ) : (
                  '...'
                )}
              </div>

              {m.role === 'assistant' && m.charts && m.charts.length > 0 && (
                <div className="tv-inline-charts">
                  {m.charts.map((chart) => (
                    <ChatInlineChartCard key={chart.id} chart={chart} />
                  ))}
                </div>
              )}

              {m.role === 'assistant' && m.citations && m.citations.length > 0 && (
                <div className="tv-inline-pill-row" aria-label="引用来源">
                  <span className="tv-inline-pill-label">引用</span>
                  {m.citations.map((cit, idx) => (
                    <button
                      key={cit.citation_id || `${cit.source_type}-${cit.news_id || cit.url || idx}`}
                      type="button"
                      className={`tv-inline-pill is-${cit.source_type}`}
                      title={cit.title}
                      onClick={() => {
                        if (cit.source_type === 'news' && cit.news_id && onOpenNews) {
                          onOpenNews(cit.news_id)
                        } else {
                          setActiveWebCitation((prev) =>
                            prev?.citation_id === cit.citation_id && prev?.url === cit.url ? null : cit
                          )
                        }
                      }}
                    >
                      <em>{cit.source_type === 'web' ? '网页' : '新闻'}</em>
                      <span>
                        [{cit.index ?? idx + 1}] {cit.title}
                      </span>
                    </button>
                  ))}
                </div>
              )}

              {m.role === 'assistant' && m.entities && m.entities.length > 0 && onSelectInstrument && (
                <div className="tv-inline-pill-row" aria-label="联动切换资产">
                  <span className="tv-inline-pill-label">切换</span>
                  {m.entities.map((entity) => (
                    <button
                      key={entity.id}
                      type="button"
                      className="tv-inline-pill is-entity"
                      onClick={() => {
                        const target = mapEntityToInstrument(entity)
                        onSelectInstrument(target.asset, target.opts)
                      }}
                    >
                      {entity.label}
                    </button>
                  ))}
                </div>
              )}

              {m.role === 'assistant' && m.status === 'error' && m.rawPrompt && (
                <div className="tv-inline-msg-actions">
                  <button type="button" disabled={sending} onClick={() => void sendQuestion(m.rawPrompt!, true)}>
                    重试提问
                  </button>
                </div>
              )}

              {m.role === 'assistant' && m.status === 'done' && m.content && (
                <div className="tv-inline-msg-actions">
                  <button
                    type="button"
                    disabled={m.savedCard || savingId === m.id}
                    onClick={() => void handleSaveCard(m)}
                  >
                    {m.savedCard ? '已存研究卡片' : savingId === m.id ? '保存中...' : '存为研究卡片'}
                  </button>
                  {saveFeedback?.id === m.id && (
                    <span
                      className={saveFeedback.isError ? 'text-[11px] text-red-400' : 'text-[11px] text-emerald-400'}
                      role="status"
                    >
                      {saveFeedback.text}
                    </span>
                  )}
                </div>
              )}
            </div>
          ))
        )}

        {activeWebCitation && (
          <div className="tv-inline-web-card" role="region" aria-label="网页证据详情">
            <div className="tv-inline-web-head">
              <strong>{activeWebCitation.title}</strong>
              <button type="button" onClick={() => setActiveWebCitation(null)} aria-label="关闭网页证据">
                ×
              </button>
            </div>
            <div className="tv-inline-web-meta">
              <span>发布方：{activeWebCitation.publisher || '外部网页'}</span>
              {activeWebCitation.published_at && <span>发布：{activeWebCitation.published_at}</span>}
              {activeWebCitation.fetched_at && <span>检索：{activeWebCitation.fetched_at.slice(0, 16)}</span>}
            </div>
            {activeWebCitation.snippet && <p>{activeWebCitation.snippet}</p>}
            {(activeWebCitation.url || activeWebCitation.source_url) && (
              <a
                href={activeWebCitation.url || activeWebCitation.source_url || '#'}
                target="_blank"
                rel="noopener noreferrer"
              >
                打开原始网页 ↗
              </a>
            )}
          </div>
        )}
      </div>

      <form className="tv-inline-ai-form" onSubmit={handleSubmit}>
        <input
          type="text"
          value={input}
          disabled={sending}
          onChange={(e) => setInput(e.target.value)}
          placeholder={`针对 ${assetLabel} 直接提问...`}
        />
        <button type="submit" disabled={sending || !input.trim()}>
          {sending ? '...' : '发送'}
        </button>
      </form>
      <ComplianceDisclaimer compact />
    </div>
  )
}
