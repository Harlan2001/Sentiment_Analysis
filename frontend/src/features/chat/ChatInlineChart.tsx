import { useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import ReactECharts from '@/components/ECharts'
import { useChartTheme } from '@/contexts/AppearanceContext'
import type { ChatChart } from '@/api/chat'

function buildOption(chart: ChatChart, seriesColors: readonly string[]) {
  return {
    animationDuration: 280,
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'var(--bg-elevated)',
      borderColor: 'var(--border-strong)',
      textStyle: { color: 'var(--text-primary)', fontSize: 12 },
      valueFormatter: (value: number | null) =>
        value == null ? '—' : `${value}${chart.unit ? chart.unit : ''}`,
    },
    legend: chart.series.length > 1 ? { top: 0, textStyle: { color: 'var(--text-secondary)', fontSize: 12 } } : undefined,
    grid: { left: 48, right: 16, top: chart.series.length > 1 ? 30 : 16, bottom: 26 },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: chart.x_labels,
      axisLabel: { color: 'var(--text-muted)', fontSize: 12, hideOverlap: true },
      axisTick: { show: false },
      axisLine: { lineStyle: { color: 'var(--border-strong)' } },
    },
    yAxis: {
      type: 'value',
      scale: true,
      splitNumber: 4,
      axisLabel: {
        color: 'var(--text-muted)',
        fontSize: 12,
        formatter: (v: number) => `${v}${chart.unit ? chart.unit : ''}`,
      },
      axisTick: { show: false },
      axisLine: { show: false },
      splitLine: { lineStyle: { color: 'var(--border-default)', type: 'dashed' } },
    },
    series: chart.series.map((s, idx) => ({
      name: s.name,
      type: 'line',
      smooth: 0.25,
      showSymbol: false,
      data: s.values,
      lineStyle: { color: seriesColors[idx % seriesColors.length], width: 2 },
      itemStyle: { color: seriesColors[idx % seriesColors.length] },
      areaStyle: idx === 0 ? { color: `${seriesColors[0]}1f` } : undefined,
    })),
  }
}

function ChartTable({ chart }: { chart: ChatChart }) {
  return (
    <div className="chat-inline-table-wrap">
      <table className="chat-inline-table">
        <thead>
          <tr>
            {chart.table.columns.map((col, idx) => (
              <th key={`${chart.id}-col-${idx}`}>{col}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {chart.table.rows.map((row, rIdx) => (
            <tr key={`${chart.id}-row-${rIdx}`}>
              {row.map((cell, cIdx) => (
                <td key={`${chart.id}-cell-${rIdx}-${cIdx}`}>{cell === null || cell === undefined ? '—' : String(cell)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function ChatInlineChartCard({ chart }: { chart: ChatChart }) {
  const chartTheme = useChartTheme()
  const [mode, setMode] = useState<'chart' | 'table'>('chart')
  const [expanded, setExpanded] = useState(false)
  const option = useMemo(() => buildOption(chart, chartTheme.series), [chart, chartTheme.series])

  return (
    <div className="chat-inline-chart-card" aria-label={`内嵌图表：${chart.title}`}>
      <header className="chat-inline-chart-head">
        <div>
          <strong>{chart.title}</strong>
          <span>
            {chart.asset} · {chart.date_range}
            {chart.unit ? ` · 单位 ${chart.unit}` : ''} · 来源：{chart.source}
          </span>
        </div>
        <div className="chat-inline-chart-actions">
          <button
            type="button"
            className={mode === 'chart' ? 'active' : ''}
            onClick={() => setMode('chart')}
          >
            走势图
          </button>
          <button
            type="button"
            className={mode === 'table' ? 'active' : ''}
            onClick={() => setMode('table')}
          >
            数据表
          </button>
          <button type="button" onClick={() => setExpanded(true)}>
            展开
          </button>
        </div>
      </header>

      {mode === 'chart' ? (
        <ReactECharts opts={{ renderer: 'svg' }} option={option} style={{ height: 200 }} />
      ) : (
        <ChartTable chart={chart} />
      )}

      {expanded &&
        createPortal(
          <div className="chat-chart-modal-layer">
            <button
              type="button"
              className="chat-chart-modal-backdrop"
              aria-label="关闭展开图表"
              onClick={() => setExpanded(false)}
            />
            <div className="chat-chart-modal" role="dialog" aria-label={chart.title}>
              <header className="chat-inline-chart-head">
                <div>
                  <strong>{chart.title}</strong>
                  <span>
                    {chart.asset} · {chart.date_range}
                    {chart.unit ? ` · 单位 ${chart.unit}` : ''} · 来源：{chart.source}
                  </span>
                </div>
                <div className="chat-inline-chart-actions">
                  <button
                    type="button"
                    className={mode === 'chart' ? 'active' : ''}
                    onClick={() => setMode('chart')}
                  >
                    走势图
                  </button>
                  <button
                    type="button"
                    className={mode === 'table' ? 'active' : ''}
                    onClick={() => setMode('table')}
                  >
                    数据表
                  </button>
                  <button type="button" onClick={() => setExpanded(false)} aria-label="关闭">
                    ×
                  </button>
                </div>
              </header>
              {mode === 'chart' ? (
                <ReactECharts opts={{ renderer: 'svg' }} option={option} style={{ height: 340 }} />
              ) : (
                <ChartTable chart={chart} />
              )}
            </div>
          </div>,
          document.body,
        )}
    </div>
  )
}
