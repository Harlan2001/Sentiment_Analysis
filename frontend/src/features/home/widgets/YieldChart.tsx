import { lazy, Suspense, useState } from 'react'
import { useChartTheme } from '@/contexts/AppearanceContext'
import { useHomeMarket } from './MarketSnapshotWidget'
import { Card, SummaryState, Switch } from './SummaryState'

const ReactECharts = lazy(() => import('@/components/ECharts'))

function sameDaySpread(
  rows: { selector: string; latest?: { observed_at?: string; value: number | null } | null }[],
  day: string | null | undefined,
  longTerm: string,
  shortTerm: string
): string | null {
  if (!day) return null
  const longVal = rows.find((r) => r.selector === longTerm && r.latest?.observed_at === day)?.latest?.value
  const shortVal = rows.find((r) => r.selector === shortTerm && r.latest?.observed_at === day)?.latest?.value
  if (longVal == null || shortVal == null || !Number.isFinite(longVal) || !Number.isFinite(shortVal)) return null
  const bp = (longVal - shortVal) * 100
  return `${longTerm}-${shortTerm} ${bp > 0 ? '+' : ''}${bp.toFixed(1)}bp`
}

export function YieldChart() {
  const [trend, setTrend] = useState(false)
  const chartTheme = useChartTheme()
  const query = useHomeMarket('cn_gov_bond')
  const rows = query.data?.instruments ?? []
  const tenYear = rows.find((row) => row.selector === '10Y')
  const series = tenYear?.series ?? []
  const date = tenYear?.latest?.observed_at ?? query.data?.observed_at
  const past = series.at(-21)?.observed_at ?? series[0]?.observed_at
  const axis = trend ? series.map((p) => (p.observed_at ?? '').slice(5, 10)) : rows.map((r) => r.selector)
  // 同一条曲线只显示同一观察日的数据，缺失的期限保留断点。
  const atDate = (day: string) =>
    rows.map((r) =>
      r.latest?.observed_at === day ? r.latest.value : (r.series.find((p) => p.observed_at === day)?.value ?? null)
    )
  const values = trend ? series.map((p) => p.value) : date ? atDate(date) : []
  const previous = !trend && past && past !== date ? atDate(past) : []
  const showPrevious = previous.some((n) => n != null)

  const spread10Y2Y = !trend ? sameDaySpread(rows, date, '10Y', '2Y') : null
  const spread30Y10Y = !trend ? sameDaySpread(rows, date, '30Y', '10Y') : null
  const finiteTrend = trend ? values.filter((v): v is number => v != null && Number.isFinite(v)) : []
  const trendRange =
    finiteTrend.length >= 2
      ? `区间 ${Math.min(...finiteTrend).toFixed(3)}%–${Math.max(...finiteTrend).toFixed(3)}%`
      : null

  const primaryLine = chartTheme.accent
  const priorLine = chartTheme.secondary

  const option = {
    animation: false,
    grid: { left: 50, right: 18, top: 12, bottom: 26 },
    tooltip: {
      trigger: 'axis',
      confine: true,
      backgroundColor: chartTheme.tooltipBg,
      borderColor: chartTheme.tooltipBorder,
      textStyle: { color: chartTheme.tooltipText, fontSize: chartTheme.tooltipFontSize },
      valueFormatter: (value: number | null) => (value == null ? '—' : value.toFixed(3) + '%'),
    },
    xAxis: {
      type: 'category',
      data: axis,
      boundaryGap: false,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: chartTheme.axisLabel, fontSize: chartTheme.axisFontSize, hideOverlap: true, margin: 9 },
    },
    yAxis: {
      type: 'value',
      scale: true,
      splitNumber: 4,
      axisLabel: { color: chartTheme.axisLabel, fontSize: chartTheme.axisFontSize, formatter: '{value}%' },
      splitLine: { lineStyle: { color: chartTheme.splitLine, type: 'dashed' } },
    },
    series: [
      {
        type: 'line',
        name: trend ? '10Y' : date,
        data: values,
        symbol: 'circle',
        showSymbol: !trend || values.length === 1,
        symbolSize: 5,
        itemStyle: { color: primaryLine },
        lineStyle: { width: 2.2 },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: `${primaryLine}30` },
              { offset: 1, color: `${primaryLine}00` },
            ],
          },
        },
      },
      ...(showPrevious
        ? [
            {
              type: 'line',
              name: past,
              data: previous,
              symbol: previous.filter((n) => n != null).length === 1 ? 'circle' : 'none',
              itemStyle: { color: priorLine },
              lineStyle: { type: 'dashed', width: 1.7 },
            },
          ]
        : []),
    ],
  }
  const firstObserved = series[0]?.observed_at ?? ''
  const lastObserved = series.at(-1)?.observed_at ?? ''
  return (
    <Card
      title="中国国债收益率"
      to="/info?asset=cgb&tenor=10Y"
      action="看板"
      controls={<Switch label="国债图表" options={['期限曲线', '10Y 走势']} second={trend} onChange={setTrend} />}
    >
      {values.some((v) => v != null) ? (
        <>
          <div className="yield-key">
            <div className="yield-key-legend">
              <span>{trend ? '10Y · ' + firstObserved + ' 至 ' + lastObserved : date}</span>
              {showPrevious && <span>{past}</span>}
            </div>
            <div className="yield-key-metrics">
              {spread10Y2Y && <em>{spread10Y2Y}</em>}
              {spread30Y10Y && <em>{spread30Y10Y}</em>}
              {trendRange && <em>{trendRange}</em>}
            </div>
          </div>
          <div className="yield-plot" role="img" aria-label={trend ? '10 年期国债收益率走势' : '各期限国债收益率对比'}>
            <Suspense fallback={<div className="summary-state">图表加载中…</div>}>
              <ReactECharts
                option={option}
                notMerge
                opts={{ renderer: 'svg' }}
                style={{ height: '100%', width: '100%' }}
              />
            </Suspense>
          </div>
        </>
      ) : (
        <SummaryState query={query} empty="暂无国债收益率数据" />
      )}
    </Card>
  )
}
