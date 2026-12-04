import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import ReactECharts from '@/components/ECharts'
import { fetchFuturesRanking } from '@/api/futures'
import { Skeleton } from '@/components/ui'
import type { CreditSpreadOverview, FuturesOverviewResponse, TreasurySpreadOverview } from '@/types'

/** 信用看板底部 Tab 2：历史分位条 + 信用债 vs 同期限国债双曲线对照 */
export function CreditDualCurvePane({ data }: { data?: CreditSpreadOverview }) {
  const series = data?.series ?? []
  const option = useMemo(() => {
    if (series.length < 2) return null
    return {
      animationDuration: 240,
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#18181c',
        borderColor: '#32333b',
        textStyle: { color: '#ececef', fontSize: 11, fontFamily: 'ui-monospace, Consolas, monospace' },
        valueFormatter: (v: number | null) => (v == null ? '—' : `${v.toFixed(3)}%`),
      },
      legend: { top: 4, right: 16, textStyle: { color: '#8e909b', fontSize: 11 } },
      grid: { left: 16, right: 58, top: 30, bottom: 24 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: series.map((s) => s.date),
        axisLabel: { color: '#6e707a', fontSize: 10, hideOverlap: true },
        axisLine: { lineStyle: { color: '#26272e' } },
      },
      yAxis: {
        type: 'value',
        position: 'right',
        scale: true,
        axisLabel: { color: '#7c7e88', fontSize: 10, formatter: '{value}%' },
        splitLine: { lineStyle: { color: '#1b1c22' } },
      },
      series: [
        { name: '整体信用债', type: 'line', smooth: 0.15, showSymbol: false, data: series.map((s) => s.credit), lineStyle: { color: '#d6a45b', width: 1.8 }, itemStyle: { color: '#d6a45b' } },
        { name: '同期限国债', type: 'line', smooth: 0.15, showSymbol: false, data: series.map((s) => s.gov), lineStyle: { color: '#65c9b2', width: 1.8 }, itemStyle: { color: '#65c9b2' } },
      ],
    }
  }, [series])

  const pct = data?.percentile
  return (
    <div className="tv-depth-pane">
      {pct != null && (
        <div className="tv-percentile-strip">
          <div className="tv-percentile-meta">
            <span>历史分位（{data?.sample_size ?? 0} 交易日）</span>
            <strong>{pct.toFixed(1)}%</strong>
            {data?.min_bp != null && data?.max_bp != null && (
              <small>区间 {data.min_bp.toFixed(1)} ~ {data.max_bp.toFixed(1)}bp{data.avg_bp != null ? ` · 均值 ${data.avg_bp.toFixed(1)}bp` : ''}</small>
            )}
          </div>
          <div className="tv-percentile-track">
            <div className="tv-percentile-fill" style={{ width: `${Math.max(2, Math.min(100, pct))}%` }} />
          </div>
        </div>
      )}
      {option ? (
        <ReactECharts opts={{ renderer: 'svg' }} option={option} style={{ height: 220 }} />
      ) : (
        <div className="tv-empty-state">样本不足，暂无双曲线对照</div>
      )}
    </div>
  )
}

/** 国债期货看板底部 Tab 2：前 20 会员多空席位持仓明细 */
export function FuturesRankingPane({
  overview,
  variety,
}: {
  overview?: FuturesOverviewResponse
  variety: string
}) {
  const contract = useMemo(() => {
    const match = (overview?.contracts ?? []).find((c) => c.variety === variety)
    return match?.contract ?? ''
  }, [overview, variety])

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['market-research', 'futures-ranking', contract, overview?.trade_date ?? ''],
    queryFn: () => fetchFuturesRanking(contract, overview?.trade_date ?? undefined),
    enabled: Boolean(contract),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  if (!contract) return <div className="tv-empty-state">当前品种暂无可用主力合约持仓排名</div>
  if (isLoading) return <div className="tv-chart-skeleton"><Skeleton height="160px" variant="rectangular" /></div>
  if (isError || !data) {
    return (
      <div className="tv-empty-state">
        会员席位排名加载失败 <button type="button" onClick={() => void refetch()}>重试</button>
      </div>
    )
  }

  return (
    <div className="tv-table-wrap">
      <div className="tv-ranking-summary">
        <span>合约 <b>{data.contract}</b> · {data.trade_date}</span>
        <span>前20多头 {data.summary.long_total.toLocaleString()} ({data.summary.long_change_total >= 0 ? '+' : ''}{data.summary.long_change_total.toLocaleString()})</span>
        <span>前20空头 {data.summary.short_total.toLocaleString()} ({data.summary.short_change_total >= 0 ? '+' : ''}{data.summary.short_change_total.toLocaleString()})</span>
      </div>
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
          {data.rows.slice(0, 12).map((row) => (
            <tr key={row.rank_no}>
              <td><b>#{row.rank_no}</b></td>
              <td>{row.long_trader || '—'}</td>
              <td>
                {row.long_position != null ? row.long_position.toLocaleString() : '—'}
                {row.long_change != null && (
                  <small className={row.long_change > 0 ? 'is-up' : row.long_change < 0 ? 'is-down' : ''}>
                    {' '}({row.long_change > 0 ? '+' : ''}{row.long_change})
                  </small>
                )}
              </td>
              <td>{row.short_trader || '—'}</td>
              <td>
                {row.short_position != null ? row.short_position.toLocaleString() : '—'}
                {row.short_change != null && (
                  <small className={row.short_change > 0 ? 'is-up' : row.short_change < 0 ? 'is-down' : ''}>
                    {' '}({row.short_change > 0 ? '+' : ''}{row.short_change})
                  </small>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** 中美利差看板底部 Tab 2：中债 vs 美债双曲线 + 中美利差走势 */
export function UstSpreadComparePane({ data }: { data?: TreasurySpreadOverview }) {
  const series = data?.series ?? []
  const dualOption = useMemo(() => {
    if (series.length < 2) return null
    return {
      animationDuration: 240,
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#18181c',
        borderColor: '#32333b',
        textStyle: { color: '#ececef', fontSize: 11, fontFamily: 'ui-monospace, Consolas, monospace' },
      },
      legend: { top: 4, right: 16, textStyle: { color: '#8e909b', fontSize: 11 } },
      grid: { left: 16, right: 58, top: 30, bottom: 24 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: series.map((s) => s.date),
        axisLabel: { color: '#6e707a', fontSize: 10, hideOverlap: true },
        axisLine: { lineStyle: { color: '#26272e' } },
      },
      yAxis: [
        { type: 'value', position: 'right', scale: true, axisLabel: { color: '#7c7e88', fontSize: 10, formatter: '{value}%' }, splitLine: { lineStyle: { color: '#1b1c22' } } },
        { type: 'value', position: 'left', scale: true, axisLabel: { color: '#7c7e88', fontSize: 10, formatter: '{value}bp' }, splitLine: { show: false } },
      ],
      series: [
        { name: '美债 (%)', type: 'line', yAxisIndex: 0, smooth: 0.15, showSymbol: false, data: series.map((s) => s.us), lineStyle: { color: '#65c9b2', width: 1.8 }, itemStyle: { color: '#65c9b2' } },
        { name: '中债 (%)', type: 'line', yAxisIndex: 0, smooth: 0.15, showSymbol: false, data: series.map((s) => s.cn), lineStyle: { color: '#d6a45b', width: 1.8 }, itemStyle: { color: '#d6a45b' } },
        { name: '中美利差 (bp)', type: 'line', yAxisIndex: 1, smooth: 0.15, showSymbol: false, data: series.map((s) => s.spread_bp), lineStyle: { color: '#9bb4f0', width: 1.5, type: 'dashed' }, itemStyle: { color: '#9bb4f0' } },
      ],
    }
  }, [series])

  if (!dualOption) return <div className="tv-empty-state">共同交易日样本不足，暂无对照图</div>
  return (
    <div className="tv-depth-pane">
      <ReactECharts opts={{ renderer: 'svg' }} option={dualOption} style={{ height: 230 }} />
    </div>
  )
}
