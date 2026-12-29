import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import ReactECharts from '@/components/ECharts'
import { fetchFuturesRanking } from '@/api/futures'
import { fetchResearchMarketPerformance, type ResearchAssetScope, type ResearchHorizon } from '@/api/researchMarket'
import { Skeleton } from '@/components/ui'
import type { CreditSpreadOverview, FuturesOverviewResponse, TreasurySpreadOverview } from '@/types'

const METRIC_LABELS: Record<string, string> = {
  yield_change: '收益率变化',
  credit_yield_change: '信用收益率变化',
  government_yield_change: '同期限国债变化',
  credit_spread_change: '信用利差变化',
  member_long_short_ratio_change: '会员多空比变化',
  top20_long_position_change: '前20多头变化',
  top20_short_position_change: '前20空头变化',
  us_yield_change: '美债收益率变化',
  cn_yield_change: '同期限中债变化',
  cn_us_spread_change: '中美利差变化',
}

const VARIETY_LABELS: Record<string, string> = {
  TS: '2年期(TS)',
  TF: '5年期(TF)',
  T: '10年期(T)',
  TL: '30年期(TL)',
}

/** 信用看板底部 Tab 2：历史分位条 + 时间序列双曲线 + 期限利差横截面双图 */
export function CreditDualCurvePane({ data }: { data?: CreditSpreadOverview }) {
  const series = data?.series ?? []
  const termStructure = data?.term_structure ?? []

  const option = useMemo(() => {
    if (series.length < 2) return null
    return {
      animationDuration: 240,
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12, fontFamily: 'ui-monospace, Consolas, monospace' },
        valueFormatter: (v: number | null) => (v == null ? '—' : `${v.toFixed(3)}%`),
      },
      legend: { top: 4, right: 16, textStyle: { color: 'var(--text-secondary)', fontSize: 12 } },
      grid: { left: 16, right: 62, top: 32, bottom: 26 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: series.map((s) => s.date),
        axisLabel: { color: 'var(--text-muted)', fontSize: 12, hideOverlap: true },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      yAxis: {
        type: 'value',
        position: 'right',
        scale: true,
        axisLabel: { color: 'var(--text-muted)', fontSize: 12, formatter: '{value}%' },
        splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
      },
      series: [
        {
          name: '整体信用债',
          type: 'line',
          smooth: 0.15,
          showSymbol: false,
          data: series.map((s) => s.credit),
          lineStyle: { color: 'var(--chart-3)', width: 1.8 },
          itemStyle: { color: 'var(--chart-3)' },
        },
        {
          name: '同期限国债',
          type: 'line',
          smooth: 0.15,
          showSymbol: false,
          data: series.map((s) => s.gov),
          lineStyle: { color: 'var(--chart-2)', width: 1.8 },
          itemStyle: { color: 'var(--chart-2)' },
        },
      ],
    }
  }, [series])

  const termSpreadBarOption = useMemo(() => {
    if (termStructure.length < 2) return null
    return {
      animationDuration: 240,
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
        valueFormatter: (v: number) => `${v.toFixed(1)}bp`,
      },
      grid: { left: 42, right: 50, top: 8, bottom: 22 },
      xAxis: {
        type: 'value',
        axisLabel: { color: 'var(--text-muted)', fontSize: 12, formatter: '{value}bp' },
        splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
      },
      yAxis: {
        type: 'category',
        inverse: true,
        data: termStructure.map((item) => item.term),
        axisLabel: { color: 'var(--text-secondary)', fontSize: 12 },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      series: [
        {
          type: 'bar',
          data: termStructure.map((item) => item.spread_bp),
          barMaxWidth: 14,
          itemStyle: { color: 'var(--chart-1)', borderRadius: [0, 3, 3, 0] },
          label: { show: true, position: 'right', color: 'var(--text-secondary)', fontSize: 12, formatter: '{c}bp' },
        },
      ],
    }
  }, [termStructure])

  const termCurveOption = useMemo(() => {
    if (termStructure.length < 2) return null
    return {
      animationDuration: 240,
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
        valueFormatter: (v: number) => `${v.toFixed(3)}%`,
      },
      legend: { top: 0, right: 8, textStyle: { color: 'var(--text-secondary)', fontSize: 12 } },
      grid: { left: 16, right: 56, top: 26, bottom: 22 },
      xAxis: {
        type: 'category',
        data: termStructure.map((item) => item.term),
        axisLabel: { color: 'var(--text-muted)', fontSize: 12 },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      yAxis: {
        type: 'value',
        position: 'right',
        scale: true,
        splitNumber: 3,
        axisLabel: { color: 'var(--text-muted)', fontSize: 12, formatter: '{value}%' },
        splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
      },
      series: [
        {
          name: '整体信用',
          type: 'line',
          smooth: 0.2,
          symbolSize: 5,
          data: termStructure.map((i) => i.credit),
          lineStyle: { color: 'var(--chart-3)', width: 1.8 },
          itemStyle: { color: 'var(--chart-3)' },
        },
        {
          name: '国债曲线',
          type: 'line',
          smooth: 0.2,
          symbolSize: 5,
          data: termStructure.map((i) => i.gov),
          lineStyle: { color: 'var(--chart-2)', width: 1.8 },
          itemStyle: { color: 'var(--chart-2)' },
        },
      ],
    }
  }, [termStructure])

  const pct = data?.percentile
  const avgPos =
    data?.avg_bp != null && data?.min_bp != null && data?.max_bp != null && data.max_bp > data.min_bp
      ? Math.max(0, Math.min(100, ((data.avg_bp - data.min_bp) / (data.max_bp - data.min_bp)) * 100))
      : null
  return (
    <div className="tv-depth-pane">
      {pct != null && (
        <div className="tv-percentile-strip">
          <div className="tv-percentile-meta">
            <span>历史分位（{data?.sample_size ?? 0} 交易日）</span>
            <strong>{pct.toFixed(1)}%</strong>
            <small>{pct <= 20 ? '历史低位 · 利差偏窄' : pct >= 80 ? '历史高位 · 利差偏宽' : '历史中位区间'}</small>
            {data?.min_bp != null && data?.max_bp != null && (
              <small>
                区间 {data.min_bp.toFixed(1)} ~ {data.max_bp.toFixed(1)}bp
                {data.avg_bp != null ? ` · 均值 ${data.avg_bp.toFixed(1)}bp` : ''}
              </small>
            )}
          </div>
          <div className="tv-percentile-track">
            <div className="tv-percentile-fill" style={{ width: `${Math.max(2, Math.min(100, pct))}%` }} />
            {avgPos !== null && (
              <i
                className="tv-percentile-avg"
                style={{ left: `${avgPos}%` }}
                title={`历史均值 ${data?.avg_bp?.toFixed(1)}bp`}
              />
            )}
          </div>
        </div>
      )}
      {option ? (
        <ReactECharts opts={{ renderer: 'svg' }} option={option} style={{ height: 210 }} />
      ) : (
        <div className="tv-empty-state">样本不足，暂无双曲线对照</div>
      )}
      {termSpreadBarOption && termCurveOption && (
        <div className="tv-two-col-charts">
          <div className="tv-mini-chart-card">
            <div className="tv-subhead">
              <span>各期限信用利差对比</span>
              <span>横截面</span>
            </div>
            <ReactECharts opts={{ renderer: 'svg' }} option={termSpreadBarOption} style={{ height: 165 }} />
          </div>
          <div className="tv-mini-chart-card">
            <div className="tv-subhead">
              <span>当前信用 vs 国债期限曲线</span>
              <span>{data?.latest?.date ?? ''}</span>
            </div>
            <ReactECharts opts={{ renderer: 'svg' }} option={termCurveOption} style={{ height: 165 }} />
          </div>
        </div>
      )}
    </div>
  )
}

/** 国债期货看板底部 Tab 2：前 20 会员多空席位持仓明细 */
export function FuturesRankingPane({
  overview,
  variety,
  selectedContract,
  onSelectContract,
}: {
  overview?: FuturesOverviewResponse
  variety: string
  selectedContract?: string
  onSelectContract?: (contract: string) => void
}) {
  const [viewMode, setViewMode] = useState<'table' | 'net' | 'compare'>('table')
  const varietyContracts = useMemo(
    () => (overview?.contracts ?? []).filter((c) => c.variety === variety),
    [overview, variety]
  )
  const contract = useMemo(() => {
    if (selectedContract && (overview?.contracts ?? []).some((c) => c.contract === selectedContract)) {
      return selectedContract
    }
    return varietyContracts[0]?.contract ?? ''
  }, [overview, varietyContracts, selectedContract])

  const comparisonOption = useMemo(() => {
    const items = overview?.comparison ?? []
    if (items.length === 0) return null
    return {
      animationDuration: 240,
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
        valueFormatter: (v: number) => (v != null ? v.toFixed(3) : '—'),
      },
      grid: { left: 86, right: 50, top: 12, bottom: 22 },
      xAxis: {
        type: 'value',
        scale: true,
        axisLabel: { color: 'var(--text-muted)', fontSize: 12 },
        splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
      },
      yAxis: {
        type: 'category',
        data: items.map((c) => VARIETY_LABELS[c.variety] ?? c.variety),
        axisLabel: { color: 'var(--text-secondary)', fontSize: 12 },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      series: [
        {
          type: 'bar',
          barMaxWidth: 16,
          data: items.map((c) => ({
            value: c.ratio,
            itemStyle: { color: c.variety === variety ? 'var(--chart-3)' : 'var(--chart-2)', borderRadius: [0, 3, 3, 0] },
          })),
          label: {
            show: true,
            position: 'right',
            color: 'var(--text-secondary)',
            fontSize: 12,
            formatter: (p: { value?: number }) => (p.value != null ? p.value.toFixed(3) : '—'),
          },
          markLine: {
            silent: true,
            symbol: 'none',
            lineStyle: { color: 'var(--border-strong)', type: 'dashed', width: 1 },
            label: { show: true, formatter: '1.0', color: 'var(--text-muted)', fontSize: 12 },
            data: [{ xAxis: 1 }],
          },
        },
      ],
    }
  }, [overview, variety])

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['market-research', 'futures-ranking', contract, overview?.trade_date ?? ''],
    queryFn: () => fetchFuturesRanking(contract, overview?.trade_date ?? undefined),
    enabled: Boolean(contract),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  const netTop = useMemo(() => {
    const byTrader = new Map<string, { trader: string; long: number; short: number }>()
    for (const row of data?.rows ?? []) {
      if (row.long_trader) {
        const cur = byTrader.get(row.long_trader) ?? { trader: row.long_trader, long: 0, short: 0 }
        cur.long += row.long_position ?? 0
        byTrader.set(row.long_trader, cur)
      }
      if (row.short_trader) {
        const cur = byTrader.get(row.short_trader) ?? { trader: row.short_trader, long: 0, short: 0 }
        cur.short += row.short_position ?? 0
        byTrader.set(row.short_trader, cur)
      }
    }
    return Array.from(byTrader.values())
      .map((item) => ({ ...item, net: item.long - item.short }))
      .sort((a, b) => Math.abs(b.net) - Math.abs(a.net))
      .slice(0, 10)
  }, [data])

  if (!contract) return <div className="tv-empty-state">当前品种暂无可用主力合约持仓排名</div>
  if (isLoading)
    return (
      <div className="tv-chart-skeleton">
        <Skeleton height="160px" variant="rectangular" />
      </div>
    )
  if (isError || !data) {
    return (
      <div className="tv-empty-state">
        会员席位排名加载失败{' '}
        <button type="button" onClick={() => void refetch()}>
          重试
        </button>
      </div>
    )
  }

  const maxAbsNet = useMemo(() => Math.max(...netTop.map((item) => Math.abs(item.net)), 1), [netTop])

  return (
    <div className="tv-table-wrap">
      <div className="tv-ranking-summary">
        <span>
          合约{' '}
          {onSelectContract && varietyContracts.length > 1 ? (
            <select
              className="tv-tool-select"
              style={{ height: 26, maxWidth: 120 }}
              aria-label="选择持仓合约"
              value={contract}
              onChange={(e) => onSelectContract(e.target.value)}
            >
              {varietyContracts.map((item) => (
                <option key={item.contract} value={item.contract}>
                  {item.contract}
                </option>
              ))}
            </select>
          ) : (
            <b>{data.contract}</b>
          )}{' '}
          · {data.trade_date}
        </span>
        <span>
          前20多头 {data.summary.long_total.toLocaleString()} ({data.summary.long_change_total >= 0 ? '+' : ''}
          {data.summary.long_change_total.toLocaleString()})
        </span>
        <span>
          前20空头 {data.summary.short_total.toLocaleString()} ({data.summary.short_change_total >= 0 ? '+' : ''}
          {data.summary.short_change_total.toLocaleString()})
        </span>
        <div className="tv-mini-tabs" style={{ marginLeft: 'auto' }}>
          <button type="button" className={viewMode === 'table' ? 'active' : ''} onClick={() => setViewMode('table')}>
            前20席位
          </button>
          <button type="button" className={viewMode === 'net' ? 'active' : ''} onClick={() => setViewMode('net')}>
            机构净仓 Top10
          </button>
          <button
            type="button"
            className={viewMode === 'compare' ? 'active' : ''}
            onClick={() => setViewMode('compare')}
          >
            四品种多空比
          </button>
        </div>
      </div>
      {viewMode === 'compare' ? (
        <div className="tv-depth-pane">
          {comparisonOption ? (
            <ReactECharts opts={{ renderer: 'svg' }} option={comparisonOption} style={{ height: 170 }} />
          ) : (
            <div className="tv-empty-state">暂无四品种多空比数据</div>
          )}
        </div>
      ) : viewMode === 'table' ? (
        <table className="tv-table">
          <thead>
            <tr>
              <th>名次</th>
              <th>多头席位</th>
              <th>多单量 / 增减</th>
              <th>空头席位</th>
              <th>空单量 / 增减</th>
            </tr>
          </thead>
          <tbody>
            {data.rows.slice(0, 20).map((row) => (
              <tr key={row.rank_no}>
                <td>
                  <b>#{row.rank_no}</b>
                </td>
                <td>{row.long_trader || '—'}</td>
                <td>
                  {row.long_position != null ? row.long_position.toLocaleString() : '—'}
                  {row.long_change != null && (
                    <small className={row.long_change > 0 ? 'is-up' : row.long_change < 0 ? 'is-down' : ''}>
                      {' '}
                      ({row.long_change > 0 ? '+' : ''}
                      {row.long_change})
                    </small>
                  )}
                </td>
                <td>{row.short_trader || '—'}</td>
                <td>
                  {row.short_position != null ? row.short_position.toLocaleString() : '—'}
                  {row.short_change != null && (
                    <small className={row.short_change > 0 ? 'is-up' : row.short_change < 0 ? 'is-down' : ''}>
                      {' '}
                      ({row.short_change > 0 ? '+' : ''}
                      {row.short_change})
                    </small>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <table className="tv-table">
          <thead>
            <tr>
              <th>排名</th>
              <th>期货席位</th>
              <th>多单</th>
              <th>空单</th>
              <th>净持仓 (多−空)</th>
            </tr>
          </thead>
          <tbody>
            {netTop.map((item, idx) => (
              <tr key={item.trader}>
                <td>
                  <b>#{idx + 1}</b>
                </td>
                <td>
                  <b>{item.trader}</b>
                </td>
                <td>{item.long.toLocaleString()}</td>
                <td>{item.short.toLocaleString()}</td>
                <td className={item.net > 0 ? 'is-up' : item.net < 0 ? 'is-down' : ''}>
                  <div className="tv-net-bar-cell">
                    <span>
                      {item.net > 0 ? '+' : ''}
                      {item.net.toLocaleString()}
                    </span>
                    <span className="tv-net-bar-track" aria-hidden="true">
                      <i
                        className={item.net >= 0 ? 'is-up' : 'is-down'}
                        style={{ width: `${Math.max(4, Math.round((Math.abs(item.net) / maxAbsNet) * 100))}%` }}
                      />
                    </span>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

/** 中美利差看板底部 Tab 2：中债 vs 美债双曲线 + 美债期限曲线形态 */
export function UstSpreadComparePane({ data }: { data?: TreasurySpreadOverview }) {
  const series = data?.series ?? []
  const curve = data?.curve ?? []
  const dualOption = useMemo(() => {
    if (series.length < 2) return null
    return {
      animationDuration: 240,
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12, fontFamily: 'ui-monospace, Consolas, monospace' },
      },
      legend: { top: 4, right: 16, textStyle: { color: 'var(--text-secondary)', fontSize: 12 } },
      grid: { left: 56, right: 62, top: 32, bottom: 26 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: series.map((s) => s.date),
        axisLabel: { color: 'var(--text-muted)', fontSize: 12, hideOverlap: true },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      yAxis: [
        {
          type: 'value',
          position: 'right',
          scale: true,
          axisLabel: { color: 'var(--text-muted)', fontSize: 12, formatter: '{value}%' },
          splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
        },
        {
          type: 'value',
          position: 'left',
          scale: true,
          axisLabel: { color: 'var(--text-muted)', fontSize: 12, formatter: '{value}bp' },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: '美债 (%)',
          type: 'line',
          yAxisIndex: 0,
          smooth: 0.15,
          showSymbol: false,
          data: series.map((s) => s.us),
          lineStyle: { color: 'var(--chart-2)', width: 1.8 },
          itemStyle: { color: 'var(--chart-2)' },
        },
        {
          name: '中债 (%)',
          type: 'line',
          yAxisIndex: 0,
          smooth: 0.15,
          showSymbol: false,
          data: series.map((s) => s.cn),
          lineStyle: { color: 'var(--chart-3)', width: 1.8 },
          itemStyle: { color: 'var(--chart-3)' },
        },
        {
          name: '中美利差 (bp)',
          type: 'line',
          yAxisIndex: 1,
          smooth: 0.15,
          showSymbol: false,
          data: series.map((s) => s.spread_bp),
          lineStyle: { color: 'var(--chart-1)', width: 1.5, type: 'dashed' },
          itemStyle: { color: 'var(--chart-1)' },
        },
      ],
    }
  }, [series])

  const curveOption = useMemo(() => {
    if (curve.length < 2) return null
    return {
      animationDuration: 240,
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12, fontFamily: 'ui-monospace, Consolas, monospace' },
        valueFormatter: (v: number) => `${v.toFixed(3)}%`,
      },
      grid: { left: 16, right: 58, top: 24, bottom: 26 },
      xAxis: {
        type: 'category',
        data: curve.map((c) => c.term),
        axisLabel: { color: 'var(--text-muted)', fontSize: 12 },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      yAxis: {
        type: 'value',
        position: 'right',
        scale: true,
        splitNumber: 3,
        axisLabel: { color: 'var(--text-muted)', fontSize: 12, formatter: '{value}%' },
        splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
      },
      series: [
        {
          name: '美债期限曲线',
          type: 'line',
          smooth: 0.2,
          symbolSize: 6,
          data: curve.map((c) => c.value),
          lineStyle: { color: 'var(--chart-6)', width: 1.9 },
          itemStyle: { color: 'var(--chart-6)' },
          areaStyle: { color: 'var(--chart-1)/8' },
        },
      ],
    }
  }, [curve])

  if (!dualOption) return <div className="tv-empty-state">共同交易日样本不足，暂无对照图</div>
  const pct = data?.percentile
  const pctHint =
    pct === undefined
      ? ''
      : pct <= 20
        ? '历史低位 · 倒挂相对较深'
        : pct >= 80
          ? '历史高位 · 倒挂相对较浅'
          : '历史中位区间'

  const avgPos =
    data?.avg_bp != null && data?.min_bp != null && data?.max_bp != null && data.max_bp > data.min_bp
      ? Math.max(0, Math.min(100, ((data.avg_bp - data.min_bp) / (data.max_bp - data.min_bp)) * 100))
      : null

  const curveByTerm = Object.fromEntries(curve.map((c) => [c.term, c.value]))
  const us10y2y =
    curveByTerm['10Y'] !== undefined && curveByTerm['2Y'] !== undefined
      ? (curveByTerm['10Y'] - curveByTerm['2Y']) * 100
      : null
  const us30y10y =
    curveByTerm['30Y'] !== undefined && curveByTerm['10Y'] !== undefined
      ? (curveByTerm['30Y'] - curveByTerm['10Y']) * 100
      : null
  const usShape = us10y2y === null ? null : us10y2y > 80 ? '陡峭' : us10y2y > 0 ? '正常上倾' : '倒挂'

  return (
    <div className="tv-depth-pane">
      {pct !== undefined && (
        <div className="tv-percentile-strip">
          <div className="tv-percentile-meta">
            <span>中美利差历史分位</span>
            <strong>{pct.toFixed(1)}%</strong>
            <small>{pctHint}</small>
            {data?.min_bp != null && data?.avg_bp != null && data?.max_bp != null && (
              <small>
                区间 {data.min_bp.toFixed(0)}bp · 均值 {data.avg_bp.toFixed(0)}bp · 峰值 {data.max_bp.toFixed(0)}bp
              </small>
            )}
          </div>
          <div className="tv-percentile-track">
            <div className="tv-percentile-fill" style={{ width: `${Math.max(4, Math.min(100, pct))}%` }} />
            {avgPos !== null && (
              <i
                className="tv-percentile-avg"
                style={{ left: `${avgPos}%` }}
                title={`历史均值 ${data?.avg_bp?.toFixed(0)}bp`}
              />
            )}
          </div>
        </div>
      )}
      <ReactECharts opts={{ renderer: 'svg' }} option={dualOption} style={{ height: 215 }} />
      {curveOption && (
        <div className="tv-ust-curve-box">
          <div className="tv-subhead">
            <span>最新美债收益率期限曲线</span>
            <span className="tv-ust-shape-pills">
              {us10y2y !== null && (
                <span>
                  10Y−2Y{' '}
                  <b className={us10y2y >= 0 ? 'tone-up' : 'tone-down'}>
                    {us10y2y > 0 ? '+' : ''}
                    {us10y2y.toFixed(0)}bp
                  </b>
                </span>
              )}
              {us30y10y !== null && (
                <span>
                  30Y−10Y{' '}
                  <b className={us30y10y >= 0 ? 'tone-up' : 'tone-down'}>
                    {us30y10y > 0 ? '+' : ''}
                    {us30y10y.toFixed(0)}bp
                  </b>
                </span>
              )}
              {usShape && <em className="tv-shape-tag">{usShape}</em>}
            </span>
          </div>
          <ReactECharts opts={{ renderer: 'svg' }} option={curveOption} style={{ height: 150 }} />
          {usShape === '倒挂' && (
            <p className="tv-pane-footnote">曲线形态：倒挂（短端高于长端，通常反映紧缩预期）。</p>
          )}
        </div>
      )}
    </div>
  )
}

/** 底部「近期表现」Tab：1D/5D/20D 多指标拆解 + 近24日变动柱图 + 近10日明细表 */
export function AssetPerformanceDockPane({
  assetScope,
  selector,
  dates,
  values,
  valueUnit,
  changeUnit,
  scale = 1,
  digits = 2,
  horizon: controlledHorizon,
  onChangeHorizon,
}: {
  assetScope: ResearchAssetScope
  selector: string
  dates: string[]
  values: Array<number | null>
  valueUnit: string
  changeUnit: string
  scale?: number
  digits?: number
  horizon?: ResearchHorizon
  onChangeHorizon?: (next: ResearchHorizon) => void
}) {
  const [localHorizon, setLocalHorizon] = useState<ResearchHorizon>('1D')
  const horizon = controlledHorizon ?? localHorizon
  const setHorizon = (next: ResearchHorizon) => {
    if (onChangeHorizon) onChangeHorizon(next)
    else setLocalHorizon(next)
  }
  const perfQ = useQuery({
    queryKey: ['market-dock-perf', assetScope, selector, horizon],
    queryFn: () => fetchResearchMarketPerformance(assetScope, selector, horizon),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  const changes = useMemo(() => {
    const valid: Array<{ date: string; value: number; change: number | null }> = []
    const len = Math.min(dates.length, values.length)
    for (let i = 0; i < len; i += 1) {
      const v = values[i]
      if (v === null || !Number.isFinite(v)) continue
      const prev = valid.length > 0 ? valid[valid.length - 1].value : null
      valid.push({
        date: dates[i],
        value: v,
        change: prev === null ? null : (v - prev) * scale,
      })
    }
    return valid
  }, [dates, values, scale])

  const barOption = useMemo(() => {
    const visible = changes.slice(-24)
    if (visible.length < 2) return null
    const chgDigits = changeUnit === 'bp' ? 1 : 3
    return {
      animationDuration: 220,
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12, fontFamily: 'ui-monospace, Consolas, monospace' },
        valueFormatter: (v: number | null) =>
          v == null ? '—' : `${v > 0 ? '+' : ''}${v.toFixed(chgDigits)}${changeUnit}`,
      },
      grid: { left: 14, right: 56, top: 14, bottom: 24 },
      xAxis: {
        type: 'category',
        data: visible.map((p) => p.date.slice(5)),
        axisLabel: { color: 'var(--text-muted)', fontSize: 12, hideOverlap: true },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      yAxis: {
        type: 'value',
        position: 'right',
        splitNumber: 3,
        axisLabel: { color: 'var(--text-muted)', fontSize: 12, formatter: `{value}${changeUnit}` },
        splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
      },
      series: [
        {
          type: 'bar',
          barMaxWidth: 11,
          data: visible.map((p) => ({
            value: p.change,
            itemStyle: {
              color: p.change == null || p.change === 0 ? 'var(--border-strong)' : p.change > 0 ? 'var(--sem-up)' : 'var(--sem-down)',
              borderRadius: [2, 2, 0, 0],
            },
          })),
          markLine: { silent: true, symbol: 'none', lineStyle: { color: 'var(--border-strong)', width: 1 }, data: [{ yAxis: 0 }] },
        },
      ],
    }
  }, [changes, changeUnit])

  const chgDigits = changeUnit === 'bp' ? 1 : 3

  return (
    <div className="tv-depth-pane">
      <div className="tv-forecast-review-head" style={{ marginBottom: 8 }}>
        <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>区间多指标变动拆解</span>
        <div className="tv-mini-tabs">
          {(['1D', '5D', '20D'] as ResearchHorizon[]).map((h) => (
            <button key={h} type="button" className={horizon === h ? 'active' : ''} onClick={() => setHorizon(h)}>
              {h}
            </button>
          ))}
        </div>
      </div>

      {perfQ.isLoading ? (
        <Skeleton height="54px" variant="rectangular" />
      ) : perfQ.isError ? (
        <div className="tv-empty-state" style={{ marginBottom: 10 }}>
          区间表现暂不可用{' '}
          <button type="button" onClick={() => void perfQ.refetch()}>
            重试
          </button>
        </div>
      ) : (perfQ.data?.items ?? []).length > 0 ? (
        <div className="tv-forecast-review-grid" style={{ marginBottom: 10 }}>
          {(perfQ.data?.items ?? []).map((item) => {
            const d = item.unit === 'bp' ? 1 : item.unit === 'contracts' ? 0 : 3
            const val = item.change_value
            const tone = val == null || val === 0 ? 'flat' : val > 0 ? 'up' : 'down'
            return (
              <div key={item.target_metric} className="tv-review-stat">
                <span>{METRIC_LABELS[item.target_metric] ?? item.target_metric}</span>
                <strong className={`tone-${tone}`}>
                  {item.quality_status === 'available' && val !== null
                    ? `${val > 0 ? '+' : ''}${val.toFixed(d)}${item.unit}`
                    : '数据不足'}
                </strong>
                <small>
                  {item.start_at && item.end_at ? `${item.start_at} → ${item.end_at}` : '缺少足够有效观测'}
                </small>
              </div>
            )
          })}
        </div>
      ) : null}

      <div className="tv-perf-split">
        <div className="tv-mini-chart-card">
          <div className="tv-subhead">
            <span>近 24 日变动柱状图</span>
            <span>{changeUnit || '日变动'}</span>
          </div>
          {barOption ? (
            <ReactECharts opts={{ renderer: 'svg' }} option={barOption} style={{ height: 185 }} />
          ) : (
            <div className="tv-empty-state">样本不足</div>
          )}
        </div>
        <div className="tv-mini-chart-card">
          <div className="tv-subhead">
            <span>最近 10 个观测日明细</span>
            <span>精确数值</span>
          </div>
          <table className="tv-table">
            <thead>
              <tr>
                <th>日期</th>
                <th>观测值</th>
                <th>较前值</th>
              </tr>
            </thead>
            <tbody>
              {changes
                .slice(-10)
                .reverse()
                .map((pt) => (
                  <tr key={pt.date}>
                    <td>{pt.date}</td>
                    <td>
                      <b>
                        {pt.value.toFixed(digits)}
                        {valueUnit}
                      </b>
                    </td>
                    <td
                      className={
                        pt.change != null && pt.change > 0
                          ? 'is-up'
                          : pt.change != null && pt.change < 0
                            ? 'is-down'
                            : ''
                      }
                    >
                      {pt.change == null
                        ? '—'
                        : `${pt.change > 0 ? '+' : ''}${pt.change.toFixed(chgDigits)}${changeUnit}`}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
