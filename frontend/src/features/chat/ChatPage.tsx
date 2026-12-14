import { FormEvent, type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Conversation, Message, attachChatLibraryFile, createConversation, createResearchCard, getConversation, sendMessage, sendVisitorMessage, uploadChatAttachment } from '@/api/chat'
import { fetchFileLibrary, type FileLibraryItem, type FileLibraryResponse } from '@/api/fileLibrary'
import { getChatSkills, Skill } from '@/api/skills'
import { uuid } from '@/utils/helpers'
import { WatchlistAction } from '@/features/market/components/WatchlistAction'
import { useAuth } from '@/contexts/AuthContext'
import { useWorkspaceFocusMode } from '@/shell/WorkspaceFocusContext'
import { ChatContextDrawer, type ChatDrawerTarget } from './ChatContextDrawer'
import { ChatInlineChartCard } from './ChatInlineChart'
import { ComplianceDisclaimer } from '@/components/ComplianceDisclaimer'
import { CHAT_PROMPT_CATEGORIES, type ChatPromptCategoryId } from './chatPrompts'
import './chat-skills.css'

type ChatMessage = Message & { id: string }

function timeLabel(value: string) {
  return new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(value))
}

function fileSizeLabel(size: number) {
  return size < 1024 * 1024 ? `${Math.ceil(size / 1024)} KB` : `${(size / 1024 / 1024).toFixed(2)} MB`
}

function libraryMountName(item: FileLibraryItem) {
  return item.source_key === 'policy_document' ? `${item.name.replace(/\.[^.]+$/, '')}.txt` : item.name
}

function splitThinkContent(raw: string): { thinking: string; answer: string } {
  if (!raw.includes('<think>')) return { thinking: '', answer: raw }
  const thinkParts: string[] = []
  let answer = raw.replace(/<think>([\s\S]*?)<\/think>/g, (_match, inner: string) => {
    if (inner.trim()) thinkParts.push(inner.trim())
    return ''
  })
  const openIndex = answer.indexOf('<think>')
  if (openIndex !== -1) {
    const partial = answer.slice(openIndex + 7).trim()
    if (partial) thinkParts.push(partial)
    answer = answer.slice(0, openIndex)
  }
  return { thinking: thinkParts.join('\n\n'), answer: answer.trimStart() }
}

function refreshSidebar() {
  window.dispatchEvent(new Event('bondsense-sidebar-refresh'))
}

function FactorLink({ href, children }: { href?: string; children: ReactNode }) {
  const match = href?.match(/^\/factor\/(\d+)$/)
  const title = typeof children === 'string' ? children : '该因子'
  if (!match || !href) return <Link to={href || '/factors'}>{children}</Link>
  return <span className="flex w-full items-center justify-between gap-2"><Link to={href} className="min-w-0 truncate">{children}</Link><WatchlistAction objectType="factor" objectId={match[1]} title={title} sourceUrl={href} className="shrink-0" /></span>
}

function linkifyNewsRefs(markdown: string): string {
  return markdown.replace(
    /（新闻ID[：:]\s*(\d+)）|\(新闻ID[：:]\s*(\d+)\)/g,
    (match, idA: string | undefined, idB: string | undefined) => {
      const id = idA || idB
      return id ? `（[新闻ID：${id}](/news/${id})）` : match
    },
  )
}

function createMarkdownComponents(onOpenNews?: (newsId: number) => void): Components {
  return {
    a({ href, children }) {
      const newsMatch = href?.match(/^\/news\/(\d+)$/)
      if (newsMatch && onOpenNews) {
        const newsId = Number(newsMatch[1])
        return (
          <button
            type="button"
            className="chat-news-ref-btn"
            onClick={() => onOpenNews(newsId)}
          >
            {children}
          </button>
        )
      }
      if (href?.startsWith('/factor/')) return <FactorLink href={href}>{children}</FactorLink>
      if (href && href.startsWith('/')) return <Link to={href}>{children}</Link>
      if (href) return <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
      return <>{children}</>
    },
    table({ children, ...props }) {
      return <div className="message-table-scroll"><table {...props}>{children}</table></div>
    },
  }
}

function AuthenticatedChatPage() {
  const { username } = useAuth()
  const focusHidden = useWorkspaceFocusMode()
  const navigate = useNavigate()
  const { conversationId = 'new' } = useParams()
  const [searchParams, setSearchParams] = useSearchParams()
  const [conversation, setConversation] = useState<Conversation | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [draft, setDraft] = useState('')
  const [pendingFiles, setPendingFiles] = useState<File[]>([])
  const [pendingLibraryFiles, setPendingLibraryFiles] = useState<FileLibraryItem[]>([])
  const [isDraggingFile, setIsDraggingFile] = useState(false)
  const [libraryPickerOpen, setLibraryPickerOpen] = useState(false)
  const [libraryPage, setLibraryPage] = useState(1)
  const [libraryData, setLibraryData] = useState<FileLibraryResponse | null>(null)
  const [libraryLoading, setLibraryLoading] = useState(false)
  const [libraryError, setLibraryError] = useState('')
  const [availableSkills, setAvailableSkills] = useState<Skill[]>([])
  const [selectedSkillIds, setSelectedSkillIds] = useState<string[]>([])
  const [usedSkillNames, setUsedSkillNames] = useState<Record<string, string[]>>({})
  const [thinkingByMessage, setThinkingByMessage] = useState<Record<string, string>>({})
  const [thinkingExpanded, setThinkingExpanded] = useState<Record<string, boolean>>({})
  const [promptCategory, setPromptCategory] = useState<ChatPromptCategoryId>('market')
  const [drawerTarget, setDrawerTarget] = useState<ChatDrawerTarget | null>(null)
  const [saveCardMessage, setSaveCardMessage] = useState<ChatMessage | null>(null)
  const [cardTitle, setCardTitle] = useState('')
  const [cardAssetKey, setCardAssetKey] = useState('cn_gov_bond')
  const [cardDateRange, setCardDateRange] = useState('')
  const [cardSaving, setCardSaving] = useState(false)
  const [cardError, setCardError] = useState('')
  const [savedCardNotice, setSavedCardNotice] = useState<{ id: string; title: string } | null>(null)
  const [skillPickerOpen, setSkillPickerOpen] = useState(false)
  const [skillSourceFilter, setSkillSourceFilter] = useState<'all' | 'system' | 'mine'>('all')
  const [skillError, setSkillError] = useState('')
  const [skillLoadError, setSkillLoadError] = useState('')
  const [isReplying, setIsReplying] = useState(false)
  const [isUploadingFile, setIsUploadingFile] = useState(false)
  const [error, setError] = useState('')
  const [memoryNotice, setMemoryNotice] = useState('')
  const creationStarted = useRef(false)
  const submittedDraft = useRef('')
  const consumedPrefill = useRef('')
  const formRef = useRef<HTMLFormElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const uploadedFilesRef = useRef(new Map<File, { conversationId: string; id: string }>())
  const importedFilesRef = useRef(new Map<string, { conversationId: string; id: string }>())
  const activeConversationId = useRef<string | null>(null)

  function openSaveResearchCard(message: ChatMessage) {
    const firstEntity = message.entities?.[0]
    const defaultTitle = (conversation?.title && conversation.title !== '新对话' ? conversation.title : '') ||
      splitThinkContent(message.content).answer.replace(/[#*`>\-\n]+/g, ' ').trim().slice(0, 48) ||
      '债市研究结论'
    setSaveCardMessage(message)
    setCardTitle(defaultTitle)
    setCardAssetKey(firstEntity?.asset || 'all')
    setCardDateRange(message.charts?.[0]?.date_range || '')
    setCardError('')
  }

  async function submitResearchCard(event: FormEvent) {
    event.preventDefault()
    if (!saveCardMessage || !cardTitle.trim() || cardSaving) return
    setCardSaving(true)
    setCardError('')
    try {
      const created = await createResearchCard({
        title: cardTitle.trim(),
        conclusion_markdown: splitThinkContent(saveCardMessage.content).answer.trim() || saveCardMessage.content,
        asset_key: cardAssetKey,
        date_range: cardDateRange.trim() || undefined,
        conversation_id: conversation?.id,
        message_id: saveCardMessage.id,
        citations: saveCardMessage.citations || [],
        charts: saveCardMessage.charts || [],
      })
      setSavedCardNotice({ id: created.id, title: created.title })
      setSaveCardMessage(null)
    } catch (requestError) {
      setCardError(requestError instanceof Error ? requestError.message : '保存研究卡失败')
    } finally {
      setCardSaving(false)
    }
  }

  function loadChatSkillOptions() {
    getChatSkills()
      .then(({ items }) => { setAvailableSkills(items); setSkillLoadError('') })
      .catch((requestError: Error) => { setAvailableSkills([]); setSkillLoadError(requestError.message || 'Skills 加载失败') })
  }

  useEffect(() => {
    loadChatSkillOptions()
  }, [])

  useEffect(() => {
    if (!libraryPickerOpen) return
    let active = true
    setLibraryLoading(true)
    fetchFileLibrary({ purpose: 'chat_attachment', page: libraryPage, page_size: 50 })
      .then(data => { if (active) { setLibraryData(data); setLibraryError('') } })
      .catch((reason: Error) => { if (active) { setLibraryData(null); setLibraryError(reason.message || '读取文件库失败') } })
      .finally(() => { if (active) setLibraryLoading(false) })
    return () => { active = false }
  }, [libraryPickerOpen, libraryPage])

  useEffect(() => {
    if (conversationId !== 'new') {
      creationStarted.current = false
      return
    }
    if (creationStarted.current) return
    creationStarted.current = true
    const projectId = searchParams.get('project') || undefined
    createConversation({ project_id: projectId, source: projectId ? 'project' : 'home' })
      .then((created) => {
        refreshSidebar()
        const nextSearchParams = new URLSearchParams(searchParams)
        nextSearchParams.delete('project')
        const query = nextSearchParams.toString()
        navigate(`/chat/${created.id}${query ? `?${query}` : ''}`, { replace: true })
      })
      .catch((requestError: Error) => setError(requestError.message))
  }, [conversationId, navigate, searchParams])

  useEffect(() => {
    setError('')
    setMemoryNotice('')
    setConversation(null)
    setMessages([])
    setDraft('')
    setPendingFiles([])
    setPendingLibraryFiles([])
    uploadedFilesRef.current.clear()
    importedFilesRef.current.clear()
    setUsedSkillNames({})
    setThinkingByMessage({})
    setThinkingExpanded({})
    setDrawerTarget(null)
    setSkillPickerOpen(false)
    setLibraryPickerOpen(false)
    setIsReplying(false)
    setIsUploadingFile(false)
    activeConversationId.current = conversationId === 'new' ? null : conversationId

    if (conversationId === 'new') {
      window.dispatchEvent(new CustomEvent('bondsense-conversation-topic-change', { detail: { title: '新建对话' } }))
      return
    }

    let cancelled = false
    getConversation(conversationId)
      .then((data) => {
        if (cancelled) return
        setConversation(data.conversation)
        setMessages(data.messages)
        window.dispatchEvent(new CustomEvent('bondsense-conversation-topic-change', { detail: data.conversation }))
      })
      .catch((requestError: Error) => {
        if (!cancelled) setError(requestError.message)
      })
    return () => {
      cancelled = true
    }
  }, [conversationId])

  useEffect(() => {
    const question = searchParams.get('draft')?.trim()
    const key = `${conversationId}:${question}`
    if (!question || !conversation || conversation.id !== conversationId || submittedDraft.current === key) return
    submittedDraft.current = key
    const nextSearchParams = new URLSearchParams(searchParams)
    nextSearchParams.delete('draft')
    nextSearchParams.delete('prefill')
    setSearchParams(nextSearchParams, { replace: true })
    void submitMessage(question)
  }, [conversation, conversationId, searchParams, setSearchParams])

  useEffect(() => {
    const prefill = searchParams.get('prefill')?.trim()
    const key = `${conversationId}:${prefill}`
    if (!prefill || searchParams.has('draft') || !conversation || conversation.id !== conversationId || consumedPrefill.current === key) return
    consumedPrefill.current = key
    setDraft(current => current || prefill)
    const nextSearchParams = new URLSearchParams(searchParams)
    nextSearchParams.delete('prefill')
    setSearchParams(nextSearchParams, { replace: true })
  }, [conversation, conversationId, searchParams, setSearchParams])

  const selectedSkills = useMemo(() => availableSkills.filter(skill => selectedSkillIds.includes(skill.id)), [availableSkills, selectedSkillIds])
  const visibleSkills = useMemo(() => availableSkills.filter(skill => (
    skillSourceFilter === 'all' || (skillSourceFilter === 'system' ? skill.owner_type === 'system' : skill.owner_type === 'user')
  )), [availableSkills, skillSourceFilter])
  const markdownComponents = useMemo(
    () => createMarkdownComponents(newsId => setDrawerTarget({ kind: 'news', newsId })),
    [],
  )
  const isReadOnlyProjectConversation = Boolean(
    conversation?.project_id && username && conversation.owner_username !== username
  )

  function toggleSkill(skillId: string) {
    setSelectedSkillIds(current => {
      if (current.includes(skillId)) {
        setSkillError('')
        return current.filter(id => id !== skillId)
      }
      const candidate = availableSkills.find(skill => skill.id === skillId)
      const selectedFormats = new Set(availableSkills.filter(skill => current.includes(skill.id)).map(skill => skill.output_format))
      if (candidate && selectedFormats.size && !selectedFormats.has(candidate.output_format)) {
        setSkillError('Markdown 与纯文本 Skill 不能在同一条消息中混用。')
        return current
      }
      if (current.length >= 3) {
        setSkillError('单条消息最多选择 3 个 Skill。')
        return current
      }
      const instructionChars = availableSkills
        .filter(skill => current.includes(skill.id) || skill.id === skillId)
        .reduce((total, skill) => total + skill.instructions.length, 0)
      if (instructionChars > 8000) {
        setSkillError('所选 Skill 的分析指令合计不能超过 8000 个字符。')
        return current
      }
      setSkillError('')
      return [...current, skillId]
    })
  }

  async function submitMessage(content: string, skillIds = selectedSkillIds, files = pendingFiles, libraryItems = pendingLibraryFiles) {
    if (!conversation) {
      setError('会话正在加载，请稍后发送')
      return
    }
    if (isReplying || isReadOnlyProjectConversation) return
    const targetConversationId = conversation.id
    const isCurrentConversation = () => activeConversationId.current === targetConversationId
    setError('')
    setDraft('')
    setIsReplying(true)
    setIsUploadingFile(files.length + libraryItems.length > 0)
    const clientMessageId = uuid()
    const selectedNames = availableSkills.filter(skill => skillIds.includes(skill.id)).map(skill => skill.name)
    let messageAccepted = false
    try {
      const attachmentIds: string[] = []
      for (const file of files) {
        const cached = uploadedFilesRef.current.get(file)
        const id = cached?.conversationId === conversation.id
          ? cached.id
          : (await uploadChatAttachment(conversation.id, file)).id
        uploadedFilesRef.current.set(file, { conversationId: conversation.id, id })
        attachmentIds.push(id)
      }
      for (const item of libraryItems) {
        const cached = importedFilesRef.current.get(item.id)
        const id = cached?.conversationId === conversation.id
          ? cached.id
          : (await attachChatLibraryFile(conversation.id, item.source_key, item.source_ref)).id
        importedFilesRef.current.set(item.id, { conversationId: conversation.id, id })
        attachmentIds.push(id)
      }
      if (isCurrentConversation()) setIsUploadingFile(false)
      const onEvent: Parameters<typeof sendMessage>[3] = (streamEvent) => {
        if (!isCurrentConversation()) return
        if (streamEvent.event === 'message.accepted') {
          messageAccepted = true
          setPendingFiles(current => current.filter(file => !files.includes(file)))
          setPendingLibraryFiles(current => current.filter(item => !libraryItems.some(selected => selected.id === item.id)))
          files.forEach(file => uploadedFilesRef.current.delete(file))
          libraryItems.forEach(item => importedFilesRef.current.delete(item.id))
          if (fileInputRef.current) fileInputRef.current.value = ''
          setMessages((current) => current.some((message) => message.id === streamEvent.data.message.id) ? current : [...current, streamEvent.data.message])
        }
        if (streamEvent.event === 'assistant.started') {
          if (selectedNames.length) setUsedSkillNames(current => ({ ...current, [streamEvent.data.message_id]: selectedNames }))
          setMessages((current) => [...current, { id: streamEvent.data.message_id, role: 'assistant', content: '', status: 'pending', created_at: new Date().toISOString() }])
        }
        if (streamEvent.event === 'assistant.thinking') {
          const { message_id: messageId, kind, delta, tool_name: toolName, duration_ms: durationMs } = streamEvent.data
          const chunk = kind === 'reasoning'
            ? (delta || '')
            : kind === 'tool_start'
              ? `\n- 正在调用工具：\`${toolName}\`\n`
              : `- 已完成：\`${toolName}\`${durationMs != null ? ` (${durationMs}ms)` : ''}\n`
          if (chunk) {
            setThinkingByMessage((current) => ({ ...current, [messageId]: (current[messageId] || '') + chunk }))
          }
        }
        if (streamEvent.event === 'assistant.delta') {
          setMessages((current) => current.map((message) => message.id === streamEvent.data.message_id ? { ...message, content: message.content + streamEvent.data.delta } : message))
        }
        if (streamEvent.event === 'assistant.completed' || streamEvent.event === 'assistant.failed') {
          setMessages((current) => current.map((message) => message.id === streamEvent.data.message.id ? streamEvent.data.message : message))
        }
        if (streamEvent.event === 'memory.saved') setMemoryNotice(`已记住：${streamEvent.data.memory.title}`)
        if (streamEvent.event === 'memory.candidate') setMemoryNotice(`发现一条待确认的个人记忆：${streamEvent.data.memory.title}`)
        if (streamEvent.event === 'memory.removed') setMemoryNotice(streamEvent.data.deleted ? `已忘记与“${streamEvent.data.query}”相关的个人记忆` : '没有找到匹配的个人记忆')
      }
      if (attachmentIds.length) {
        await sendMessage(conversation.id, content, clientMessageId, onEvent, skillIds, attachmentIds)
      } else {
        await sendMessage(conversation.id, content, clientMessageId, onEvent, skillIds)
      }
      const refreshed = await getConversation(conversation.id)
      if (!isCurrentConversation()) return
      setConversation(refreshed.conversation)
      setMessages(refreshed.messages)
      setPendingFiles(current => current.filter(file => !files.includes(file)))
      setPendingLibraryFiles(current => current.filter(item => !libraryItems.some(selected => selected.id === item.id)))
      files.forEach(file => uploadedFilesRef.current.delete(file))
      libraryItems.forEach(item => importedFilesRef.current.delete(item.id))
      window.dispatchEvent(new CustomEvent('bondsense-conversation-topic-change', { detail: refreshed.conversation }))
      refreshSidebar()
    } catch (requestError) {
      if (!isCurrentConversation()) return
      if (!messageAccepted) setDraft(current => current || content)
      setError(requestError instanceof Error ? requestError.message : '发送消息失败')
    } finally {
      if (isCurrentConversation()) {
        setIsReplying(false)
        setIsUploadingFile(false)
      }
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const content = draft.trim()
    if (!content && !pendingFiles.length && !pendingLibraryFiles.length) return
    setSkillPickerOpen(false)
    setLibraryPickerOpen(false)
    void submitMessage(content)
  }

  function chooseFiles(files: File[]) {
    if (!files.length) return
    const allowed = /\.(pdf|docx|txt|md|csv)$/i
    if (files.some(file => !allowed.test(file.name) || file.size === 0 || file.size > 10 * 1024 * 1024)) {
      setError('仅支持非空且不超过 10 MB 的 PDF、DOCX、TXT、MD、CSV 文件。')
      return
    }
    const additions = files.filter(file => !pendingFiles.some(current => current.name === file.name && current.size === file.size && current.lastModified === file.lastModified))
    if (pendingFiles.length + pendingLibraryFiles.length + additions.length > 3) {
      setError('单条消息最多挂载 3 个文件。')
      return
    }
    setError('')
    setPendingFiles(current => [...current, ...additions])
  }

  function toggleLibraryFile(item: FileLibraryItem) {
    setPendingLibraryFiles(current => {
      if (current.some(selected => selected.id === item.id)) {
        setLibraryError('')
        return current.filter(selected => selected.id !== item.id)
      }
      if (current.length + pendingFiles.length >= 3) {
        setLibraryError('单条消息最多挂载 3 个文件。')
        return current
      }
      setLibraryError('')
      return [...current, item]
    })
  }

  if (conversationId === 'new') return <section className="chat-page chat-loading"><span>{error || '正在创建新会话…'}</span></section>
  if (error && !conversation) return <section className="chat-page chat-loading"><span>无法打开会话：{error}</span></section>

  const hasMessages = messages.length > 0 || isReplying
  const skillNamesForMessage = (message: ChatMessage) => message.skill_names?.length ? message.skill_names : usedSkillNames[message.id] ?? []
  const activePromptCategory = CHAT_PROMPT_CATEGORIES.find(cat => cat.id === promptCategory) || CHAT_PROMPT_CATEGORIES[0]
  const fillPromptDraft = (promptText: string) => {
    setDraft(promptText)
    requestAnimationFrame(() => textareaRef.current?.focus())
  }

  return <div className={'chat-workspace-split' + (drawerTarget ? ' has-drawer' : '')}>
    <section className={'chat-page ' + (hasMessages ? 'has-messages' : 'empty-state')}>
      {!hasMessages && <div className="empty-chat-intro"><span>BondSense</span><h1>我们要一起做些什么？</h1></div>}
      <div className="chat-messages" aria-live="polite">
        {messages.map((message) => {
          const parsed = message.role === 'assistant' ? splitThinkContent(message.content || '') : { thinking: '', answer: message.content }
          const streamThinking = thinkingByMessage[message.id] || message.thinking || ''
          const combinedThinking = [streamThinking.trim(), parsed.thinking.trim()].filter(Boolean).join('\n\n')
          const hasThinking = message.role === 'assistant' && (Boolean(combinedThinking) || message.status === 'pending')
          const isThinkingPhase = message.status === 'pending' && !parsed.answer
          const isExpanded = Boolean(thinkingExpanded[message.id])
          const renderedAnswer = message.role === 'assistant' ? linkifyNewsRefs(parsed.answer) : parsed.answer
          return <article className={'chat-message ' + message.role} key={message.id}>
            <span className="message-avatar">{message.role === 'assistant' ? 'B' : '你'}</span>
            <div className="message-body">
              <div className="message-meta"><strong>{message.role === 'assistant' ? 'BondSense' : '你'}</strong><time>{timeLabel(message.created_at)}</time></div>
              {hasThinking && <div className="message-thinking">
                <button type="button" className={'message-thinking-toggle' + (isThinkingPhase ? ' is-active' : '')} aria-expanded={isExpanded} onClick={() => setThinkingExpanded(current => ({ ...current, [message.id]: !isExpanded }))}>
                  <span className="thinking-dot" aria-hidden="true" />
                  <span>{isThinkingPhase ? '正在思考…' : '显示思路'}</span>
                  <span className="thinking-caret" aria-hidden="true">{isExpanded ? '▴' : '▾'}</span>
                </button>
                {isExpanded && <div className="message-thinking-body">
                  {combinedThinking ? <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>{combinedThinking}</ReactMarkdown> : <p>正在分析问题并调用市场数据工具…</p>}
                </div>}
              </div>}
              {(renderedAnswer || message.role === 'assistant') && <div className="message-bubble"><ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>{renderedAnswer || (message.status === 'pending' ? '' : '')}</ReactMarkdown></div>}
              {message.role === 'assistant' && message.charts && message.charts.length > 0 && <div className="chat-inline-charts">
                {message.charts.map(chart => <ChatInlineChartCard key={chart.id} chart={chart} />)}
              </div>}
              {message.attachments?.map(attachment => <button type="button" className="chat-message-attachment is-clickable" key={attachment.id} onClick={() => conversation && setDrawerTarget({ kind: 'attachment', conversationId: conversation.id, attachmentId: attachment.id, filename: attachment.original_filename })} title={`预览原文：${attachment.original_filename}`}><span className="chat-file-kind">{attachment.original_filename.split('.').pop()?.toUpperCase()}</span><span className="chat-attachment-name">{attachment.original_filename}</span><span className="chat-attachment-meta">{attachment.page_count ? `${attachment.page_count} 页` : fileSizeLabel(attachment.size_bytes)}</span></button>)}
              {message.role === 'assistant' && message.citations && message.citations.length > 0 && <div className="chat-citation-bar" aria-label="引用来源">
                <span className="chat-entity-label">引用来源</span>
                {message.citations.map((citation, idx) => (
                  <button
                    type="button"
                    key={citation.citation_id || `${citation.source_type}-${citation.news_id || citation.url || idx}`}
                    className={'chat-citation-pill is-' + citation.source_type}
                    onClick={() => {
                      if (citation.source_type === 'news' && citation.news_id) {
                        setDrawerTarget({ kind: 'news', newsId: citation.news_id, title: citation.title })
                      } else {
                        setDrawerTarget({ kind: 'web', citation })
                      }
                    }}
                    title={citation.title}
                  >
                    <span className="citation-badge">{citation.source_type === 'web' ? '网页' : '新闻'}</span>
                    <span className="citation-title">[{citation.index ?? idx + 1}] {citation.title}</span>
                  </button>
                ))}
              </div>}
              {message.role === 'assistant' && message.entities && message.entities.length > 0 && <div className="chat-entity-bar" aria-label="相关资产详情">
                <span className="chat-entity-label">相关资产</span>
                {message.entities.map(entity => <button type="button" key={entity.id} className={'chat-entity-pill' + (drawerTarget?.kind === 'entity' && drawerTarget.entity.id === entity.id ? ' active' : '')} onClick={() => setDrawerTarget({ kind: 'entity', entity })}>{entity.label}</button>)}
              </div>}
              {message.role === 'assistant' && message.status === 'completed' && !isReadOnlyProjectConversation && <div className="chat-message-toolbar">
                <button type="button" className="chat-save-card-btn" onClick={() => openSaveResearchCard(message)}>
                  保存为研究卡
                </button>
              </div>}
              {skillNamesForMessage(message).length ? <div className="message-skill-usage">本次使用：{skillNamesForMessage(message).join('、')}</div> : null}
              {message.status === 'failed' && <small>回复未完成：{message.error_code || '服务暂时不可用'}</small>}
            </div>
          </article>
        })}
      </div>
      {error && <p className="chat-error">{error}</p>}
      {savedCardNotice && <p className="chat-memory-notice">已保存研究卡「{savedCardNotice.title}」并归档至文件库 <Link to={`/file-library?cardId=${savedCardNotice.id}`}>去文件库查看</Link><button type="button" aria-label="关闭研究卡提示" onClick={() => setSavedCardNotice(null)}>×</button></p>}
      {memoryNotice && <p className="chat-memory-notice">{memoryNotice} <Link to="/custom/memory">查看记忆</Link><button type="button" aria-label="关闭记忆提示" onClick={() => setMemoryNotice('')}>×</button></p>}
      {isReadOnlyProjectConversation && <p className="chat-error">这是其他成员的项目会话，管理者仅可查看，不能继续发送或修改。</p>}
      {!isReadOnlyProjectConversation && <div className={`chat-composer-slot${focusHidden ? ' is-focus-hidden' : ''}`}>
        <div className="chat-composer-stack">
        <form className={'chat-composer' + (isDraggingFile ? ' is-dragging' : '')} onSubmit={submit} ref={formRef} inert={focusHidden ? true : undefined} aria-hidden={focusHidden || undefined} onDragOver={event => { if (isReplying) return; event.preventDefault(); setIsDraggingFile(true) }} onDragLeave={event => { if (!event.currentTarget.contains(event.relatedTarget as Node)) setIsDraggingFile(false) }} onDrop={event => { event.preventDefault(); setIsDraggingFile(false); if (!isReplying) chooseFiles(Array.from(event.dataTransfer.files)) }}>
          {(selectedSkills.length > 0 || pendingFiles.length > 0 || pendingLibraryFiles.length > 0) && <div className="chat-composer-chips">
            {selectedSkills.map(skill => <button key={skill.id} className="chat-skill-chip" type="button" onClick={() => toggleSkill(skill.id)} aria-label={`移除 Skill ${skill.name}`} title={`移除 ${skill.name}`}><span className="chip-icon">✳</span><span className="chip-label">{skill.name}</span><span className="chip-remove">×</span></button>)}
            {pendingFiles.map(file => <div className="chat-file-chip" key={`${file.name}-${file.size}-${file.lastModified}`} title={file.name}><span className="chat-file-kind">{file.name.split('.').pop()?.toUpperCase()}</span><span className="chip-label">{file.name}</span><span className="chip-size">{isUploadingFile ? '解析中' : fileSizeLabel(file.size)}</span><button type="button" onClick={() => { setPendingFiles(current => current.filter(item => item !== file)); uploadedFilesRef.current.delete(file) }} disabled={isReplying} aria-label={`移除附件 ${file.name}`}>×</button></div>)}
            {pendingLibraryFiles.map(item => <div className="chat-file-chip" key={item.id} title={`${item.source} · ${item.name}`}><span className="chat-file-kind">{libraryMountName(item).split('.').pop()?.toUpperCase()}</span><span className="chip-label">{libraryMountName(item)}</span><span className="chip-size">文件库{isUploadingFile ? ' · 挂载中' : ''}</span><button type="button" onClick={() => { setPendingLibraryFiles(current => current.filter(selected => selected.id !== item.id)); importedFilesRef.current.delete(item.id) }} disabled={isReplying} aria-label={`移除附件 ${libraryMountName(item)}`}>×</button></div>)}
          </div>}
          <textarea ref={textareaRef} value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); formRef.current?.requestSubmit() } }} placeholder="输入你的债券分析问题…" rows={2} />
          <div className="chat-composer-actions">
            <div className="chat-composer-toolbar">
              <button type="button" className="chat-skill-trigger" onClick={() => setSkillPickerOpen(open => { if (!open) setSkillSourceFilter('all'); return !open })} aria-expanded={skillPickerOpen} aria-label="Skills">✳ <span>Skills</span></button>
              <input ref={fileInputRef} type="file" accept=".pdf,.docx,.txt,.md,.csv" multiple className="chat-file-input" aria-label="选择文件附件" onChange={event => { chooseFiles(Array.from(event.target.files || [])); event.target.value = '' }} />
              <button type="button" className="chat-file-trigger" onClick={() => fileInputRef.current?.click()} disabled={isReplying || pendingFiles.length + pendingLibraryFiles.length >= 3} aria-label="添加文件附件" title="支持 PDF、DOCX、TXT、MD、CSV，最多 3 个">📎 <span>添加文件</span></button>
              <button type="button" className="chat-library-trigger" onClick={() => { setLibraryPage(1); setLibraryError(''); setLibraryPickerOpen(true); setSkillPickerOpen(false) }} disabled={isReplying || pendingFiles.length + pendingLibraryFiles.length >= 3} aria-label="从文件库添加">▤ <span>文件库</span></button>
            </div>
            <span className="composer-status">{isDraggingFile ? '松开以挂载文件' : isReplying ? '正在回复，可继续输入下一条消息' : 'BondSense · Agent 对话'}</span>
            <button type="submit" disabled={!conversation || ((!draft.trim() && !pendingFiles.length && !pendingLibraryFiles.length) || isReplying)} title={!conversation ? '会话加载中' : undefined} aria-label="发送消息">→</button>
          </div>
        </form>
        <ComplianceDisclaimer compact />
        </div>
      </div>}
      {!hasMessages && !isReadOnlyProjectConversation && <div className="chat-prompt-guide" aria-label="常用分析问题模板">
        <div className="chat-prompt-tabs" role="tablist" aria-label="问题分类">
          {CHAT_PROMPT_CATEGORIES.map(category => (
            <button
              key={category.id}
              type="button"
              role="tab"
              aria-selected={promptCategory === category.id}
              className={'chat-prompt-tab' + (promptCategory === category.id ? ' active' : '')}
              onClick={() => setPromptCategory(category.id)}
            >
              {category.label}
            </button>
          ))}
        </div>
        <div className="chat-prompt-grid">
          {activePromptCategory.templates.map(template => (
            <button
              key={template.id}
              type="button"
              className="chat-prompt-card"
              onClick={() => fillPromptDraft(template.prompt)}
            >
              <strong>{template.title}</strong>
              <span>{template.summary}</span>
            </button>
          ))}
        </div>
      </div>}
      {skillPickerOpen && createPortal(<div className="chat-skill-modal-layer">
        <button type="button" className="chat-skill-modal-backdrop" aria-label="关闭 Skills 选择器" onClick={() => setSkillPickerOpen(false)} />
        <aside className="chat-skill-picker" role="dialog" aria-label="选择本次对话使用的 Skills">
          <header><strong>选择本次对话使用的 Skills</strong><button type="button" className="chat-skill-close" aria-label="关闭 Skills" onClick={() => setSkillPickerOpen(false)}>×</button></header>
          <small>仅显示当前账号已启用的系统 Skill 和个人 Skill，最多选择 3 个，指令合计不超过 8000 字符。</small>
          <nav className="chat-skill-source-filter" aria-label="Skill 来源筛选">{([['all', '全部'], ['system', '系统 Skill'], ['mine', '我的 Skill']] as const).map(([key, label]) => <button key={key} type="button" className={skillSourceFilter === key ? 'active' : ''} aria-pressed={skillSourceFilter === key} onClick={() => setSkillSourceFilter(key)}>{label}</button>)}</nav>
          {skillLoadError && <p className="chat-error">{skillLoadError}<button type="button" onClick={loadChatSkillOptions}>重试</button></p>}
          {skillError && <p className="chat-error">{skillError}</p>}
          {visibleSkills.length ? <div className="chat-skill-list">{visibleSkills.map(skill => <button type="button" key={skill.id} className={'chat-skill-option' + (selectedSkillIds.includes(skill.id) ? ' selected' : '')} aria-pressed={selectedSkillIds.includes(skill.id)} onClick={() => toggleSkill(skill.id)} disabled={!selectedSkillIds.includes(skill.id) && selectedSkillIds.length >= 3}><span className="chat-skill-option-icon">✳</span><span className="chat-skill-option-copy"><b>{skill.name}</b><em>{skill.owner_type === 'system' ? '系统 Skill' : '个人 Skill'} · {skill.description}</em></span></button>)}</div> : !skillLoadError && <p>{availableSkills.length ? '当前来源下没有可用 Skill。' : '还没有可用 Skill。请先启用系统 Skill，或新建并启用个人 Skill。'}</p>}
        </aside>
      </div>, document.body)}
      {libraryPickerOpen && createPortal(<div className="chat-skill-modal-layer">
        <button type="button" className="chat-skill-modal-backdrop" aria-label="关闭文件库选择器" onClick={() => setLibraryPickerOpen(false)} />
        <aside className="chat-skill-picker chat-library-picker" role="dialog" aria-label="从文件库选择附件">
          <header><strong>从文件库选择附件</strong><button type="button" className="chat-skill-close" aria-label="关闭文件库" onClick={() => setLibraryPickerOpen(false)}>×</button></header>
          <small>可选当前账号的 PDF、DOCX、TXT、MD、CSV；政策文件使用已解析文本。单条消息最多挂载 3 个文件。</small>
          {libraryError && <p className="chat-error" role="alert">{libraryError}</p>}
          {libraryLoading ? <p>正在读取文件库…</p> : libraryData?.items.length ? <div className="chat-skill-list chat-library-list">{libraryData.items.map(item => {
            const selected = pendingLibraryFiles.some(file => file.id === item.id)
            return <button type="button" key={item.id} className={'chat-skill-option chat-library-option' + (selected ? ' selected' : '')} aria-pressed={selected} onClick={() => toggleLibraryFile(item)} disabled={!selected && pendingFiles.length + pendingLibraryFiles.length >= 3}><span className="chat-file-kind">{libraryMountName(item).split('.').pop()?.toUpperCase()}</span><span className="chat-skill-option-copy"><b title={item.name}>{item.name}</b><em>{item.source}{item.source_key === 'policy_document' ? ' · 解析文本' : ''}{item.size_bytes ? ` · ${fileSizeLabel(item.size_bytes)}` : ''}</em></span></button>
          })}</div> : <p>文件库中没有可挂载的文件。可先在对话中上传，或在其他功能中添加文件。</p>}
          <footer className="chat-library-footer"><div><button type="button" onClick={() => setLibraryPage(page => Math.max(1, page - 1))} disabled={libraryLoading || libraryPage <= 1}>上一页</button><span>{libraryPage} / {Math.max(1, Math.ceil((libraryData?.total ?? 0) / 50))}</span><button type="button" onClick={() => setLibraryPage(page => page + 1)} disabled={libraryLoading || libraryPage >= Math.ceil((libraryData?.total ?? 0) / 50)}>下一页</button></div><button type="button" onClick={() => setLibraryPickerOpen(false)}>完成</button></footer>
        </aside>
      </div>, document.body)}
      {saveCardMessage && createPortal(<div className="chat-skill-modal-layer">
        <button type="button" className="chat-skill-modal-backdrop" aria-label="关闭保存研究卡弹窗" onClick={() => !cardSaving && setSaveCardMessage(null)} />
        <form className="chat-skill-picker chat-research-card-modal" role="dialog" aria-label="保存为研究卡" onSubmit={submitResearchCard}>
          <header><strong>保存为研究卡并归档至文件库</strong><button type="button" className="chat-skill-close" aria-label="关闭" onClick={() => !cardSaving && setSaveCardMessage(null)}>×</button></header>
          <small>将保留当前结论、适用资产、时间区间、内嵌图表与引用来源，自动生成 Markdown 报告放入文件库。</small>
          {cardError && <p className="chat-error" role="alert">{cardError}</p>}
          <label className="chat-card-field">
            <span>研究卡标题</span>
            <input type="text" value={cardTitle} onChange={e => setCardTitle(e.target.value)} maxLength={200} required />
          </label>
          <div className="chat-card-field-row">
            <label className="chat-card-field">
              <span>适用资产</span>
              <select value={cardAssetKey} onChange={e => setCardAssetKey(e.target.value)}>
                <option value="cn_gov_bond">中国国债</option>
                <option value="credit_bond">信用债</option>
                <option value="treasury_futures">国债期货</option>
                <option value="us_treasury">美债</option>
                <option value="all">跨资产 / 债市综合</option>
              </select>
            </label>
            <label className="chat-card-field">
              <span>观察区间（可选）</span>
              <input type="text" value={cardDateRange} onChange={e => setCardDateRange(e.target.value)} placeholder="如 2026-11-01 ~ 2026-11-30" maxLength={80} />
            </label>
          </div>
          <footer className="chat-card-modal-footer">
            <button type="button" onClick={() => setSaveCardMessage(null)} disabled={cardSaving}>取消</button>
            <button type="submit" className="primary" disabled={cardSaving || !cardTitle.trim()}>{cardSaving ? '保存中…' : '保存并归档'}</button>
          </footer>
        </form>
      </div>, document.body)}
    </section>
    {drawerTarget && (
      <ChatContextDrawer
        target={drawerTarget}
        onClose={() => setDrawerTarget(null)}
        onAskFollowUp={fillPromptDraft}
      />
    )}
  </div>
}

type VisitorMessage = { id: string; role: 'user' | 'assistant'; content: string; created_at: string }

function VisitorChatPage() {
  const focusHidden = useWorkspaceFocusMode()
  const [searchParams, setSearchParams] = useSearchParams()
  const [draft, setDraft] = useState('')
  const [messages, setMessages] = useState<VisitorMessage[]>([])
  const [isReplying, setIsReplying] = useState(false)
  const [error, setError] = useState('')
  const initialSubmitted = useRef(false)
  const initialPrefillConsumed = useRef(false)

  useEffect(() => {
    const initialQuestion = searchParams.get('draft')?.trim()
    if (!initialQuestion || initialSubmitted.current) return
    initialSubmitted.current = true
    if (searchParams.has('prefill')) {
      initialPrefillConsumed.current = true
      const nextSearchParams = new URLSearchParams(searchParams)
      nextSearchParams.delete('prefill')
      setSearchParams(nextSearchParams, { replace: true })
    }
    void submitMessage(initialQuestion)
  }, [searchParams, setSearchParams])

  useEffect(() => {
    const prefill = searchParams.get('prefill')?.trim()
    if (!prefill || searchParams.has('draft') || initialPrefillConsumed.current) return
    initialPrefillConsumed.current = true
    setDraft(current => current || prefill)
    const nextSearchParams = new URLSearchParams(searchParams)
    nextSearchParams.delete('prefill')
    setSearchParams(nextSearchParams, { replace: true })
  }, [searchParams, setSearchParams])

  async function submitMessage(content: string) {
    if (isReplying) return
    const now = new Date().toISOString()
    const assistantId = uuid()
    const history = messages.map(({ role, content: messageContent }) => ({ role, content: messageContent }))
    setMessages(current => [...current,
      { id: uuid(), role: 'user', content, created_at: now },
      { id: assistantId, role: 'assistant', content: '', created_at: now },
    ])
    setError('')
    setIsReplying(true)
    try {
      await sendVisitorMessage(content, history, delta => {
        setMessages(current => current.map(message => message.id === assistantId ? { ...message, content: message.content + delta } : message))
      })
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : '发送消息失败')
      setMessages(current => current.filter(message => message.id !== assistantId))
    } finally {
      setIsReplying(false)
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const content = draft.trim()
    if (!content || isReplying) return
    setDraft('')
    void submitMessage(content)
  }

  const hasMessages = messages.length > 0
  return <section className={'chat-page ' + (hasMessages ? 'has-messages' : 'empty-state')}>
    {!hasMessages && <div className="empty-chat-intro"><span>BondSense</span><h1>我们要一起做些什么？</h1></div>}
    <div className="chat-messages" aria-live="polite">{messages.map(message => <article className={'chat-message ' + message.role} key={message.id}><span className="message-avatar">{message.role === 'assistant' ? 'B' : '你'}</span><div className="message-body"><div className="message-meta"><strong>{message.role === 'assistant' ? 'BondSense' : '你'}</strong><time>{timeLabel(message.created_at)}</time></div><div className="message-bubble">{message.content}</div></div></article>)}</div>
    {error && <p className="chat-error">{error}</p>}
    <div className={`chat-composer-slot${focusHidden ? ' is-focus-hidden' : ''}`}>
      <div className="chat-composer-stack">
        <form className="chat-composer" onSubmit={submit} inert={focusHidden ? true : undefined} aria-hidden={focusHidden || undefined}><textarea value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit() } }} placeholder="输入你的债券分析问题…" rows={2} /><div className="chat-composer-actions"><span className="composer-status">BondSense · Agent 对话 · 访客会话不会保存到历史记录</span><button type="submit" disabled={!draft.trim() || isReplying} aria-label="发送消息">↑</button></div></form>
        <ComplianceDisclaimer compact />
      </div>
    </div>
  </section>
}

export function ChatPage() {
  const { authEnabled, isAuthenticated } = useAuth()
  return authEnabled && !isAuthenticated ? <VisitorChatPage /> : <AuthenticatedChatPage />
}
