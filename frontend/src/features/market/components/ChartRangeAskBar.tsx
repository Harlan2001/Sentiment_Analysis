import { FormEvent, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import './market-research-view.css'

export interface ChartRangeContext {
  assetLabel: string
  metricLabel: string
  tenor?: string
  unit: string
  dates: string[]
  values?: Array<number | null>
  rangeStart: string
  rangeEnd: string
  onRangeChange: (start: string, end: string) => void
  onClearRange: () => void
}

function withAlpha(color: string, pct: number, hexAlpha: string): string {
  return color.startsWith('var(--') ? `${color}/${pct}` : `${color}${hexAlpha}`
}

export function buildChartBrushOption(accent = 'var(--accent)') {
  return {
    toolbox: [],
    xAxisIndex: 'all',
    brushType: 'lineX',
    brushMode: 'single',
    transformable: true,
    brushStyle: {
      borderWidth: 1.5,
      color: withAlpha(accent, 13, '21'),
      borderColor: withAlpha(accent, 78, 'c7'),
    },
    throttleType: 'debounce',
    throttleDelay: 50,
  }
}

export const CHART_BRUSH_OPTION = buildChartBrushOption()

export type BrushChartInstance = {
  dispatchAction?: (action: { type: string; [key: string]: unknown }) => void
}

export function activateChartBrush(instance: BrushChartInstance | null) {
  if (!instance?.dispatchAction) return
  instance.dispatchAction({
    type: 'takeGlobalCursor',
    key: 'brush',
    brushOption: {
      brushType: 'lineX',
      brushMode: 'single',
    },
  })
}

export function clearChartBrush(instance: BrushChartInstance | null) {
  if (!instance?.dispatchAction) return
  instance.dispatchAction({ type: 'brush', areas: [] })
}

export function deactivateChartBrush(instance: BrushChartInstance | null) {
  if (!instance?.dispatchAction) return
  instance.dispatchAction({ type: 'brush', areas: [] })
  instance.dispatchAction({ type: 'takeGlobalCursor' })
}

export interface BrushSelectionResult {
  start: string
  end: string
  anchorX: number | null
}

export function parseBrushEndSelection(
  params: { areas?: Array<{ coordRange?: [number, number]; range?: [number, number] }> },
  dates: string[]
): BrushSelectionResult | null {
  const area = params?.areas?.[0]
  const coordRange = area?.coordRange
  if (!Array.isArray(coordRange) || coordRange.length < 2 || dates.length < 2) return null
  const rawStart = Math.round(Math.min(coordRange[0], coordRange[1]))
  const rawEnd = Math.round(Math.max(coordRange[0], coordRange[1]))
  const startIdx = Math.max(0, Math.min(dates.length - 1, rawStart))
  const endIdx = Math.max(0, Math.min(dates.length - 1, rawEnd))
  if (startIdx === endIdx) return null
  const pxRange = area?.range
  const anchorX = Array.isArray(pxRange) && pxRange.length >= 2 ? Math.max(pxRange[0], pxRange[1]) : null
  return {
    start: dates[startIdx],
    end: dates[endIdx],
    anchorX,
  }
}

export function buildRangeMarkArea(start: string, end: string, accent = 'var(--accent)') {
  if (!start || !end) return undefined
  return {
    silent: true,
    itemStyle: {
      color: withAlpha(accent, 13, '21'),
      borderColor: withAlpha(accent, 72, 'b8'),
      borderWidth: 1,
      borderType: 'dashed',
    },
    data: [[{ xAxis: start }, { xAxis: end }]],
  }
}

function formatChangeSummary(
  dates: string[],
  values: Array<number | null> | undefined,
  start: string,
  end: string,
  unit: string
): string {
  if (!values || !values.length) return ''
  const sIdx = dates.indexOf(start)
  const eIdx = dates.indexOf(end)
  if (sIdx < 0 || eIdx < 0) return ''
  const sVal = values[sIdx]
  const eVal = values[eIdx]
  if (sVal == null || eVal == null) return ''
  const diff = eVal - sVal
  if (unit === '%') {
    const bp = diff * 100
    return `（${sVal.toFixed(3)}% → ${eVal.toFixed(3)}%，${bp >= 0 ? '+' : ''}${bp.toFixed(1)}bp）`
  }
  return `（${sVal.toFixed(2)}${unit} → ${eVal.toFixed(2)}${unit}，${diff >= 0 ? '+' : ''}${diff.toFixed(2)}${unit}）`
}

interface ChartRangePopoverProps {
  assetLabel: string
  metricLabel: string
  tenor?: string
  unit: string
  dates: string[]
  values?: Array<number | null>
  rangeStart: string
  rangeEnd: string
  anchorX?: number | null
  onClose: () => void
  onAskInline?: (prompt: string) => void
}

/** TradingView 风格悬浮区间追问弹窗：紧贴框选区域右侧弹出。 */
export function ChartRangePopover({
  assetLabel,
  metricLabel,
  tenor,
  unit,
  dates,
  values,
  rangeStart,
  rangeEnd,
  anchorX,
  onClose,
  onAskInline,
}: ChartRangePopoverProps) {
  const navigate = useNavigate()
  const [customQuestion, setCustomQuestion] = useState('')
  const popoverRef = useRef<HTMLDivElement | null>(null)

  const validDates = useMemo(() => dates.filter(Boolean), [dates])
  const hasRange = Boolean(rangeStart && rangeEnd && validDates.includes(rangeStart) && validDates.includes(rangeEnd))

  useEffect(() => {
    if (!hasRange) return
    const onOutsideMouseDown = (event: MouseEvent) => {
      if (popoverRef.current && popoverRef.current.contains(event.target as Node)) return
      onClose()
    }
    document.addEventListener('mousedown', onOutsideMouseDown, true)
    return () => document.removeEventListener('mousedown', onOutsideMouseDown, true)
  }, [hasRange, onClose])

  if (!hasRange) return null

  const ordered = rangeStart <= rangeEnd ? { start: rangeStart, end: rangeEnd } : { start: rangeEnd, end: rangeStart }
  const changeText = formatChangeSummary(validDates, values, ordered.start, ordered.end, unit)
  const contextTag = `[研究上下文 | 资产：${assetLabel}${tenor ? ` · ${tenor}` : ''} | 指标：${metricLabel} | 单位：${unit} | 区间：${ordered.start} 至 ${ordered.end}${changeText}]`

  const launchPrompt = (prompt: string, prefillOnly = false) => {
    if (onAskInline) {
      onAskInline(prompt)
      setCustomQuestion('')
      onClose()
      return
    }
    const params = prefillOnly ? new URLSearchParams({ prefill: prompt }) : new URLSearchParams({ draft: prompt })
    navigate(`/chat?${params.toString()}`)
  }

  const handleCustomSubmit = (event: FormEvent) => {
    event.preventDefault()
    const trimmed = customQuestion.trim()
    if (!trimmed) return
    launchPrompt(`${contextTag}\n${trimmed}`, false)
  }

  // Clamp horizontal position so popover sits cleanly beside the brushed box without overflowing right edge
  const leftStyle =
    anchorX != null && Number.isFinite(anchorX)
      ? `min(max(${Math.round(anchorX + 12)}px, 16px), calc(100% - 284px))`
      : '50%'

  return (
    <div
      ref={popoverRef}
      className="tv-range-popover"
      style={{ left: leftStyle }}
      role="dialog"
      aria-label="区间 AI 追问菜单"
    >
      <header className="tv-range-popover-head">
        <span>
          {ordered.start} ~ {ordered.end}
          {changeText && <em>{changeText}</em>}
        </span>
        <button type="button" onClick={onClose} aria-label="清除框选区间">
          ×
        </button>
      </header>
      <div className="tv-range-popover-actions">
        <button
          type="button"
          onClick={() =>
            launchPrompt(
              `${contextTag}\n请解释该区间内 ${assetLabel}${tenor ? ` ${tenor}` : ''} ${metricLabel} 的变化原因。请严格结合区间内已公开的新闻与数据（不得引用 ${ordered.end} 之后发布的材料），按「判断、依据、反向证据、后续关注」四段给出分析。`
            )
          }
        >
          <span className="tv-sparkle" aria-hidden="true">
            ✦
          </span>
          <span>解释这段走势变化</span>
        </button>
        <button
          type="button"
          onClick={() =>
            launchPrompt(
              `${contextTag}\n请梳理 ${ordered.start} 至 ${ordered.end} 期间与 ${assetLabel}${tenor ? ` ${tenor}` : ''} 相关的关键新闻、政策与宏观事件，按时间顺序列出事件、影响方向及对 ${metricLabel} 的传导逻辑。`
            )
          }
        >
          <span className="tv-sparkle" aria-hidden="true">
            ✦
          </span>
          <span>查找同期关键事件</span>
        </button>
        <button
          type="button"
          onClick={() =>
            launchPrompt(
              `${contextTag}\n请分析该区间内 ${assetLabel}${tenor ? ` ${tenor}` : ''} 的核心驱动信号、跨资产联动表现及需要警惕的反向风险。`
            )
          }
        >
          <span className="tv-sparkle" aria-hidden="true">
            ✦
          </span>
          <span>分析该区间信号与联动</span>
        </button>
      </div>
      <form className="tv-range-popover-input" onSubmit={handleCustomSubmit}>
        <input
          type="text"
          value={customQuestion}
          onChange={(e) => setCustomQuestion(e.target.value)}
          placeholder="围绕这段区间自由追问…"
          aria-label="围绕这段区间自由追问"
        />
        <button type="submit" disabled={!customQuestion.trim()} aria-label="发送区间追问">
          →
        </button>
      </form>
    </div>
  )
}

export function ChartRangeAskBar({
  assetLabel,
  metricLabel,
  tenor,
  unit,
  dates,
  values,
  rangeStart,
  rangeEnd,
  onRangeChange,
  onClearRange,
}: ChartRangeContext) {
  const navigate = useNavigate()

  const validDates = useMemo(() => dates.filter(Boolean), [dates])
  const hasRange = Boolean(rangeStart && rangeEnd && validDates.includes(rangeStart) && validDates.includes(rangeEnd))

  const orderedRange = useMemo(() => {
    if (!hasRange) return { start: '', end: '' }
    return rangeStart <= rangeEnd ? { start: rangeStart, end: rangeEnd } : { start: rangeEnd, end: rangeStart }
  }, [hasRange, rangeStart, rangeEnd])

  const changeText = useMemo(
    () => (hasRange ? formatChangeSummary(validDates, values, orderedRange.start, orderedRange.end, unit) : ''),
    [hasRange, validDates, values, orderedRange, unit]
  )

  if (validDates.length < 2) return null

  const contextTag = `[研究上下文 | 资产：${assetLabel}${tenor ? ` · ${tenor}` : ''} | 指标：${metricLabel} | 单位：${unit} | 区间：${orderedRange.start} 至 ${orderedRange.end}${changeText}]`

  const openChat = (mode: 'explain' | 'events' | 'free') => {
    if (!hasRange) return
    let prompt = ''
    if (mode === 'explain') {
      prompt = `${contextTag}\n请解释该区间内 ${assetLabel}${tenor ? ` ${tenor}` : ''} ${metricLabel} 的变化原因。请严格结合区间内已公开的新闻与数据（不得引用 ${orderedRange.end} 之后发布的材料），按「判断、依据、反向证据、后续关注」四段给出分析。`
    } else if (mode === 'events') {
      prompt = `${contextTag}\n请梳理 ${orderedRange.start} 至 ${orderedRange.end} 期间与 ${assetLabel}${tenor ? ` ${tenor}` : ''} 相关的关键新闻、政策与宏观事件，按时间顺序列出事件、影响方向及对 ${metricLabel} 的传导逻辑。`
    } else {
      prompt = `${contextTag}\n我想进一步追问：`
    }
    const params = mode === 'free' ? new URLSearchParams({ prefill: prompt }) : new URLSearchParams({ draft: prompt })
    navigate(`/chat?${params.toString()}`)
  }

  return (
    <div className="chart-range-ask-bar" aria-label="图表区间框选与 AI 追问">
      <div className="chart-range-selectors">
        <span className="chart-range-label">区间追问</span>
        <select
          aria-label="起始日期"
          value={rangeStart}
          onChange={(e) => {
            const nextStart = e.target.value
            const nextEnd = rangeEnd || validDates[validDates.length - 1]
            onRangeChange(nextStart, nextEnd)
          }}
        >
          <option value="">选择起始日</option>
          {validDates.map((d) => (
            <option key={`start-${d}`} value={d}>
              {d}
            </option>
          ))}
        </select>
        <span className="chart-range-sep">→</span>
        <select
          aria-label="结束日期"
          value={rangeEnd}
          onChange={(e) => {
            const nextEnd = e.target.value
            const nextStart = rangeStart || validDates[0]
            onRangeChange(nextStart, nextEnd)
          }}
        >
          <option value="">选择结束日</option>
          {validDates.map((d) => (
            <option key={`end-${d}`} value={d}>
              {d}
            </option>
          ))}
        </select>
        {hasRange && (
          <button type="button" className="chart-range-clear" onClick={onClearRange}>
            清除区间
          </button>
        )}
      </div>

      {hasRange ? (
        <div className="chart-range-actions">
          <span className="chart-range-summary">
            已选 {orderedRange.start} ~ {orderedRange.end}
            {changeText}
          </span>
          <button type="button" className="chart-range-btn is-primary" onClick={() => openChat('explain')}>
            解释这段变化
          </button>
          <button type="button" className="chart-range-btn" onClick={() => openChat('events')}>
            找同期事件
          </button>
          <button type="button" className="chart-range-btn" onClick={() => openChat('free')}>
            自由追问
          </button>
        </div>
      ) : (
        <span className="chart-range-hint">在图上按住鼠标左键横向拖动即可框选区间并弹出追问菜单</span>
      )}
    </div>
  )
}
