/**
 * 模块A：新闻数据流
 * A1 卡片 + A2 7日趋势堆叠柱状图 + A3 各源占比环形图 + A4 数据表格
 */
import React from 'react'
import ReactECharts from '@/components/EChartsMonitor'
import type { NewsModuleData } from '@/types'
import { PanelTitle, MetricCard } from './Widgets'
import { NEWS_SOURCES } from './constants'

interface Props {
  data: NewsModuleData
}

const sourceColors: Record<string, string> = {
  数据源1: 'var(--chart-3)',
  数据源2: 'var(--chart-4)',
  wallstreetcn: 'var(--chart-3)',
  yicai: 'var(--chart-4)',
}

function getSourceColor(name: string): string {
  return sourceColors[name] || 'var(--text-muted)'
}

function buildTrendOption(data: NewsModuleData) {
  const trend = data.trend_7d
  if (!trend || trend.length === 0) return {}

  // 收集所有 source name
  const sourceSet = new Set<string>()
  trend.forEach((item) => {
    Object.keys(item).forEach((k) => {
      if (k !== 'date') sourceSet.add(k)
    })
  })
  const sources = Array.from(sourceSet)

  const dates = trend.map((item) => item.date)

  return {
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'var(--bg-elevated)',
      borderColor: 'var(--border-default)',
      textStyle: { color: 'var(--text-primary)', fontSize: 12 },
    },
    legend: {
      data: sources,
      textStyle: { color: 'var(--text-secondary)', fontSize: 12 },
      top: 0,
    },
    grid: { left: 50, right: 20, top: 30, bottom: 30 },
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: { color: 'var(--text-secondary)', fontSize: 12, rotate: 45 },
      axisLine: { lineStyle: { color: 'var(--border-default)' } },
    },
    yAxis: {
      type: 'value',
      name: '条',
      nameTextStyle: { color: 'var(--text-secondary)', fontSize: 12 },
      axisLabel: { color: 'var(--text-secondary)', fontSize: 12 },
      splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
    },
    series: sources.map((s) => ({
      name: s,
      type: 'bar',
      stack: 'total',
      data: trend.map((item) => {
        const v = item[s]
        if (typeof v === 'number') return v
        if (typeof v === 'object' && v !== null) return (v as any).count || 0
        return 0
      }),
      itemStyle: { color: getSourceColor(s), borderRadius: [0, 0, 0, 0] },
      emphasis: { itemStyle: { color: getSourceColor(s) } },
    })),
  }
}

function buildDonutOption(data: NewsModuleData) {
  const dist = data.source_distribution
  if (!dist || dist.length === 0) return {}

  return {
    tooltip: {
      trigger: 'item',
      backgroundColor: 'var(--bg-elevated)',
      borderColor: 'var(--border-default)',
      textStyle: { color: 'var(--text-primary)', fontSize: 12 },
      formatter: '{b}: {c} 条 ({d}%)',
    },
    legend: {
      orient: 'vertical',
      right: 5,
      top: 'center',
      textStyle: { color: 'var(--text-secondary)', fontSize: 12 },
    },
    series: [
      {
        type: 'pie',
        radius: ['45%', '70%'],
        center: ['35%', '50%'],
        avoidLabelOverlap: false,
        label: { show: false },
        emphasis: {
          label: {
            show: true,
            fontSize: 14,
            fontWeight: 'bold',
            color: 'var(--text-primary)',
          },
        },
        data: dist.map((d) => ({
          name: d.name,
          value: d.count,
          itemStyle: { color: getSourceColor(d.name) },
        })),
      },
    ],
  }
}

export const NewsPanel: React.FC<Props> = ({ data }) => (
  <div className="rounded-lg border border-line/80 bg-surface/85 p-4">
    <PanelTitle title="新闻数据流" icon="📰" />

    {/* A1: 新闻总量卡片 */}
    <div className="mb-3">
      <MetricCard label="新闻总量" value={data.total.toLocaleString()} />
    </div>

    {/* A2: 7日抓取趋势 */}
    <div className="mb-3">
      <div className="text-xs text-ink-2 mb-1">7日抓取趋势（按源堆叠）</div>
      {data.trend_7d?.length > 0 ? (
        <ReactECharts option={buildTrendOption(data)} style={{ height: 180 }} opts={{ renderer: 'svg' }} />
      ) : (
        <div className="text-ink-3 text-xs py-4 text-center">暂无7日趋势数据</div>
      )}
    </div>

    {/* A3: 各源占比环形图 */}
    <div className="mb-3">
      <div className="text-xs text-ink-2 mb-1">新闻源占比</div>
      {data.source_distribution?.length > 0 ? (
        <ReactECharts option={buildDonutOption(data)} style={{ height: 180 }} opts={{ renderer: 'svg' }} />
      ) : (
        <div className="text-ink-3 text-xs py-4 text-center">暂无数据</div>
      )}
    </div>

    {/* A4: 各源最新抓取时间表格 */}
    <div>
      <div className="text-xs text-ink-2 mb-2">最新抓取时间</div>
      <table className="w-full text-xs">
        <thead>
          <tr className="text-ink-3 border-b border-line">
            <th className="text-left py-1">源</th>
            <th className="text-right py-1">最新时间</th>
            <th className="text-center py-1">状态</th>
          </tr>
        </thead>
        <tbody>
          {data.latest_per_source?.map((s) => (
            <tr key={s.source} className="border-b border-line/60">
              <td className="text-ink py-1">{s.name}</td>
              <td className="text-right text-ink-2 py-1">{s.latest_time || '—'}</td>
              <td className="text-center py-1">
                <span
                  className={`inline-block w-2 h-2 rounded-full mr-1 ${
                    s.status === 'ok' ? 'bg-down' : s.status === 'yellow' ? 'bg-warn' : 'bg-up'
                  }`}
                />
                <span
                  className={`text-xs ${
                    s.status === 'ok' ? 'text-down' : s.status === 'yellow' ? 'text-warn' : 'text-up'
                  }`}
                >
                  {s.status === 'ok' ? '正常' : s.status === 'yellow' ? '超24h未更新' : '从未采集'}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  </div>
)
