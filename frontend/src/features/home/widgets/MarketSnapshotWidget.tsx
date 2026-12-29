import { useId } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  fetchResearchMarket,
  type ResearchAssetScope,
  type ResearchMarketInstrument,
  type ResearchMarketSnapshot,
} from '@/api/researchMarket'

const assets = [
  { scope: 'cn_gov_bond', label: '中国国债 10Y', asset: 'cgb' },
  { scope: 'credit_bond', label: '信用利差 10Y', asset: 'credit' },
  { scope: 'cn_treasury_futures', label: '国债期货 T 多空比', asset: 'futures' },
  { scope: 'us_treasury', label: '美国国债 10Y', asset: 'ust' },
] as const

export function useHomeMarket(scope: ResearchAssetScope) {
  // 中国国债整条曲线与 10Y 行情共用一个缓存项。
  const selector = scope === 'cn_gov_bond' ? undefined : scope === 'cn_treasury_futures' ? 'T' : '10Y'
  return useQuery({
    queryKey: ['home', 'market', scope, selector, 30],
    queryFn: () => fetchResearchMarket(scope, selector, 30),
    staleTime: 300_000,
  })
}

function asFinite(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function formatLots(value: number): string {
  return Math.abs(value) >= 10_000 ? (value / 10_000).toFixed(1) + '万' : String(Math.round(value))
}

function secondaryContext(
  asset: (typeof assets)[number]['asset'],
  data: ResearchMarketSnapshot | undefined,
  item: ResearchMarketInstrument | undefined
): string | null {
  if (!data || !item?.latest) return null
  const comps = item.latest.components ?? {}

  if (asset === 'cgb') {
    const ten = asFinite(item.latest.value)
    const twoItem = data.instruments.find((row) => row.selector === '2Y')
    const two =
      twoItem?.latest && twoItem.latest.observed_at === item.latest.observed_at ? asFinite(twoItem.latest.value) : null
    if (ten != null && two != null) {
      const bp = (ten - two) * 100
      return '10Y-2Y ' + (bp > 0 ? '+' : '') + bp.toFixed(1) + 'bp'
    }
    return null
  }

  if (asset === 'credit') {
    const creditYield = asFinite(comps.credit_yield)
    const govYield = asFinite(comps.gov_yield)
    if (creditYield != null && govYield != null) {
      return `信用 ${creditYield.toFixed(2)}% / 国债 ${govYield.toFixed(2)}%`
    }
    return null
  }

  if (asset === 'futures') {
    const comparison = Array.isArray(data.details?.comparison) ? data.details.comparison : []
    const main = comparison.find((entry): entry is Record<string, unknown> =>
      Boolean(entry && typeof entry === 'object' && (entry as Record<string, unknown>).variety === 'T')
    )
    const longTotal = asFinite(main?.long_total)
    const shortTotal = asFinite(main?.short_total)
    if (longTotal != null && shortTotal != null) {
      return `多 ${formatLots(longTotal)} / 空 ${formatLots(shortTotal)}`
    }
    return null
  }

  const spreadBp = asFinite(comps.cn_us_spread_bp)
  if (spreadBp != null) {
    return '中美利差 ' + (spreadBp > 0 ? '+' : '') + spreadBp.toFixed(1) + 'bp'
  }
  return null
}

function Sparkline({ series }: { series: ResearchMarketInstrument['series'] }) {
  const id = useId()
  const values = series.map((p) => p.value).filter((n): n is number => n != null && Number.isFinite(n))
  if (values.length < 2) return null
  const low = Math.min(...values)
  const range = Math.max(...values) - low
  const segments: { points: string[]; start: number; end: number }[] = []
  series.forEach(({ value }, index) => {
    if (value == null || !Number.isFinite(value)) return
    const x = (100 * index) / (series.length - 1)
    const y = range ? 34 - (30 * (value - low)) / range : 19
    if (!index || !Number.isFinite(series[index - 1].value)) segments.push({ points: [], start: x, end: x })
    const segment = segments[segments.length - 1]
    segment.points.push(x + ',' + y)
    segment.end = x
  })
  return (
    <svg className="quote-spark" aria-hidden="true" viewBox="0 0 100 40" preserveAspectRatio="none">
      <defs>
        <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
          <stop stopColor="currentColor" stopOpacity=".25" />
          <stop offset="1" stopColor="currentColor" stopOpacity="0" />
        </linearGradient>
      </defs>
      {segments.map(({ points, start, end }) => (
        <g key={start}>
          <polygon fill={'url(#' + id + ')'} points={points.join(' ') + ' ' + end + ',40 ' + start + ',40'} />
          <polyline
            points={points.join(' ')}
            stroke="currentColor"
            fill="none"
            strokeWidth="1.6"
            vectorEffect="non-scaling-stroke"
          />
        </g>
      ))}
    </svg>
  )
}

function Quote({ scope, label, asset }: (typeof assets)[number]) {
  const query = useHomeMarket(scope)
  const ratio = asset === 'futures'
  const item = query.data?.instruments.find((instrument) => instrument.selector === (ratio ? 'T' : '10Y'))
  const value = item?.latest?.value
  const change = item?.change_value
  const quality = query.data?.quality
  const failed = query.isError || quality?.status === 'error'
  const warning = quality?.status === 'stale' ? '滞后' : quality?.status === 'partial' ? '部分覆盖' : ''
  const unit = ratio ? '' : asset === 'credit' ? 'bp' : '%'
  const delta =
    change == null ? '暂无前值' : (change > 0 ? '+' : '') + change.toFixed(ratio ? 4 : 1) + (ratio ? '' : 'bp')
  const contextNote = secondaryContext(asset, query.data, item)
  const observedDate = item?.latest?.observed_at?.slice(0, 10)
  const to = '/info?asset=' + asset + (ratio ? '&variety=T' : '&tenor=10Y')
  return (
    <div className="overview-quote" data-asset={asset} data-move={change ? (change > 0 ? 'up' : 'down') : 'flat'}>
      <Link to={to}>
        <div className="overview-quote-head">
          <span>{label}</span>
          {contextNote && (
            <span className="overview-quote-sub" title={contextNote}>
              {contextNote}
            </span>
          )}
        </div>
        <div className="overview-quote-main">
          <strong>{query.isPending ? '…' : value == null ? '—' : value.toFixed(unit === 'bp' ? 1 : 3) + unit}</strong>
          {item && <Sparkline series={item.series} />}
        </div>
        <footer>
          <em>{failed ? '读取失败' : value != null ? delta : query.isPending ? '读取中…' : '暂无数据'}</em>
          {warning && <small title={quality?.warnings.join('；')}>{warning}</small>}
          {observedDate && <time>{observedDate}</time>}
        </footer>
      </Link>
      {failed && (
        <button type="button" aria-label={'重试' + label} onClick={() => void query.refetch()}>
          重试
        </button>
      )}
    </div>
  )
}

export function MarketSnapshotWidget() {
  return (
    <section className="home-widget-card overview-quotes" aria-label="多资产看板">
      {assets.map((asset) => (
        <Quote key={asset.scope} {...asset} />
      ))}
    </section>
  )
}
