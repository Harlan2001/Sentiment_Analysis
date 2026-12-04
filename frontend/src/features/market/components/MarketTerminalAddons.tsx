import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Skeleton } from '@/components/ui'
import type { PortfolioDetail, PortfolioSummary } from '@/api/portfolio'
import type {
  ForecastDiagnosisResponse,
  ForecastHistoryItem,
  ForecastHorizonDiagnosis,
  MarketPanelResponse,
} from '@/types'
import type { SingleAssetScope } from './MarketAssetResearchView'

const CGB_TICKER_TERMS = ['1Y', '3Y', '5Y', '7Y', '10Y', '30Y'] as const

const QUALITY_LABELS: Record<string, { label: string; tone: 'up' | 'flat' | 'down' }> = {
  effective: { label: '有效', tone: 'up' },
  noise: { label: '噪音', tone: 'flat' },
  risk: { label: '风险', tone: 'down' },
}

const ASSET_SCOPE_MAP: Record<SingleAssetScope, string> = {
  cgb: 'china_government_bond',
  credit: 'credit_bond',
  futures: 'china_government_bond_futures',
  ust: 'us_treasury',
}

const ASSET_CATEGORY_KEYWORDS: Record<SingleAssetScope, string[]> = {
  cgb: ['国债', '利率', '政金', '国开', '农发', '口行'],
  credit: ['信用', '城投', '公司债', '企业债', '中票', '短融', '金融债', '二永'],
  futures: ['期货', 'TS', 'TF', 'T主力', 'TL'],
  ust: ['美债', '美元', '海外', 'US'],
}

/* ── 1. 利率全期限快切条 + 期限利差 ─────────────────────────────────── */

export function CgbCurveTickerStrip({
  yields,
  activeTenor,
  onSelectTenor,
}: {
  yields: MarketPanelResponse['yields'] | undefined
  activeTenor: string
  onSelectTenor: (term: string) => void
}) {
  if (!yields) return null

  const items = CGB_TICKER_TERMS.map((term) => {
    const row = yields.items.find((r) => r.period === term)
    return {
      term,
      latest: row ? row.value : null,
      changeBp: row ? row.diff_bp : null,
    }
  }).filter((item) => item.latest !== null)

  if (items.length === 0) return null

  const y10 = yields.items.find((r) => r.period === '10Y')?.value ?? null
  const y1 = yields.items.find((r) => r.period === '1Y')?.value ?? null
  const spread10y1yBp = y10 !== null && y1 !== null ? (y10 - y1) * 100 : null
  const spread10y2yBp = yields.spread_10y2y ? yields.spread_10y2y.value * 100 : null

  return (
    <div className="tv-curve-ticker" role="toolbar" aria-label="国债全期限快切">
      <div className="tv-curve-ticker-items">
        {items.map((item) => {
          const isActive = item.term === activeTenor
          const bpTone =
            item.changeBp === null || item.changeBp === 0
              ? 'flat'
              : item.changeBp > 0
                ? 'up'
                : 'down'
          return (
            <button
              key={item.term}
              type="button"
              className={'tv-curve-chip' + (isActive ? ' active' : '')}
              onClick={() => onSelectTenor(item.term)}
              title={`切换主图至 ${item.term} 国债收益率`}
            >
              <span className="tv-curve-chip-term">{item.term}</span>
              <strong>{item.latest!.toFixed(3)}%</strong>
              {item.changeBp !== null && (
                <em className={`tone-${bpTone}`}>
                  {item.changeBp > 0 ? '+' : ''}
                  {item.changeBp.toFixed(1)}bp
                </em>
              )}
            </button>
          )
        })}
      </div>
      <div className="tv-curve-ticker-spreads">
        {spread10y2yBp !== null && (
          <span className="tv-spread-badge" title="10Y-2Y 国债期限利差">
            10Y-2Y <b>{spread10y2yBp.toFixed(1)}bp</b>
          </span>
        )}
        {spread10y1yBp !== null && (
          <span className="tv-spread-badge" title="10Y-1Y 国债期限利差">
            10Y-1Y <b>{spread10y1yBp.toFixed(1)}bp</b>
          </span>
        )}
      </div>
    </div>
  )
}

/* ── 2. 多周期涨跌条（1D / 1W / 1M / 3M / YTD） ────────────────────── */

export function MarketHorizonStrip({
  dates,
  values,
  unit,
  label,
}: {
  dates: string[]
  values: Array<number | null>
  unit: string
  label: string
}) {
  const horizons = useMemo(() => {
    const validDates: string[] = []
    const validValues: number[] = []
    const len = Math.min(dates.length, values.length)
    for (let i = 0; i < len; i += 1) {
      const v = values[i]
      if (v !== null && Number.isFinite(v)) {
        validDates.push(dates[i])
        validValues.push(v)
      }
    }
    const n = validValues.length
    if (n < 2) return []

    const latestVal = validValues[n - 1]
    const latestDate = validDates[n - 1] || ''
    const latestYear = latestDate.slice(0, 4)

    // Find first observation of the latest year for YTD
    const ytdIdx = latestYear
      ? validDates.findIndex((d) => d.startsWith(latestYear))
      : -1

    const defs: Array<{ key: string; idx: number }> = [
      { key: '1D', idx: n - 2 },
      { key: '1W', idx: n - 6 },
      { key: '1M', idx: n - 21 },
      { key: '3M', idx: n - 61 },
      { key: 'YTD', idx: ytdIdx >= 0 && ytdIdx < n - 1 ? ytdIdx : -1 },
    ]

    const isPct = unit === '%'
    const outUnit = isPct ? 'bp' : unit
    const scale = isPct ? 100 : 1
    const digits = outUnit === 'bp' ? 1 : 3

    return defs.map((def) => {
      if (def.idx < 0 || def.idx >= n - 1) {
        return { key: def.key, text: '—', tone: 'flat' as const, range: '' }
      }
      const delta = (latestVal - validValues[def.idx]) * scale
      const sign = delta > 0 ? '+' : ''
      const tone = delta === 0 ? ('flat' as const) : delta > 0 ? ('up' as const) : ('down' as const)
      return {
        key: def.key,
        text: `${sign}${delta.toFixed(digits)}${outUnit}`,
        tone,
        range: `${validDates[def.idx]} → ${latestDate}`,
      }
    })
  }, [dates, values, unit])

  if (horizons.length === 0) return null

  return (
    <div className="tv-horizon-strip" aria-label={`${label} 多周期变动`}>
      <span className="tv-horizon-label">区间变动</span>
      <div className="tv-horizon-items">
        {horizons.map((h) => (
          <span key={h.key} className="tv-horizon-cell" title={h.range || '有效观测不足'}>
            <em>{h.key}</em>
            <strong className={`tone-${h.tone}`}>{h.text}</strong>
          </span>
        ))}
      </div>
    </div>
  )
}

/* ── 3. 预测历史复盘（来自 /forecast 诊断 & 日历历史） ─────────────── */

export function ForecastReviewPane({
  diagnosis,
  history,
  isLoading,
}: {
  diagnosis?: ForecastDiagnosisResponse
  history?: ForecastHistoryItem[]
  isLoading: boolean
}) {
  const [horizon, setHorizon] = useState<'日' | '周' | '月'>('日')

  if (isLoading) return <Skeleton height="150px" variant="rectangular" />

  const horizons = (['日', '周', '月'] as const)
    .map((key) => diagnosis?.horizons.find((item) => item.horizon === key))
    .filter((item): item is ForecastHorizonDiagnosis => Boolean(item && item.sample_size > 0))

  const active = horizons.find((item) => item.horizon === horizon) ?? horizons[0]

  const recentHistory = (history ?? []).slice(0, 14).map((item) => {
    const day = item.reports?.full_report?.预测结果?.日 || item.reports?.day
    const upProb = day?.上涨概率 ?? 0
    const downProb = day?.下跌概率 ?? 0
    const dir = upProb >= downProb ? 'up' : 'down'
    const prob = Math.max(upProb, downProb)
    return {
      date: item.date,
      dir,
      probText: prob > 0 ? `${(prob <= 1 ? prob * 100 : prob).toFixed(0)}%` : '',
    }
  })

  if (!active && recentHistory.length === 0) {
    return <div className="tv-empty-state">暂无可复盘的历史预测数据</div>
  }

  const quality = active ? QUALITY_LABELS[active.quality] ?? QUALITY_LABELS.noise : null

  return (
    <div className="tv-forecast-review">
      <div className="tv-forecast-review-head">
        <div className="tv-mini-tabs">
          {(['日', '周', '月'] as const).map((key) => (
            <button
              key={key}
              type="button"
              className={horizon === key ? 'active' : ''}
              onClick={() => setHorizon(key)}
            >
              {key}度
            </button>
          ))}
        </div>
        {quality && (
          <span className={`tv-review-badge tone-${quality.tone}`}>
            诊断：{quality.label}
          </span>
        )}
        <Link to="/forecast" className="tv-review-link">
          完整诊断 ↗
        </Link>
      </div>

      {active && (
        <div className="tv-forecast-review-grid">
          <div className="tv-review-stat">
            <span>方向命中率</span>
            <strong>{active.hit_rate !== null ? `${(active.hit_rate * 100).toFixed(1)}%` : '—'}</strong>
          </div>
          <div className="tv-review-stat">
            <span>多数类基准</span>
            <strong>{active.majority_base !== null ? `${(active.majority_base * 100).toFixed(1)}%` : '—'}</strong>
          </div>
          <div className="tv-review-stat">
            <span>较基准超额</span>
            <strong className={active.delta !== null && active.delta >= 0 ? 'tone-up' : 'tone-down'}>
              {active.delta !== null ? `${active.delta >= 0 ? '+' : ''}${(active.delta * 100).toFixed(1)}pt` : '—'}
            </strong>
          </div>
          <div className="tv-review-stat">
            <span>平均绝对误差</span>
            <strong>{active.avg_abs_error_bp !== null ? `${active.avg_abs_error_bp.toFixed(2)}bp` : '—'}</strong>
          </div>
          <div className="tv-review-stat">
            <span>评估样本</span>
            <strong>{active.sample_size} 次 · T+{active.holding_days}</strong>
          </div>
          <div className="tv-review-stat">
            <span>看涨占比 / 实际</span>
            <strong>
              {active.predicted_up_share !== null ? `${(active.predicted_up_share * 100).toFixed(0)}%` : '—'}
              {' / '}
              {active.actual_up_share !== null ? `${(active.actual_up_share * 100).toFixed(0)}%` : '—'}
            </strong>
          </div>
        </div>
      )}

      {recentHistory.length > 0 && (
        <div className="tv-forecast-tape">
          <span className="tv-forecast-tape-label">近期日度方向</span>
          <div className="tv-forecast-tape-items">
            {recentHistory.map((item) => (
              <Link
                key={item.date}
                to={`/forecast?date=${item.date}`}
                className={`tv-forecast-pill tone-${item.dir}`}
                title={`${item.date} ${item.dir === 'up' ? '看涨' : '看跌'} ${item.probText}`}
              >
                <span>{item.date.slice(5)}</span>
                <b>{item.dir === 'up' ? '↑' : '↓'}</b>
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

/* ── 4. 组合持仓关联高亮（当前看板资产在我的组合中的敞口） ─────────── */

export function PortfolioExposureCard({
  asset,
  assetLabel,
  portfolios,
  primaryDetail,
  isLoading,
}: {
  asset: SingleAssetScope
  assetLabel: string
  portfolios: PortfolioSummary[]
  primaryDetail?: PortfolioDetail
  isLoading: boolean
}) {
  if (isLoading) return <Skeleton height="72px" variant="rectangular" />
  if (portfolios.length === 0) {
    return <p className="tv-method-copy">暂无研究组合；可在组合管理页新建持仓组合。</p>
  }

  const targetScope = ASSET_SCOPE_MAP[asset]
  const keywords = ASSET_CATEGORY_KEYWORDS[asset]
  const holdings = primaryDetail?.holdings ?? []
  const matched = holdings.filter((h) => {
    if (h.asset_scope && h.asset_scope === targetScope) return true
    const cat = `${h.asset_category || ''} ${h.bond_name || ''}`
    return keywords.some((kw) => cat.includes(kw))
  })
  const matchedWeight = matched.reduce((sum, h) => sum + (h.weight_pct ?? 0), 0)
  const metrics = primaryDetail?.metrics

  return (
    <div className="tv-portfolio-exposure">
      {primaryDetail ? (
        <div className="tv-exposure-summary">
          <div className="tv-exposure-top">
            <Link to={`/portfolio/${primaryDetail.id}`} className="tv-exposure-name">
              {primaryDetail.name}
            </Link>
            <span className="tv-exposure-meta">
              久期 {metrics?.weighted_duration !== null && metrics?.weighted_duration !== undefined ? `${metrics.weighted_duration.toFixed(2)}Y` : '—'}
              {' · '}仓位 {(primaryDetail.invested_weight ?? 0).toFixed(0)}%
            </span>
          </div>
          <div className="tv-exposure-match-row">
            <span>{assetLabel}相关持仓</span>
            <strong>
              {matched.length} 笔{matchedWeight > 0 ? ` · ${matchedWeight.toFixed(1)}%` : ''}
            </strong>
          </div>
          {matched.length > 0 && (
            <ul className="tv-exposure-holdings">
              {matched.slice(0, 4).map((h) => (
                <li key={String(h.id)}>
                  <span title={h.bond_name}>{h.bond_name || h.bond_code}</span>
                  <em>
                    {h.weight_pct !== null ? `${h.weight_pct.toFixed(1)}%` : '—'}
                    {h.duration_years !== null ? ` · ${h.duration_years.toFixed(1)}Y` : ''}
                  </em>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : (
        <ul className="tv-link-list">
          {portfolios.slice(0, 3).map((p) => (
            <li key={String(p.id)}>
              <Link to={`/portfolio?id=${p.id}`}>
                <strong>{p.name}</strong>
                <span>
                  {p.holdings_count} 只持仓
                  {p.target_duration != null ? ` · 目标久期 ${p.target_duration}Y` : ''}
                  {p.invested_weight != null ? ` · 已配 ${p.invested_weight.toFixed(0)}%` : ''}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}

      {primaryDetail && portfolios.length > 1 && (
        <ul className="tv-link-list">
          {portfolios.slice(1, 4).map((p) => (
            <li key={String(p.id)}>
              <Link to={`/portfolio/${p.id}`}>
                <strong>{p.name}</strong>
                <span>{p.holdings_count} 笔持仓 · 仓位 {(p.invested_weight ?? 0).toFixed(0)}%</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
