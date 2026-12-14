import { useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import ReactECharts from '@/components/ECharts'
import type { ChatChart } from '@/api/chat'

const SERIES_COLORS = ['#7aa2f7', '#65c9b2', '#e0af68', '#bb9af7']

function buildOption(chart: ChatChart) {
  return {
    animationDuration: 280,
    tooltip: {
      trigger: 'axis',
      backgroundColor: '#202024',
      borderColor: '#444',
      textStyle: { color: '#eee', fontSize: 11 },
      valueFormatter: (value: number | null) =>
        value == null ? '—' : `${value}${chart.unit ? chart.unit : ''}`,
    },
    legend: chart.series.length > 1 ? { top: 0, textStyle: { color: '#9ca3b5', fontSize: 11 } } : undefined,
    grid: { left: 48, right: 16, top: chart.series.length > 1 ? 30 : 16, bottom: 26 },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: chart.x_labels,
      axisLabel: { color: '#8a90a2', fontSize: 10, hideOverlap: true },
      axisTick: { show: false },
      axisLine: { lineStyle: { color: '#353740' } },
    },
    yAxis: {
      type: 'value',
      scale: true,
      splitNumber: 4,
      axisLabel: {
        color: '#8a90a2',
        fontSize: 10,
        formatter: (v: number) => `${v}${chart.unit ? chart.unit : ''}`,
      },
      axisTick: { show: false },
      axisLine: { show: false },
      splitLine: { lineStyle: { color: '#292b33', type: 'dashed' } },
    },
    series: chart.series.map((s, idx) => ({
      name: s.name,
      type: 'line',
      smooth: 0.25,
      showSymbol: false,
      data: s.values,
      lineStyle: { color: SERIES_COLORS[idx % SERIES_COLORS.length], width: 2 },
      itemStyle: { color: SERIES_COLORS[idx % SERIES_COLORS.length] },
      areaStyle: idx === 0 ? { color: 'rgba(122, 162, 247, 0.10)' } : undefined,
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
  const [mode, setMode] = useState<'chart' | 'table'>('chart')
  const [expanded, setExpanded] = useState(false)
  const option = useMemo(() => buildOption(chart), [chart])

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
