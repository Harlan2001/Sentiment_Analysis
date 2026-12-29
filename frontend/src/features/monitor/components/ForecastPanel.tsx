/**
 * 模块F：每日预测报告
 */
import React from 'react'
import ReactECharts from '@/components/EChartsMonitor'
import type { ForecastModuleData } from '@/types'
import { PanelTitle, MetricCard } from './Widgets'
import { ALERT } from './constants'

interface Props {
  data: ForecastModuleData
}

export const ForecastPanel: React.FC<Props> = ({ data }) => {
  // F2 状态判断
  const latestDateStatus = (() => {
    if (!data.latest_date) return 'danger'
    const latest = new Date(data.latest_date)
    const yesterday = new Date()
    yesterday.setDate(yesterday.getDate() - 1)
    return latest >= new Date(yesterday.toDateString()) ? 'normal' : 'danger'
  })()

  // F4: 日历热力图
  const calendarOption = (() => {
    const calData = data.coverage_30d
    if (!calData || calData.length === 0) return {}

    const heatData = calData.filter((d) => d.has_report).map((d) => [d.date, 1])

    const today = new Date()
    const startDate = new Date()
    startDate.setDate(startDate.getDate() - 29)

    return {
      tooltip: {
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-default)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
        formatter: (params: any) => {
          return `${params.value[0]}${params.value[1] === 1 ? ' ✅ 有报告' : ' ❌ 无报告'}`
        },
      },
      visualMap: {
        min: 0,
        max: 1,
        show: false,
        inRange: { color: ['var(--border-default)', 'var(--chart-2)'] },
      },
      calendar: {
        range: [startDate.toISOString().slice(0, 10), today.toISOString().slice(0, 10)],
        cellSize: ['auto', 14],
        dayLabel: { color: 'var(--text-secondary)', fontSize: 12 },
        monthLabel: { color: 'var(--text-secondary)', fontSize: 12 },
        itemStyle: { borderColor: 'var(--border-subtle)', borderWidth: 2, borderRadius: 2 },
        yearLabel: { show: false },
      },
      series: [
        {
          type: 'heatmap',
          coordinateSystem: 'calendar',
          data: heatData,
          label: { show: false },
          emphasis: { itemStyle: { borderColor: 'var(--text-primary)', borderWidth: 1 } },
        },
      ],
    }
  })()

  return (
    <div className="rounded-lg border border-line/80 bg-surface/85 p-4">
      <PanelTitle title="每日预测报告" icon="📋" />

      <div className="grid grid-cols-2 gap-2 mb-3">
        <MetricCard label="报告总数" value={data.total_reports.toLocaleString()} />
        <div
          className={`rounded-lg border px-4 py-3 ${
            latestDateStatus === 'danger' ? 'border-up/35 bg-up/15' : 'border-line/80 bg-surface/65'
          }`}
        >
          <div className="text-xs text-ink-2">最新报告</div>
          <div
            className={`text-sm font-bold mt-0.5 ${latestDateStatus === 'danger' ? 'text-up' : 'text-ink'}`}
          >
            {data.latest_date || 'N/A'}
          </div>
        </div>
      </div>

      {/* F4: 30日覆盖日历热力图 */}
      <div>
        <div className="text-xs text-ink-2 mb-1">30日报告覆盖</div>
        {data.coverage_30d?.length > 0 ? (
          <ReactECharts option={calendarOption} style={{ height: 160 }} opts={{ renderer: 'svg' }} />
        ) : (
          <div className="text-ink-3 text-xs py-3 text-center">暂无报告数据</div>
        )}
      </div>
    </div>
  )
}
