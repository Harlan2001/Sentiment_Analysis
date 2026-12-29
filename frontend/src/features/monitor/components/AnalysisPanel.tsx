/**
 * 模块B：分析引擎
 */
import React from 'react'
import ReactECharts from '@/components/EChartsMonitor'
import type { AnalysisModuleData } from '@/types'
import { PanelTitle, MetricCard, ProgressBar, TimelinessLabel } from './Widgets'
import { ALERT } from './constants'

interface Props {
  data: AnalysisModuleData
}

const modelColors: Record<string, string> = {
  glm: 'var(--chart-1)',
  doubao: 'var(--chart-4)',
  deepseek: 'var(--chart-2)',
  qwen: 'var(--chart-3)',
  default: 'var(--text-muted)',
}

const directionColors: Record<string, string> = {
  看涨: 'var(--sem-up)',
  看跌: 'var(--sem-down)',
  中性: 'var(--text-secondary)',
}

export const AnalysisPanel: React.FC<Props> = ({ data }) => {
  const pendingStatus = data.pending > 500 ? 'danger' : data.pending > 100 ? 'warning' : 'normal'
  const coverageStatus = data.coverage_pct < 50 ? 'danger' : data.coverage_pct < 80 ? 'warning' : 'normal'
  const validStatus = data.valid_analysis_pct < 90 ? 'warning' : 'normal'

  // B4: 模型分布饼图
  const pieOption = {
    tooltip: {
      trigger: 'item',
      backgroundColor: 'var(--bg-elevated)',
      borderColor: 'var(--border-default)',
      textStyle: { color: 'var(--text-primary)', fontSize: 12 },
    },
    series: [
      {
        type: 'pie',
        radius: ['35%', '65%'],
        center: ['50%', '55%'],
        label: { color: 'var(--text-primary)', fontSize: 12 },
        data:
          data.model_distribution?.map((d) => ({
            name: d.model,
            value: d.count,
            itemStyle: { color: modelColors[d.model] || 'var(--text-muted)' },
          })) || [],
      },
    ],
  }

  // B5: 7日方向堆叠柱状图
  const directionBarOption = (() => {
    const trend = data.direction_7d
    if (!trend || trend.length === 0) return {}
    const directions = ['看涨', '看跌', '中性']
    const dates = trend.map((t) => t.date)
    return {
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-default)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
      },
      legend: { data: directions, textStyle: { color: 'var(--text-secondary)', fontSize: 12 }, top: 0 },
      grid: { left: 40, right: 10, top: 30, bottom: 25 },
      xAxis: { type: 'category', data: dates, axisLabel: { color: 'var(--text-secondary)', fontSize: 12, rotate: 45 } },
      yAxis: {
        type: 'value',
        axisLabel: { color: 'var(--text-secondary)', fontSize: 12 },
        splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
      },
      series: directions.map((dir) => ({
        name: dir,
        type: 'bar',
        stack: 'total',
        data: trend.map((t) => (typeof t[dir] === 'number' ? t[dir] : 0) as number),
        itemStyle: { color: directionColors[dir] || 'var(--text-muted)' },
      })),
    }
  })()

  return (
    <div className="rounded-lg border border-line/80 bg-surface/85 p-4">
      <PanelTitle title="分析引擎" icon="🧩" />

      <div className="grid grid-cols-2 gap-2 mb-3">
        <MetricCard label="已分析" value={data.analyzed.toLocaleString()} />
        <MetricCard label="待分析" value={data.pending.toLocaleString()} status={pendingStatus} />
      </div>

      {/* B3: 分析覆盖率 */}
      <div className="mb-3">
        <ProgressBar label="分析覆盖率" value={data.coverage_pct} status={coverageStatus} />
      </div>

      {/* B4: 模型分布饼图 */}
      <div className="mb-3">
        <div className="text-xs text-ink-2 mb-1">模型分布</div>
        {data.model_distribution?.length > 0 ? (
          <ReactECharts option={pieOption} style={{ height: 160 }} opts={{ renderer: 'svg' }} />
        ) : (
          <div className="text-ink-3 text-xs py-3 text-center">暂无数据</div>
        )}
      </div>

      {/* B5: 7日方向分布 */}
      <div className="mb-3">
        <div className="text-xs text-ink-2 mb-1">7日分析方向分布</div>
        {data.direction_7d?.length > 0 ? (
          <ReactECharts option={directionBarOption} style={{ height: 150 }} opts={{ renderer: 'svg' }} />
        ) : (
          <div className="text-ink-3 text-xs py-3 text-center">暂无数据</div>
        )}
      </div>

      {/* B6: 有效分析占比 */}
      <div className="mb-2">
        <ProgressBar label="有效分析占比" value={data.valid_analysis_pct} status={validStatus} />
      </div>

      {/* B7: 分析时效性 */}
      <TimelinessLabel label="分析时效" diffHours={data.timeliness_diff_hours} threshold={2} />
    </div>
  )
}
