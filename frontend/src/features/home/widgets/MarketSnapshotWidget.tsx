import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { fetchCreditSpreadOverview } from '@/api/creditSpread'
import { fetchFuturesOverview, fetchFuturesTrend } from '@/api/futures'
import { fetchTreasurySpread } from '@/api/treasury'
import { useMarketPanel } from '@/features/market/hooks/useMarketPanel'

function signed(value: number | null, unit: string, digits = 1) {
  if (value === null || !Number.isFinite(value)) return '暂无前值'
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}${unit}`
}

function SnapshotTile({ label, coverage, value, delta, date, loading, error, onOpen, onRetry }: {
  label: string
  coverage: string
  value: string
  delta: string
  date: string | null
  loading: boolean
  error: boolean
  onOpen: () => void
  onRetry: () => void
}) {
  return (
    <article className="home-snapshot-tile">
      <button type="button" className="home-snapshot-open" onClick={onOpen} aria-label={`查看${label}详情`}>
        <span>{label}</span>
        {loading ? <strong className="home-snapshot-placeholder">读取中…</strong> : <>
          <strong>{error ? '暂不可用' : value}</strong>
          {!error && <em>{delta}</em>}
        </>}
        <small>{coverage}</small>
        <time>{date ? `数据截至 ${date}` : '暂无有效数据日期'}</time>
      </button>
      {error && <button type="button" className="home-snapshot-retry" onClick={onRetry}>重试</button>}
    </article>
  )
}

export function MarketSnapshotWidget() {
  const navigate = useNavigate()
  const cgb = useMarketPanel()
  const credit = useQuery({
    queryKey: ['home-market', 'credit', '10Y'],
    queryFn: () => fetchCreditSpreadOverview('10Y'),
    staleTime: 5 * 60 * 1000,
  })
  const futures = useQuery({
    queryKey: ['home-market', 'futures'],
    queryFn: fetchFuturesOverview,
    staleTime: 5 * 60 * 1000,
  })
  const futuresTrend = useQuery({
    queryKey: ['home-market', 'futures-trend', 'T'],
    queryFn: () => fetchFuturesTrend('T', 60),
    staleTime: 5 * 60 * 1000,
  })
  const ust = useQuery({
    queryKey: ['home-market', 'ust', '10Y'],
    queryFn: () => fetchTreasurySpread('10Y'),
    staleTime: 5 * 60 * 1000,
  })

  const cgb10y = cgb.data?.yields.items.find((item) => item.period === '10Y')
  const creditSeries = credit.data?.series ?? []
  const creditPrevious = creditSeries.at(-2)
  const creditDelta = credit.data?.latest && creditPrevious
    ? credit.data.latest.spread_bp - creditPrevious.spread_bp
    : null
  const futureSeries = (futuresTrend.data?.series ?? []).filter((item) => item.ratio !== null)
  const futureLatest = futureSeries.at(-1)
  const futurePrevious = futureSeries.at(-2)
  const futureDelta = futureLatest?.ratio != null && futurePrevious?.ratio != null
    ? futureLatest.ratio - futurePrevious.ratio
    : null
  const futureValue = futures.data?.comparison.find((item) => item.variety === 'T')?.ratio ?? futureLatest?.ratio
  const ustSeries = ust.data?.series ?? []
  const ustPrevious = ustSeries.at(-2)
  const ustDelta = ust.data?.latest && ustPrevious ? (ust.data.latest.us - ustPrevious.us) * 100 : null

  return (
    <div className="home-market-widget">
      <div className="home-snapshot-grid">
        <SnapshotTile
          label="中国 10Y 国债" coverage="收益率 · 中国国债口径"
          value={cgb10y ? `${cgb10y.value.toFixed(3)}%` : '—'}
          delta={signed(cgb10y?.diff_bp ?? null, 'bp')}
          date={cgb10y?.latest_trade_date ?? null}
          loading={cgb.isLoading} error={cgb.isError}
          onOpen={() => navigate('/info?asset=cgb')} onRetry={() => cgb.refetch()}
        />
        <SnapshotTile
          label="10Y 整体信用利差" coverage="整体曲线 · 非单券/评级"
          value={credit.data?.latest ? `${credit.data.latest.spread_bp.toFixed(1)}bp` : '—'}
          delta={signed(creditDelta, 'bp')} date={credit.data?.latest?.date ?? null}
          loading={credit.isLoading} error={credit.isError}
          onOpen={() => navigate('/info?asset=credit')} onRetry={() => credit.refetch()}
        />
        <SnapshotTile
          label="T 会员多空比" coverage="会员持仓结构 · 非期货价格"
          value={futureValue != null ? futureValue.toFixed(3) : '—'}
          delta={signed(futureDelta, '', 3)}
          date={futures.data?.trade_date ?? futureLatest?.date ?? null}
          loading={futures.isLoading || futuresTrend.isLoading} error={futures.isError || futuresTrend.isError}
          onOpen={() => navigate('/info?asset=futures')} onRetry={() => { void futures.refetch(); void futuresTrend.refetch() }}
        />
        <SnapshotTile
          label="美国 10Y 国债" coverage="美债收益率 · 非持有回报"
          value={ust.data?.latest ? `${ust.data.latest.us.toFixed(3)}%` : '—'}
          delta={signed(ustDelta, 'bp')} date={ust.data?.latest?.date ?? null}
          loading={ust.isLoading} error={ust.isError}
          onOpen={() => navigate('/info?asset=ust')} onRetry={() => ust.refetch()}
        />
      </div>
      <p className="home-widget-method">各资产指标口径不同，不合成多空总分；收益率上行与债券价格下行通常方向相反。</p>
    </div>
  )
}
