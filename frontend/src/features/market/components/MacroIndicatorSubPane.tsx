import { useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import ReactECharts from '@/components/ECharts'
import { fetchMacroData } from '@/api/market'
import { Skeleton } from '@/components/ui'
import {
  CHART_BRUSH_OPTION,
  ChartRangePopover,
  activateChartBrush,
  clearChartBrush,
  parseBrushEndSelection,
} from './ChartRangeAskBar'

interface MacroIndicatorSubPaneProps {
  code: string
  name: string
  onClose: () => void
}

export function MacroIndicatorSubPane({ code, name, onClose }: MacroIndicatorSubPaneProps) {
  const [rangeStart, setRangeStart] = useState('')
  const [rangeEnd, setRangeEnd] = useState('')
  const [rangeAnchorX, setRangeAnchorX] = useState<number | null>(null)
  const chartRef = useRef<{ dispatchAction?: (action: { type: string; [key: string]: unknown }) => void } | null>(null)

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
      brush: CHART_BRUSH_OPTION,
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#18181c',
        borderColor: '#32333b',
        textStyle: { color: '#ececef', fontSize: 11, fontFamily: 'ui-monospace, Consolas, monospace' },
        valueFormatter: (v: number | null) => (v == null ? '—' : isPct ? `${v}%` : String(v)),
      },
      grid: { left: 14, right: 62, top: 28, bottom: 22 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: dates,
        axisLabel: { color: '#6e707a', fontSize: 10, hideOverlap: true, fontFamily: 'ui-monospace, Consolas, monospace' },
        axisTick: { show: false },
        axisLine: { lineStyle: { color: '#26272e' } },
        splitLine: { show: true, lineStyle: { color: '#191a1f' } },
      },
      yAxis: {
        type: 'value',
        position: 'right',
        scale: true,
        splitNumber: 3,
        axisLabel: {
          color: '#7c7e88',
          fontSize: 10,
          fontFamily: 'ui-monospace, Consolas, monospace',
          formatter: (v: number) => (isPct ? `${v}%` : `${v}`),
        },
        axisTick: { show: false },
        axisLine: { show: true, lineStyle: { color: '#26272e' } },
        splitLine: { lineStyle: { color: '#1b1c22' } },
      },
      series: [
        {
          name,
          type: 'line',
          smooth: 0.15,
          showSymbol: false,
          data: values,
          lineStyle: { color: '#9bb4f0', width: 1.7 },
          itemStyle: { color: '#9bb4f0' },
          areaStyle: { color: 'rgba(155, 180, 240, 0.08)' },
        },
      ],
    }
  }, [dates, values, name, isPct])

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
          宏观指标加载失败 <button type="button" onClick={() => void refetch()}>重试</button>
        </div>
      ) : option ? (
        <div className="tv-chart-canvas-wrap">
          <ReactECharts
            opts={{ renderer: 'svg' }}
            option={option}
            style={{ height: 156 }}
            onChartReady={(instance: { dispatchAction?: (action: { type: string; [key: string]: unknown }) => void }) => {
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
