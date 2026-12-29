import { useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import ReactECharts from '@/components/ECharts'
import { fetchMacroData } from '@/api/market'
import { Skeleton } from '@/components/ui'
import {
  CHART_BRUSH_OPTION,
  ChartRangePopover,
  activateChartBrush,
  buildRangeMarkArea,
  clearChartBrush,
  parseBrushEndSelection,
} from './ChartRangeAskBar'

const SUBPANE_OPTS = { renderer: 'svg' as const }
const SUBPANE_STYLE = { height: 156 }

interface MacroIndicatorSubPaneProps {
  code: string
  name: string
  onClose: () => void
  onAskInline?: (prompt: string) => void
}

export function MacroIndicatorSubPane({ code, name, onClose, onAskInline }: MacroIndicatorSubPaneProps) {
  const [rangeStart, setRangeStart] = useState('')
  const [rangeEnd, setRangeEnd] = useState('')
  const [rangeAnchorX, setRangeAnchorX] = useState<number | null>(null)
  const chartRef = useRef<{ dispatchAction?: (action: { type: string; [key: string]: unknown }) => void } | null>(null)

  useEffect(() => {
    setRangeStart('')
    setRangeEnd('')
    setRangeAnchorX(null)
  }, [code])

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['market-research', 'macro-subpane', code],
    queryFn: () => fetchMacroData([code], '202201', '202612'),
    staleTime: 10 * 60 * 1000,
  })

  const indicator = data?.indicators?.[0]
  const points = indicator?.data ?? []
  const dates = useMemo(() => points.map((p: { datestr: string }) => p.datestr), [points])
  const values = useMemo(() => points.map((p: { value: number | null }) => p.value), [points])
  const latest = points.length ? points[points.length - 1] : null
  const isPct = name.includes('增速') || name.includes('(%)') || name.includes('%')

  const option = useMemo(() => {
    if (dates.length < 2) return null
    return {
      animationDuration: 220,
      toolbox: { show: false },
      brush: CHART_BRUSH_OPTION,
      tooltip: {
        trigger: 'axis',
        confine: true,
        extraCssText: 'z-index: 15 !important;',
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12, fontFamily: 'ui-monospace, Consolas, monospace' },
        valueFormatter: (v: number | null) => (v == null ? '—' : isPct ? `${v}%` : String(v)),
      },
      grid: { left: 14, right: 62, top: 28, bottom: 22 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: dates,
        axisLabel: {
          color: 'var(--text-muted)',
          fontSize: 12,
          hideOverlap: true,
          fontFamily: 'ui-monospace, Consolas, monospace',
        },
        axisTick: { show: false },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
        splitLine: { show: true, lineStyle: { color: 'var(--border-subtle)' } },
      },
      yAxis: {
        type: 'value',
        position: 'right',
        scale: true,
        splitNumber: 3,
        axisLabel: {
          color: 'var(--text-muted)',
          fontSize: 12,
          fontFamily: 'ui-monospace, Consolas, monospace',
          formatter: (v: number) => (isPct ? `${v}%` : `${v}`),
        },
        axisTick: { show: false },
        axisLine: { show: true, lineStyle: { color: 'var(--border-default)' } },
        splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
      },
      series: [
        {
          name,
          type: 'line',
          smooth: 0.15,
          showSymbol: false,
          data: values,
          lineStyle: { color: 'var(--chart-1)', width: 1.7 },
          itemStyle: { color: 'var(--chart-1)' },
          areaStyle: { color: 'var(--chart-1)/8' },
          markArea: buildRangeMarkArea(rangeStart, rangeEnd),
        },
      ],
    }
  }, [dates, values, name, isPct, rangeStart, rangeEnd])

  useEffect(() => {
    if (chartRef.current && option) {
      activateChartBrush(chartRef.current)
    }
  }, [option])

  return (
    <div className="tv-macro-subpane" aria-label={`宏观指标副图：${name}`}>
      <div className="tv-subpane-legend">
        <div className="tv-subpane-legend-left">
          <span>宏观副图</span>
          <strong>{indicator?.name || name}</strong>
          {latest && (
            <em>
              {latest.value}
              {isPct ? '%' : ''} · {latest.datestr}
            </em>
          )}
        </div>
        <button type="button" className="tv-subpane-close" onClick={onClose} aria-label="移除宏观副图">
          ×
        </button>
      </div>
      {isLoading ? (
        <div className="tv-chart-skeleton">
          <Skeleton height="140px" variant="rectangular" />
        </div>
      ) : isError ? (
        <div className="tv-empty-state">
          宏观指标加载失败{' '}
          <button type="button" onClick={() => void refetch()}>
            重试
          </button>
        </div>
      ) : option ? (
        <div className="tv-chart-canvas-wrap">
          <ReactECharts
            opts={SUBPANE_OPTS}
            option={option}
            notMerge={true}
            style={SUBPANE_STYLE}
            onChartReady={(instance: {
              dispatchAction?: (action: { type: string; [key: string]: unknown }) => void
            }) => {
              chartRef.current = instance
              activateChartBrush(instance)
            }}
            onEvents={{
              brushEnd: (params: { areas?: Array<{ coordRange?: [number, number]; range?: [number, number] }> }) => {
                const next = parseBrushEndSelection(params, dates)
                if (next) {
                  setRangeStart(next.start)
                  setRangeEnd(next.end)
                  setRangeAnchorX(next.anchorX)
                  clearChartBrush(chartRef.current)
                  chartRef.current?.dispatchAction?.({ type: 'hideTip' })
                } else {
                  setRangeStart('')
                  setRangeEnd('')
                  setRangeAnchorX(null)
                }
              },
            }}
          />
          <ChartRangePopover
            assetLabel="宏观经济"
            metricLabel={indicator?.name || name}
            unit={isPct ? '%' : ''}
            dates={dates}
            values={values}
            rangeStart={rangeStart}
            rangeEnd={rangeEnd}
            anchorX={rangeAnchorX}
            onAskInline={onAskInline}
            onClose={() => {
              setRangeStart('')
              setRangeEnd('')
              setRangeAnchorX(null)
              clearChartBrush(chartRef.current)
            }}
          />
        </div>
      ) : (
        <div className="tv-empty-state">该宏观指标暂无足够历史序列</div>
      )}
    </div>
  )
}
