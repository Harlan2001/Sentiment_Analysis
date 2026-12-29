import React from 'react'
import ReactECharts from '@/components/EChartsMonitor'
import type { ResearchModuleData } from '@/types'
import { PanelTitle, MetricCard } from './Widgets'

interface Props {
  data: ResearchModuleData | undefined
}

export const ResearchPanel: React.FC<Props> = ({ data }) => {
  if (!data) return null

  const analyzedPct = data.total > 0 ? ((data.analyzed / data.total) * 100).toFixed(0) : '0'

  const pieOption = {
    tooltip: {
      backgroundColor: 'var(--bg-elevated)',
      borderColor: 'var(--border-default)',
      textStyle: { color: 'var(--text-primary)', fontSize: 12 },
      formatter: '{b}: {c} 份 ({d}%)',
    },
    series: [
      {
        type: 'pie',
        radius: ['55%', '80%'],
        center: ['50%', '50%'],
        avoidLabelOverlap: false,
        itemStyle: { borderColor: 'var(--border-subtle)', borderWidth: 2 },
        label: { show: false },
        emphasis: {
          label: { show: true, fontSize: 14, fontWeight: 'bold' },
        },
        data: [
          { value: data.bullish, name: '看多', itemStyle: { color: 'var(--sem-up)' } },
          { value: data.bearish, name: '看空', itemStyle: { color: 'var(--sem-down)' } },
          { value: data.neutral, name: '中性', itemStyle: { color: 'var(--text-muted)' } },
        ],
      },
    ],
  }

  return (
    <div className="rounded-lg border border-line/80 bg-surface/85 p-4">
      <PanelTitle title="研报分析" icon="📊" />

      <div className="grid grid-cols-2 gap-2 mb-3">
        <MetricCard label="研报总数" value={data.total.toLocaleString()} />
        <MetricCard label="已分析" value={`${data.analyzed} (${analyzedPct}%)`} />
      </div>

      {/* 观点分布饼图 */}
      {(data.bullish > 0 || data.bearish > 0 || data.neutral > 0) && (
        <ReactECharts option={pieOption} style={{ height: 140 }} opts={{ renderer: 'svg' }} />
      )}
    </div>
  )
}
