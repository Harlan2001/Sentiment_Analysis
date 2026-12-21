import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '@/contexts/AuthContext'
import type { HomeWidgetId } from './homeLayout'

const GUIDE_VERSION = 'v1'
const HIGHLIGHT_CLASS = 'home-guide-highlight'

interface GuideStep {
  id: string
  badge: string
  widget?: HomeWidgetId
  selector?: string
  title: string
  detail: string
  actionLabel?: string
  actionType?: 'open-market' | 'customize'
}

const STEPS: GuideStep[] = [
  {
    id: 'path',
    badge: '研究路径',
    selector: '.home-research-path',
    title: '三步递进研究路径',
    detail:
      '按「发现变化 → 查看证据 → 深入研究」串联首页卡片，点击上方任一阶段即可直达对应模块；左侧「市场资讯 / 多资产看板」分别对应全量新闻流与四资产看板。',
  },
  {
    id: 'market',
    badge: '市场快照',
    widget: 'market_snapshot',
    title: '先看四资产市场变化',
    detail:
      '横向对比中国国债、信用债、国债期货与美债最近有效快照及各自数据日期；点击任意资产卡可直接进入同屏投研看板。',
    actionLabel: '去市场看板',
    actionType: 'open-market',
  },
  {
    id: 'news',
    badge: '原始证据',
    widget: 'top_news',
    title: '再读重点新闻与证据',
    detail: '点击标题查看新闻原文与分资产影响状态，不把未分析当成中性；新闻旁的「问 AI」仅预填问题，确认后才发送。',
  },
  {
    id: 'rankings',
    badge: '驱动因子',
    widget: 'research_rankings',
    title: '找到推动因素与主线',
    detail: '从活跃因子和多空证据排行榜继续下钻关联新闻与历史走势，活跃度仅反映讨论热度，不代表历史有效性。',
  },
  {
    id: 'chat',
    badge: 'AI 追问',
    selector: '.home-agent-chat-dock',
    title: '随时发起上下文 AI 追问',
    detail:
      '点击右下角「✦ 问 AI」即可原地展开提问窗进入完整对话（含走势小图、原文抽屉与研究卡留存）；点击左边缘居中把手可将左侧导航向左缩窄为图标栏。',
  },
  {
    id: 'customize',
    badge: '个性排版',
    selector: '.home-primary-action',
    title: '按自己的习惯安排工作台',
    detail: '登录后可增删 7 类真实研究卡片、拖拽位置、调整宽高，所有修改先保留草稿，确认后再保存到账号。',
    actionLabel: '自定义工作台',
    actionType: 'customize',
  },
]

function readDismissed(key: string) {
  try {
    return window.localStorage.getItem(key) === 'dismissed'
  } catch {
    return false
  }
}

function writeDismissed(key: string) {
  try {
    window.localStorage.setItem(key, 'dismissed')
  } catch {
    /* UI still works without storage. */
  }
}

function resolveTargetElement(step: GuideStep): HTMLElement | null {
  const selector = step.widget ? `[data-home-widget="${step.widget}"]` : step.selector
  if (!selector) return null
  const el = document.querySelector(selector)
  return el instanceof HTMLElement ? el : null
}

function scrollTargetIntoView(element: HTMLElement | null) {
  if (!element || typeof element.scrollIntoView !== 'function') return
  const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  element.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'center' })
}

export function HomeGuide({
  visibleIds,
  editing,
  requestId,
  onCustomize,
}: {
  visibleIds: HomeWidgetId[]
  editing: boolean
  requestId: number
  onCustomize: () => void
}) {
  const navigate = useNavigate()
  const auth = useAuth()
  const scope = auth.authEnabled ? (auth.username ?? 'visitor') : 'shared-admin'
  const storageKey = `home-guide:${GUIDE_VERSION}:${scope}`
  const steps = useMemo(() => STEPS.filter((step) => !step.widget || visibleIds.includes(step.widget)), [visibleIds])
  const [open, setOpen] = useState(false)
  const [index, setIndex] = useState(0)

  const close = useCallback(
    (persist = true) => {
      if (persist) writeDismissed(storageKey)
      setOpen(false)
    },
    [storageKey]
  )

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

  const activeStep = open && !editing && steps.length ? steps[Math.min(index, steps.length - 1)] : null

  // 高亮并平滑定位当前步骤对应的真实区域，切步或关闭时清理
  useEffect(() => {
    if (!activeStep) return
    const target = resolveTargetElement(activeStep)
    if (!target) return
    target.classList.add(HIGHLIGHT_CLASS)
    scrollTargetIntoView(target)
    return () => {
      target.classList.remove(HIGHLIGHT_CLASS)
    }
  }, [activeStep])

  // 键盘支持：Esc 跳过关闭，← / → 切换步骤
  useEffect(() => {
    if (!activeStep) return
    const onKeyDown = (event: KeyboardEvent) => {
      const tag = (event.target as HTMLElement | null)?.tagName
      const inEditable =
        tag === 'INPUT' || tag === 'TEXTAREA' || (event.target as HTMLElement | null)?.isContentEditable
      if (event.key === 'Escape') {
        event.preventDefault()
        close()
        return
      }
      if (inEditable) return
      if (event.key === 'ArrowRight' && index < steps.length - 1) {
        event.preventDefault()
        setIndex((value) => Math.min(steps.length - 1, value + 1))
      } else if (event.key === 'ArrowLeft' && index > 0) {
        event.preventDefault()
        setIndex((value) => Math.max(0, value - 1))
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [activeStep, close, index, steps.length])

  if (!activeStep) return null
  const safeIndex = Math.min(index, steps.length - 1)
  const progressPct = Math.round(((safeIndex + 1) / steps.length) * 100)

  function performAction() {
    if (!activeStep?.actionType) return
    if (activeStep.actionType === 'customize') {
      close()
      onCustomize()
      return
    }
    if (activeStep.actionType === 'open-market') {
      close()
      navigate('/info')
    }
  }

  return (
    <aside className="home-guide" aria-label="首页使用引导" aria-live="polite">
      <div className="home-guide-head">
        <span className="home-guide-badge">{activeStep.badge}</span>
        <span className="home-guide-progress">
          步骤 {safeIndex + 1} / {steps.length}
        </span>
        <button type="button" className="home-guide-close" aria-label="关闭引导" onClick={() => close()}>
          ×
        </button>
      </div>
      <div className="home-guide-bar" aria-hidden="true">
        <i style={{ width: `${progressPct}%` }} />
      </div>
      <strong>{activeStep.title}</strong>
      <p>{activeStep.detail}</p>
      <div className="home-guide-dots" role="tablist" aria-label="引导步骤切换">
        {steps.map((item, idx) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={idx === safeIndex}
            aria-label={`第 ${idx + 1} 步：${item.title}`}
            className={idx === safeIndex ? 'active' : idx < safeIndex ? 'done' : ''}
            onClick={() => setIndex(idx)}
          />
        ))}
      </div>
      <div className="home-guide-actions">
        {activeStep.actionLabel && (
          <button type="button" onClick={performAction}>
            {activeStep.actionLabel}
          </button>
        )}
        {safeIndex > 0 && (
          <button type="button" onClick={() => setIndex((value) => Math.max(0, value - 1))}>
            上一步
          </button>
        )}
        {safeIndex < steps.length - 1 ? (
          <button type="button" className="primary" onClick={() => setIndex((value) => value + 1)}>
            下一步
          </button>
        ) : (
          <button type="button" className="primary" onClick={() => close()}>
            完成
          </button>
        )}
        <button type="button" className="quiet" onClick={() => close()}>
          跳过
        </button>
      </div>
    </aside>
  )
}
