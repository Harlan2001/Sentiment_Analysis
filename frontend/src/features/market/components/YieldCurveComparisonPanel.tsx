import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import ReactECharts from '@/components/ECharts'
import { useChartTheme } from '@/contexts/AppearanceContext'
import { fetchYieldCurveComparison } from '@/api/market'
import { DatePickerInput, Skeleton } from '@/components/ui'
import '../pages/market-data.css'

const CURVE_LINE_TYPES: Array<'solid' | 'dashed' | 'dotted'> = ['solid', 'dashed', 'dotted', 'dashed']

function shiftDate(isoDate: string, days: number): string {
  const dt = new Date(`${isoDate}T00:00:00Z`)
  if (Number.isNaN(dt.getTime())) return isoDate
  dt.setUTCDate(dt.getUTCDate() + days)
  return dt.toISOString().slice(0, 10)
}

function diffCellStyle(diffBp: number | null, upHex: string, downHex: string) {
  if (diffBp === null || diffBp === 0) return undefined
  const alphaHex = Math.round((Math.min(Math.abs(diffBp) / 25, 1) * 0.24 + 0.08) * 255)
    .toString(16)
    .padStart(2, '0')
  return { backgroundColor: `${diffBp > 0 ? upHex : downHex}${alphaHex}` }
}

interface YieldCurveComparisonPanelProps {
  latestTradeDate?: string
  selectedTerm?: string
  onSelectTerm?: (term: string) => void
}

export function YieldCurveComparisonPanel({
  latestTradeDate,
  selectedTerm,
  onSelectTerm,
}: YieldCurveComparisonPanelProps) {
  const chartTheme = useChartTheme()
  const curveColors = chartTheme.series
  const [customDates, setCustomDates] = useState<string[] | undefined>(undefined)
  const [dateInput, setDateInput] = useState('')

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['market-data', 'yield-curves', customDates?.join(',') ?? 'default'],
    queryFn: () => fetchYieldCurveComparison(customDates),
    staleTime: 5 * 60 * 1000,
  })

  const anchorDate = data?.latest_trade_date ?? latestTradeDate ?? ''

  const applyPreset = (offsets: number[] | null) => {
    if (!offsets || !anchorDate) {
      setCustomDates(undefined)
      return
    }
    setCustomDates(offsets.map((offset) => shiftDate(anchorDate, offset)))
  }

  const addCustomDate = () => {
    const trimmed = dateInput.trim()
    if (!/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) return
    const existing = customDates ?? (data?.curves.map((c) => c.requested_date) ?? (anchorDate ? [anchorDate] : []))
    if (existing.includes(trimmed)) {
      setDateInput('')
      return
    }
    const next = [...existing.slice(0, 3), trimmed]
    setCustomDates(next)
    setDateInput('')
  }

  const removeDate = (targetDate: string) => {
    const existing = customDates ?? (data?.curves.map((c) => c.requested_date) ?? [])
    if (existing.length <= 1) return
    setCustomDates(existing.filter((d) => d !== targetDate))
  }

  const option = useMemo(() => {
    if (!data || !data.curves.length) return {}
    return {
      animationDuration: 300,
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
        valueFormatter: (value: number | null) => (value == null ? '—' : `${value.toFixed(3)}%`),
      },
      legend: {
        top: 2,
        textStyle: { color: 'var(--text-secondary)', fontSize: 12 },
        itemWidth: 16,
        itemHeight: 8,
      },
      grid: { left: 48, right: 20, top: 38, bottom: 32 },
      xAxis: {
        type: 'category',
        data: data.periods,
        axisLabel: { color: 'var(--text-muted)', fontSize: 12 },
        axisTick: { show: false },
        axisLine: { lineStyle: { color: 'var(--border-strong)' } },
      },
      yAxis: {
        type: 'value',
        scale: true,
        splitNumber: 4,
        axisLabel: { color: 'var(--text-muted)', fontSize: 12, formatter: '{value}%' },
        axisTick: { show: false },
        axisLine: { lineStyle: { color: 'var(--border-strong)' } },
        splitLine: { lineStyle: { color: 'var(--border-default)', type: 'dashed' } },
      },
      series: data.curves.map((curve, idx) => ({
        name: curve.effective_date ? `${curve.label} (${curve.effective_date})` : `${curve.label} (无数据)`,
        type: 'line',
        smooth: 0.25,
        symbolSize: 6,
        connectNulls: true,
        data: data.periods.map((period) => curve.values[period] ?? null),
        lineStyle: {
          color: curveColors[idx % curveColors.length],
          width: idx === 0 ? 2.4 : 1.8,
          type: CURVE_LINE_TYPES[idx % CURVE_LINE_TYPES.length],
        },
        itemStyle: { color: curveColors[idx % curveColors.length] },
      })),
    }
  }, [data, curveColors])

  const substitutedCurves = (data?.curves ?? []).filter((c) => c.substituted || c.missing)

  return (
    <section className="market-data-curve-compare" aria-label="多日期收益率曲线比较">
      <header className="curve-compare-header">
        <div>
          <h2>多日期收益率曲线叠加对比</h2>
          <p>{data?.source ?? '中债国债收益率曲线'} · 同口径期限叠加，色深仅辅助扫描，以数值为准</p>
        </div>
        <div className="curve-compare-controls">
          <button type="button" className={!customDates ? 'active' : ''} onClick={() => applyPreset(null)}>默认(现/1周/1月)</button>
          <button type="button" onClick={() => applyPreset([0, -30, -90])} disabled={!anchorDate}>现/1月/3月</button>
          <button type="button" onClick={() => applyPreset([0, -7, -30, -90])} disabled={!anchorDate}>4期全对比</button>
          <div className="curve-date-adder">
            <DatePickerInput
              aria-label="添加对比日期"
              value={dateInput}
              max={anchorDate || undefined}
              onChange={setDateInput}
              className="w-36"
            />
            <button type="button" onClick={addCustomDate} disabled={!dateInput}>添加日期</button>
          </div>
        </div>
      </header>

      {isLoading && <Skeleton height="300px" variant="rectangular" />}
      {isError && (
        <div className="market-data-detail-state">
          多日期收益率曲线加载失败
          <button type="button" onClick={() => refetch()}>重新加载</button>
        </div>
      )}

      {!isLoading && !isError && data && (
        <>
          {data.curves.length > 0 && (
            <div className="curve-compare-chips">
              {data.curves.map((curve, idx) => (
                <span key={`${curve.requested_date}-${idx}`} className="curve-compare-chip">
                  <i style={{ backgroundColor: curveColors[idx % curveColors.length] }} />
                  <b>{curve.label}</b>
                  <span>{curve.effective_date ?? '无可用数据'}</span>
                  {data.curves.length > 1 && idx > 0 && (
                    <button
                      type="button"
                      aria-label={`移除对比日期 ${curve.requested_date}`}
                      onClick={() => removeDate(curve.requested_date)}
                    >
                      ×
                    </button>
                  )}
                </span>
              ))}
            </div>
          )}

          {substitutedCurves.length > 0 && (
            <div className="curve-compare-notices" role="note">
              {substitutedCurves.map((curve) => (
                <span key={`notice-${curve.requested_date}`}>
                  {curve.missing
                    ? `日期 ${curve.requested_date} 之前暂无可用交易数据。`
                    : `日期 ${curve.requested_date} 无交易数据，已自动采用最近有效交易日 ${curve.effective_date}。`}
                </span>
              ))}
            </div>
          )}

          <ReactECharts opts={{ renderer: 'svg' }} option={option} style={{ height: 270 }} />

          <div className="curve-compare-table-wrap">
            <table className="curve-compare-table">
              <thead>
                <tr>
                  <th>期限</th>
                  {data.curves.map((curve, idx) => (
                    <th key={`th-${curve.requested_date}-${idx}`}>
                      <div>{curve.label}</div>
                      <small>{curve.effective_date ?? '无数据'} ({data.unit})</small>
                    </th>
                  ))}
                  {data.curves.slice(1).map((curve, idx) => (
                    <th key={`th-diff-${curve.requested_date}-${idx}`}>
                      <div>基准较{curve.label}</div>
                      <small>变动 ({data.diff_unit})</small>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.comparison_rows.map((row) => (
                  <tr
                    key={row.period}
                    className={selectedTerm === row.period ? 'is-selected' : ''}
                    onClick={() => onSelectTerm?.(row.period)}
                  >
                    <td className="curve-period-cell">{row.period}</td>
                    {row.values.map((val, idx) => (
                      <td key={`val-${row.period}-${idx}`}>{val !== null ? `${val.toFixed(3)}%` : '—'}</td>
                    ))}
                    {row.diffs_bp.slice(1).map((diff, idx) => (
                      <td
                        key={`diff-${row.period}-${idx}`}
                        style={diffCellStyle(diff, chartTheme.up, chartTheme.down)}
                        className={diff !== null && diff > 0 ? 'is-up' : diff !== null && diff < 0 ? 'is-down' : ''}
                      >
                        {diff === null ? '—' : `${diff > 0 ? '+' : ''}${diff.toFixed(1)}bp`}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  )
}
