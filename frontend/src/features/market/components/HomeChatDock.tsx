import { FormEvent, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useWorkspaceFocusMode } from '@/shell/WorkspaceFocusContext'

type HomeChatDockProps = {
  placeholder: string
  className?: string
}

/**
 * 右下角「✦ 问 AI」紧凑实底胶囊：
 * 默认收起，绝不遮挡正文与列表；点击后向上弹出不透明独立提问窗，回车直达完整 AI 对话。
 */
export function HomeChatDock({ placeholder, className = '' }: HomeChatDockProps) {
  const navigate = useNavigate()
  const rootRef = useRef<HTMLDivElement>(null)
  const formRef = useRef<HTMLFormElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const [open, setOpen] = useState(false)
  const [question, setQuestion] = useState('')
  const focusHidden = useWorkspaceFocusMode()

  useEffect(() => {
    if (focusHidden && open) setOpen(false)
  }, [focusHidden, open])

  useEffect(() => {
    if (!open) return
    const timer = window.setTimeout(() => textareaRef.current?.focus(), 20)
    const onPointerDown = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false)
      }
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.clearTimeout(timer)
      document.removeEventListener('mousedown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  function submitQuestion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const draft = question.trim()
    setOpen(false)
    setQuestion('')
    navigate(draft ? `/chat?draft=${encodeURIComponent(draft)}` : '/chat')
  }

  return (
    <div
      ref={rootRef}
      className={`home-chat-fab ${className}`.trim()}
      data-focus-hidden={focusHidden || undefined}
      inert={focusHidden ? true : undefined}
      aria-hidden={focusHidden || undefined}
    >
      {open && (
        <form className="home-chat-popover" onSubmit={submitQuestion} ref={formRef}>
          <div className="home-chat-popover-head">
            <span className="home-chat-popover-title">✦ BondSense · 问 AI</span>
            <button
              type="button"
              className="home-chat-popover-close"
              onClick={() => setOpen(false)}
              aria-label="收起提问窗"
            >
              ×
            </button>
          </div>
          <textarea
            ref={textareaRef}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault()
                formRef.current?.requestSubmit()
              }
            }}
            placeholder={placeholder}
            rows={3}
          />
          <div className="home-chat-popover-foot">
            <span className="home-chat-popover-hint">Enter 发送 · Shift+Enter 换行</span>
            <button
              type="submit"
              className="home-chat-popover-send"
              disabled={!question.trim()}
              aria-label="进入新会话"
            >
              发送 ↑
            </button>
          </div>
        </form>
      )}
      <button
        type="button"
        className={`home-chat-fab-trigger${open ? ' is-active' : ''}`}
        onClick={() => setOpen((prev) => !prev)}
        aria-expanded={open}
        aria-label={open ? '收起 AI 提问窗' : '打开 AI 提问窗'}
      >
        <span className="home-chat-fab-spark" aria-hidden="true">✦</span>
        <span>问 AI</span>
      </button>
    </div>
  )
}