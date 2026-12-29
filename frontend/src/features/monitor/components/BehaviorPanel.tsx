/**
 * 模块L：用户行为审计面板（管理员可见）
 * 增强版：7日活跃趋势 + 时段热力图 + 操作/目标列 + 日期范围选择器
 */
import React, { useState, useMemo } from 'react'
import ReactECharts from '@/components/EChartsMonitor'
import type { BehaviorStats, AuditLogEntry } from '@/types'
import { useBehaviorLogs } from '@/features/monitor/hooks/useSimpleBehavior'
import { routeTitle as pageTitle, matchNewPage, NEW_PAGE_GROUPS, NEW_PAGE_ROUTES } from '@/config/routes'
import { getActionLabel, getExitTypeLabel, getActionTargetLabel, ACTION_LABEL_MAP } from '@/config/labels'
import { MetricCard } from './Widgets'
import { DatePickerInput } from '@/components/ui'

interface Props {
  stats: BehaviorStats | undefined
  statsLoading: boolean
  days: number
}

// 星期/小时映射
const DOW_LABELS = ['日', '一', '二', '三', '四', '五', '六']
const HOUR_LABELS = Array.from({ length: 24 }, (_, i) => `${i}:00`)

function actionLabel(type: string): string {
  return getActionLabel(type)
}

export const BehaviorPanel: React.FC<Props> = ({ stats, statsLoading, days }) => {
  // 默认日期范围：最近10天
  const defaultStart = useMemo(() => {
    const d = new Date()
    d.setDate(d.getDate() - 10)
    return d.toISOString().slice(0, 10)
  }, [])

  // 日期范围选择器状态
  const [dateRangeOpen, setDateRangeOpen] = useState(false)
  const [dateStart, setDateStart] = useState(defaultStart)
  const [dateEnd, setDateEnd] = useState('')

  const [logFilter, setLogFilter] = useState<{
    user_id?: string
    page_route?: string
    action_type?: string
    limit?: number
    offset?: number
  }>({ limit: 30, offset: 0 })

  const actualFilter = {
    ...logFilter,
    start: dateStart || undefined,
    end: dateEnd || undefined,
  }

  const { data: logData, isLoading: logLoading } = useBehaviorLogs(actualFilter, true)

  // 应用日期范围
  const applyDateRange = () => {
    setLogFilter((prev) => ({ ...prev, offset: 0 }))
    setDateRangeOpen(false)
  }

  // 清除日期范围
  const clearDateRange = () => {
    setDateStart('')
    setDateEnd('')
    setLogFilter((prev) => ({ ...prev, offset: 0 }))
  }

  // 已选日期范围的显示文本
  const dateRangeLabel =
    dateStart && dateEnd ? `${dateStart} ~ ${dateEnd}` : dateStart ? `${dateStart} 起` : dateEnd ? `至 ${dateEnd}` : ''

  // ========== L9: 页面访问分布旭日图（仅统计新版页面） ==========
  const sunburstData = useMemo(() => {
    if (!stats?.page_distribution?.length) return []
    const countMap: Record<string, number> = {}
    for (const d of stats.page_distribution) {
      const key = matchNewPage(d.page_route)
      if (key) countMap[key] = (countMap[key] || 0) + d.count
    }
    return Object.entries(NEW_PAGE_GROUPS).map(([group, routes]) => ({
      name: group,
      children: routes.map((r) => ({ name: pageTitle(r), value: countMap[r] || 0 })),
    }))
  }, [stats?.page_distribution])

  const sunburstOption = {
    tooltip: {
      backgroundColor: 'var(--bg-elevated)',
      borderColor: 'var(--border-default)',
      textStyle: { color: 'var(--text-primary)', fontSize: 12 },
      formatter: (p: { name: string; value?: number }) =>
        `${p.name}<br/>访问量: <b>${p.value ?? 0}</b>`,
    },
    series: [
      {
        type: 'sunburst',
        data: sunburstData,
        radius: ['15%', '90%'],
        emphasis: { focus: 'ancestor' },
        itemStyle: { borderWidth: 1, borderColor: 'var(--bg-canvas)' },
        label: { color: 'var(--text-primary)', fontSize: 12 },
        color: ['var(--chart-1)', 'var(--chart-2)', 'var(--chart-3)', 'var(--sem-up)', 'var(--chart-4)', 'var(--chart-6)', 'var(--chart-3)'],
      },
    ],
  }

  // ========== L12: 页面平均停留排行（仅新版页面，停留时长从长到短） ==========
  const dwellData = useMemo(() => {
    if (!stats?.page_avg_duration?.length) return []
    return stats.page_avg_duration
      .filter((d) => matchNewPage(d.page_route))
      .sort((a, b) => b.avg_sec - a.avg_sec)
  }, [stats?.page_avg_duration])

  const durationBarOption = {
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'var(--bg-elevated)',
      borderColor: 'var(--border-default)',
      textStyle: { color: 'var(--text-primary)', fontSize: 12 },
    },
    grid: { left: 100, right: 50, top: 5, bottom: 5 },
    xAxis: {
      type: 'value',
      name: '秒',
      axisLabel: { color: 'var(--text-secondary)', fontSize: 12 },
      splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
    },
    yAxis: {
      type: 'category',
      data: dwellData.map((d) => pageTitle(matchNewPage(d.page_route) || d.page_route)).reverse(),
      axisLabel: { color: 'var(--text-secondary)', fontSize: 12 },
    },
    series: [
      {
        type: 'bar',
        data: dwellData
          .map((d) => ({
            value: d.avg_sec,
            itemStyle: { color: 'var(--chart-1)', borderRadius: [0, 4, 4, 0] },
          }))
          .reverse(),
        label: { show: true, position: 'right', color: 'var(--text-secondary)', fontSize: 12, formatter: '{c}s' },
      },
    ],
  }

  // ========== L7: 7日活跃趋势 折线+柱状混合图 ==========
  const activityTrendOption = useMemo(() => {
    const trend = stats?.activity_trend || []
    return {
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-default)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
      },
      legend: {
        data: ['日活', '会话数'],
        textStyle: { color: 'var(--text-secondary)', fontSize: 12 },
        top: 0,
      },
      grid: { left: 50, right: 50, top: 30, bottom: 25 },
      xAxis: {
        type: 'category',
        data: trend.map((t) => t.date.slice(5)),
        axisLabel: { color: 'var(--text-secondary)', fontSize: 12 },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      yAxis: [
        {
          type: 'value',
          name: '日活',
          axisLabel: { color: 'var(--text-secondary)', fontSize: 12 },
          splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
        },
        {
          type: 'value',
          name: '会话数',
          axisLabel: { color: 'var(--text-secondary)', fontSize: 12 },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: '日活',
          type: 'line',
          data: trend.map((t) => t.dau),
          smooth: true,
          symbol: 'circle',
          symbolSize: 6,
          lineStyle: { color: 'var(--chart-1)', width: 2 },
          itemStyle: { color: 'var(--chart-1)' },
          areaStyle: {
            color: {
              type: 'linear',
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: 'var(--chart-1)/30' },
                { offset: 1, color: 'var(--chart-1)/0' },
              ],
            },
          },
        },
        {
          name: '会话数',
          type: 'bar',
          yAxisIndex: 1,
          data: trend.map((t) => t.sessions),
          barMaxWidth: 24,
          itemStyle: { color: 'var(--sem-down)/50', borderRadius: [4, 4, 0, 0] },
        },
      ],
    }
  }, [stats?.activity_trend])

  // ========== L8: 时段热力矩阵 ==========
  const heatmapOption = useMemo(() => {
    const data = stats?.hourly_heatmap || []
    if (!data.length) return null

    // 构建 24x7 矩阵 (小时 0-23, 星期 1-7)
    const matrix: number[][] = Array.from({ length: 7 }, () => Array(24).fill(0))
    data.forEach((d) => {
      // MySQL DAYOFWEEK: 1=Sun, 2=Mon, ..., 7=Sat
      const dowIdx = d.day_of_week - 1 // 0=Sun, 1=Mon, ...6=Sat
      matrix[dowIdx][d.hour] = d.count
    })

    const maxVal = Math.max(...data.map((d) => d.count), 1)

    return {
      tooltip: {
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-default)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
        formatter: (p: { value: number[] }) =>
          `周${DOW_LABELS[p.value[1]]} ${p.value[0]}:00-${p.value[0] + 1}:00<br/>访问量: <b>${p.value[2]}</b>`,
      },
      grid: { left: 60, right: 80, top: 10, bottom: 10 },
      xAxis: {
        type: 'category',
        data: HOUR_LABELS,
        axisLabel: { color: 'var(--text-secondary)', fontSize: 12, interval: 2 },
        splitArea: { show: true, areaStyle: { color: ['transparent', 'var(--border-strong)/5'] } },
      },
      yAxis: {
        type: 'category',
        data: DOW_LABELS.map((d) => `周${d}`),
        axisLabel: { color: 'var(--text-secondary)', fontSize: 12 },
      },
      visualMap: {
        min: 0,
        max: maxVal,
        calculable: true,
        orient: 'vertical',
        right: 0,
        top: 'center',
        itemWidth: 12,
        itemHeight: 120,
        textStyle: { color: 'var(--text-secondary)', fontSize: 12 },
        inRange: { color: ['var(--bg-canvas)', 'var(--accent)/25', 'var(--chart-1)', 'var(--chart-1)', 'var(--accent)/85'] },
      },
      series: [
        {
          type: 'heatmap',
          data: matrix.flatMap((row, dow) => row.map((val, hour) => [hour, dow, val])),
          label: { show: false },
          emphasis: {
            itemStyle: { shadowBlur: 10, shadowColor: 'var(--border-strong)/50' },
          },
        },
      ],
    }
  }, [stats?.hourly_heatmap])

  // 日志筛选控件
  const handleFilterChange = (key: string, value: string) => {
    setLogFilter((prev) => ({ ...prev, [key]: value || undefined, offset: 0 }))
  }

  const handlePageChange = (direction: 'prev' | 'next') => {
    setLogFilter((prev) => ({
      ...prev,
      offset: Math.max(0, (prev.offset || 0) + (direction === 'next' ? prev.limit || 30 : -(prev.limit || 30))),
    }))
  }

  // 导出CSV
  const handleExportCSV = () => {
    if (!logData?.items?.length) return
    const headers = ['时间', '用户', '页面', '操作', '目标', '停留时长(秒)', '离开方式']
    const rows = logData.items.map((item) => [
      item.enter_time,
      item.username,
      item.page_title || item.page_route,
      actionLabel(item.action_type || 'page_enter'),
      item.action_target || '',
      String(item.duration_sec || ''),
      item.exit_type || '',
    ])
    const csv = [headers.join(','), ...rows.map((r) => r.map((c) => `"${c}"`).join(','))].join('\n')
    const blob = new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `audit-log-${new Date().toISOString().slice(0, 10)}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  if (statsLoading) {
    return <div className="text-center text-ink-2 py-12">加载中...</div>
  }

  return (
    <div className="space-y-4">
      {/* L1/L2/L3 卡片 + 重度用户 + 流失风险 */}
      <div className="grid grid-cols-3 sm:grid-cols-5 gap-3">
        <MetricCard label="今日活跃用户" value={stats?.active_users_today || 0} />
        <MetricCard label="今日会话数" value={stats?.sessions_today || 0} />
        <div className="rounded-lg border border-line/80 bg-surface/65 px-4 py-3">
          <div className="text-xs text-ink-2">7日平均停留</div>
          <div className="text-xl font-bold text-ink mt-0.5">
            {stats?.avg_duration_7d ? `${Math.round(stats.avg_duration_7d / 60)}min` : '—'}
          </div>
        </div>
        <MetricCard
          label="重度用户"
          value={stats?.power_users ?? '—'}
          status={stats?.power_users !== undefined && stats.power_users > 0 ? 'normal' : 'normal'}
        />
        <MetricCard
          label="流失风险"
          value={stats?.churn_risk_users ?? '—'}
          status={stats?.churn_risk_users !== undefined && stats.churn_risk_users > 0 ? 'warning' : 'normal'}
        />
      </div>

      {/* L7: 7日活跃趋势 + L8: 时段热力图 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-lg border border-line/80 bg-surface/85 p-4">
          <div className="text-xs text-ink-2 font-medium mb-2">📈 用户活跃趋势 (7日)</div>
          {stats?.activity_trend?.length ? (
            <ReactECharts option={activityTrendOption} style={{ height: 240 }} opts={{ renderer: 'svg' }} />
          ) : (
            <div className="text-ink-3 text-sm py-10 text-center">暂无数据</div>
          )}
        </div>

        <div className="rounded-lg border border-line/80 bg-surface/85 p-4">
          <div className="text-xs text-ink-2 font-medium mb-2">🕐 时段热力分布</div>
          {heatmapOption ? (
            <ReactECharts option={heatmapOption} style={{ height: 240 }} opts={{ renderer: 'svg' }} />
          ) : (
            <div className="text-ink-3 text-sm py-10 text-center">暂无数据</div>
          )}
        </div>
      </div>

      {/* L9 页面分布 + L12 停留排行 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-lg border border-line/80 bg-surface/85 p-4">
          <div className="text-xs text-ink-2 font-medium mb-2">📊 页面访问分布 ({days}日)</div>
          {sunburstData.length ? (
            <ReactECharts option={sunburstOption} style={{ height: 260 }} opts={{ renderer: 'svg' }} />
          ) : (
            <div className="text-ink-3 text-sm py-6 text-center">暂无数据</div>
          )}
        </div>

        <div className="rounded-lg border border-line/80 bg-surface/85 p-4">
          <div className="text-xs text-ink-2 font-medium mb-2">⏱️ 平均停留时长排行</div>
          {dwellData.length ? (
            <ReactECharts option={durationBarOption} style={{ height: 220 }} opts={{ renderer: 'svg' }} />
          ) : (
            <div className="text-ink-3 text-sm py-6 text-center">暂无数据</div>
          )}
        </div>
      </div>

      {/* L11: 审计日志表格 */}
      <div className="rounded-lg border border-line/80 bg-surface/85 p-4">
        <div className="flex items-center justify-between mb-3 flex-wrap gap-2">
          <div className="text-xs text-ink-2 font-medium">📋 行为审计日志</div>
          <button
            onClick={handleExportCSV}
            data-track="export"
            data-target="audit_log"
            className="text-xs text-accent-link hover:text-accent-link border border-accent/35 px-3 py-1 rounded"
          >
            导出CSV
          </button>
        </div>

        {/* 筛选栏 */}
        <div className="flex flex-wrap gap-2 mb-3 items-center">
          <input
            type="text"
            placeholder="用户ID"
            className="rounded bg-elevated border border-line-strong text-ink text-xs px-2 py-1 w-24"
            onChange={(e) => handleFilterChange('user_id', e.target.value)}
          />
          <select
            className="rounded bg-elevated border border-line-strong text-ink text-xs px-2 py-1"
            onChange={(e) => handleFilterChange('page_route', e.target.value)}
            defaultValue=""
          >
            <option value="">全部页面</option>
            {[...NEW_PAGE_ROUTES, '/login'].map((r) => (
              <option key={r} value={r}>
                {pageTitle(r)}
              </option>
            ))}
          </select>
          <select
            className="rounded bg-elevated border border-line-strong text-ink text-xs px-2 py-1"
            onChange={(e) => handleFilterChange('action_type', e.target.value)}
            defaultValue=""
          >
            <option value="">全部操作</option>
            {Object.entries(ACTION_LABEL_MAP).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>

          {/* 日期范围选择器：一个框，打开两个并排日历 */}
          <div className="relative flex items-center">
            <button
              onClick={() => setDateRangeOpen(!dateRangeOpen)}
              className={`flex items-center gap-1 text-xs px-2 py-1 rounded border transition-colors ${
                dateStart || dateEnd
                  ? 'bg-accent/15 border-accent/35 text-accent-link'
                  : 'bg-elevated border-line-strong text-ink-2 hover:text-ink'
              }`}
            >
              <span>📅</span>
              {dateRangeLabel || '日期范围'}
              {(dateStart || dateEnd) && (
                <span
                  onClick={(e) => {
                    e.stopPropagation()
                    clearDateRange()
                  }}
                  className="ml-1 text-ink-3 hover:text-ink"
                >
                  &times;
                </span>
              )}
            </button>

            {/* 弹出并排双日历 */}
            {dateRangeOpen && (
              <div className="absolute top-full left-0 mt-1 z-50 bg-surface border border-line-strong rounded-lg p-3 shadow-xl">
                <div className="flex gap-3">
                  <div>
                    <div className="text-xs text-ink-2 mb-1">开始日期</div>
                    <DatePickerInput
                      aria-label="开始日期"
                      value={dateStart}
                      onChange={setDateStart}
                      className="w-36"
                      inputClassName="!bg-elevated !text-xs !py-1.5"
                    />
                  </div>
                  <div>
                    <div className="text-xs text-ink-2 mb-1">结束日期</div>
                    <DatePickerInput
                      aria-label="结束日期"
                      value={dateEnd}
                      onChange={setDateEnd}
                      className="w-36"
                      inputClassName="!bg-elevated !text-xs !py-1.5"
                    />
                  </div>
                </div>
                <div className="flex justify-end gap-2 mt-3">
                  <button
                    onClick={() => setDateRangeOpen(false)}
                    className="text-xs px-3 py-1 rounded bg-elevated text-ink-2 hover:text-ink"
                  >
                    取消
                  </button>
                  <button
                    onClick={applyDateRange}
                    className="text-xs px-3 py-1 rounded bg-accent text-on-accent hover:bg-accent"
                  >
                    应用
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* 数据表格 */}
        {logLoading ? (
          <div className="text-center text-ink-3 text-sm py-6">加载中...</div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-ink-3 border-b border-line">
                    <th className="text-left py-2 px-2">日期</th>
                    <th className="text-left py-2 px-2">时间</th>
                    <th className="text-left py-2 px-2">用户</th>
                    <th className="text-left py-2 px-2">页面</th>
                    <th className="text-left py-2 px-2">操作</th>
                    <th className="text-left py-2 px-2">目标</th>
                    <th className="text-right py-2 px-2">停留</th>
                    <th className="text-left py-2 px-2">离开方式</th>
                  </tr>
                </thead>
                <tbody>
                  {logData?.items?.map((item: AuditLogEntry) => (
                    <tr key={item.id} className="border-b border-line/60 hover:bg-elevated/35">
                      <td className="text-ink-2 py-1.5 px-2 whitespace-nowrap">
                        {item.enter_time ? new Date(item.enter_time).toLocaleDateString('zh-CN') : '—'}
                      </td>
                      <td className="text-ink py-1.5 px-2 whitespace-nowrap">
                        {item.enter_time
                          ? new Date(item.enter_time).toLocaleTimeString('zh-CN', {
                              hour: '2-digit',
                              minute: '2-digit',
                              second: '2-digit',
                            })
                          : '—'}
                      </td>
                      <td className="text-ink py-1.5 px-2">{item.username}</td>
                      <td className="text-ink-2 py-1.5 px-2">{item.page_title || item.page_route}</td>
                      <td className="text-ink py-1.5 px-2">
                        <span className="text-xs px-1.5 py-0.5 rounded bg-elevated/70">
                          {actionLabel(item.action_type || 'page_enter')}
                        </span>
                      </td>
                      <td className="text-ink-2 py-1.5 px-2 max-w-[120px] truncate" title={item.action_target || ''}>
                        {getActionTargetLabel(item.action_target || '') || '—'}
                      </td>
                      <td className="text-right text-ink-2 py-1.5 px-2">
                        {item.duration_sec ? `${item.duration_sec}秒` : '—'}
                      </td>
                      <td className="text-ink-3 py-1.5 px-2">{getExitTypeLabel(item.exit_type || '') || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {(!logData?.items || logData.items.length === 0) && (
                <div className="text-center text-ink-3 text-sm py-6">暂无日志数据</div>
              )}
            </div>

            {/* 分页 */}
            <div className="flex items-center justify-between mt-3 text-xs text-ink-3">
              <div className="flex items-center space-x-2">
                <span>
                  共 {logData?.total || 0} 条，每页 {logFilter.limit || 30} 条
                </span>
                <span className="text-ink-3">|</span>
                <span>默认最近10天，日志保留 180 天</span>
              </div>
              {logData && logData.total > 0 && (
                <div className="flex items-center space-x-3">
                  <span>
                    第 {(logFilter.offset || 0) / (logFilter.limit || 30) + 1}/
                    {Math.max(1, Math.ceil(logData.total / (logFilter.limit || 30)))} 页
                  </span>
                  <div className="space-x-2">
                    <button
                      className="px-2 py-1 rounded bg-elevated hover:bg-hover disabled:opacity-40"
                      disabled={(logFilter.offset || 0) === 0}
                      onClick={() => handlePageChange('prev')}
                    >
                      上一页
                    </button>
                    <button
                      className="px-2 py-1 rounded bg-elevated hover:bg-hover disabled:opacity-40"
                      disabled={(logFilter.offset || 0) + (logFilter.limit || 30) >= (logData?.total || 0)}
                      onClick={() => handlePageChange('next')}
                    >
                      下一页
                    </button>
                  </div>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  )
}
