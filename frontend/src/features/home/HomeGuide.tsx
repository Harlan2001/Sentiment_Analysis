import { useEffect, useMemo, useState } from 'react'
import { useAuth } from '@/contexts/AuthContext'
import type { HomeWidgetId } from './homeLayout'

const GUIDE_VERSION = 'v1'

const STEPS: Array<{ target?: HomeWidgetId; title: string; detail: string; action: string }> = [
  { target: 'market_snapshot', title: '先看市场变化', detail: '比较四资产最近有效快照，注意每项自己的数据日期。', action: '定位市场卡片' },
  { target: 'top_news', title: '再读重点新闻与证据', detail: '点击标题查看原文和已有分析，不把缺失分析当成中性。', action: '定位新闻卡片' },
  { target: 'research_rankings', title: '找到推动因素', detail: '从活跃因子和多空证据继续下钻，活跃度不等于历史有效性。', action: '定位排行榜' },
  { target: 'top_news', title: '带着上下文问 AI', detail: '新闻旁的“问 AI”只预填问题，确认后才发送。', action: '查看提问入口' },
  { title: '按自己的习惯安排工作台', detail: '登录后可增删卡片、拖动位置、调整宽高，并显式保存到账号。', action: '自定义工作台' },
]

function readDismissed(key: string) {
  try { return window.localStorage.getItem(key) === 'dismissed' } catch { return false }
}

function writeDismissed(key: string) {
  try { window.localStorage.setItem(key, 'dismissed') } catch { /* UI still works without storage. */ }
}

export function HomeGuide({ visibleIds, editing, requestId, onCustomize }: {
  visibleIds: HomeWidgetId[]
  editing: boolean
  requestId: number
  onCustomize: () => void
}) {
  const auth = useAuth()
  const scope = auth.authEnabled ? auth.username ?? 'visitor' : 'shared-admin'
  const storageKey = `home-guide:${GUIDE_VERSION}:${scope}`
  const steps = useMemo(() => STEPS.filter((step) => !step.target || visibleIds.includes(step.target)), [visibleIds])
  const [open, setOpen] = useState(false)
  const [index, setIndex] = useState(0)

  useEffect(() => {
    if (auth.isLoading || editing) return
    setIndex(0)
    setOpen(!readDismissed(storageKey))
  }, [storageKey, auth.isLoading]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (requestId > 0 && !editing) {
      setIndex(0)
      setOpen(true)
    }
  }, [requestId, editing])

  useEffect(() => {
    if (editing) setOpen(false)
  }, [editing])

  useEffect(() => {
    if (index >= steps.length) setIndex(0)
  }, [steps.length, index])

  if (!open || editing || !steps.length) return null
  const step = steps[Math.min(index, steps.length - 1)]

  function close(persist = true) {
    if (persist) writeDismissed(storageKey)
    setOpen(false)
  }

  function performAction() {
    if (!step.target) {
      close()
      onCustomize()
      return
    }
    const target = document.querySelector(`[data-home-widget="${step.target}"]`)
    if (target instanceof HTMLElement) {
      const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
      target.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'center' })
      target.focus({ preventScroll: true })
    }
  }

  return (
    <aside className="home-guide" aria-label="首页使用引导" aria-live="polite">
      <div className="home-guide-progress">步骤 {index + 1} / {steps.length}</div>
      <strong>{step.title}</strong>
      <p>{step.detail}</p>
      <div className="home-guide-actions">
        <button type="button" onClick={performAction}>{step.action}</button>
        {index < steps.length - 1
          ? <button type="button" onClick={() => setIndex((value) => value + 1)}>下一步</button>
          : <button type="button" onClick={() => close()}>完成</button>}
        <button type="button" className="quiet" onClick={() => close()}>跳过</button>
      </div>
    </aside>
  )
}
