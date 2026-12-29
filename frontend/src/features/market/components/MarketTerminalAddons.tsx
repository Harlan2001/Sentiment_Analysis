import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import ReactECharts from '@/components/ECharts'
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

const QUALITY_VERDICT: Record<string, string> = {
  effective: '显著优于多数类基准，该周期的方向判断具备参考价值。',
  noise: '与多数类基准无显著差异，方向判断未提供额外信息。',
  risk: '显著弱于多数类基准，方向判断目前不建议直接采信。',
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
          const bpTone = item.changeBp === null || item.changeBp === 0 ? 'flat' : item.changeBp > 0 ? 'up' : 'down'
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
    const ytdIdx = latestYear ? validDates.findIndex((d) => d.startsWith(latestYear)) : -1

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

/* ── 3. 预测历史复盘（来自 /forecast 诊断：校准度走势 + 置信度分档 + 日历历史） ─── */

const CALIB_CHART_OPTS = { renderer: 'svg' as const }
const CALIB_CHART_STYLE = { height: 176 }

export function ForecastReviewPane({
  diagnosis,
  history,
  isLoading,
  onOpenForecastDate,
  onOpenForecastCalendar,
}: {
  diagnosis?: ForecastDiagnosisResponse
  history?: ForecastHistoryItem[]
  isLoading: boolean
  onOpenForecastDate?: (date: string) => void
  onOpenForecastCalendar?: () => void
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

  const quality = active ? (QUALITY_LABELS[active.quality] ?? QUALITY_LABELS.noise) : null
  const calibrationPoints = active?.calibration ?? []
  const confidenceRows = (active?.confidence_buckets ?? []).filter((b) => b.sufficient)

  const calibrationOption =
    calibrationPoints.length > 0
      ? {
          animation: false,
          backgroundColor: 'transparent',
          tooltip: {
            trigger: 'axis',
            confine: true,
            backgroundColor: 'var(--bg-elevated)',
            borderColor: 'var(--border-strong)',
            textStyle: { color: 'var(--text-primary)', fontSize: 12, fontFamily: 'ui-monospace, Consolas, monospace' },
            formatter: (
              params: Array<{
                axisValue?: string
                dataIndex?: number
                marker?: string
                seriesName?: string
                value?: number
              }>
            ) =>
              [
                `${params[0]?.axisValue ?? ''} · 样本 ${calibrationPoints[params[0]?.dataIndex ?? 0]?.sample_size ?? '—'}`,
                ...params.map(
                  (p) => `${p.marker ?? ''}${p.seriesName ?? ''} ${(Number(p.value ?? 0) * 100).toFixed(1)}%`
                ),
              ].join('<br/>'),
          },
          legend: {
            top: 0,
            right: 4,
            icon: 'roundRect',
            itemWidth: 10,
            itemHeight: 6,
            textStyle: { color: 'var(--text-secondary)', fontSize: 12 },
          },
          grid: { left: 42, right: 14, top: 26, bottom: 22 },
          xAxis: {
            type: 'category',
            boundaryGap: false,
            data: calibrationPoints.map((p) => p.month),
            axisLabel: { color: 'var(--text-muted)', fontSize: 12 },
            axisLine: { lineStyle: { color: 'var(--border-default)' } },
          },
          yAxis: {
            type: 'value',
            min: 0,
            max: 1,
            axisLabel: { color: 'var(--text-muted)', fontSize: 12, formatter: (v: number) => `${Math.round(v * 100)}%` },
            splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
          },
          series: [
            {
              name: '预测看涨占比',
              type: 'line',
              smooth: true,
              showSymbol: true,
              symbolSize: 4,
              data: calibrationPoints.map((p) => p.predicted_up_share),
              lineStyle: { color: 'var(--sem-up)', width: 1.8 },
              itemStyle: { color: 'var(--sem-up)' },
            },
            {
              name: '实际上涨占比',
              type: 'line',
              smooth: true,
              showSymbol: true,
              symbolSize: 4,
              data: calibrationPoints.map((p) => p.actual_up_share),
              lineStyle: { color: 'var(--sem-down)', width: 1.8 },
              itemStyle: { color: 'var(--sem-down)' },
            },
          ],
        }
      : null

  const hasBiasWarning =
    active &&
    (active.horizon === '周' || active.horizon === '月') &&
    active.predicted_up_share !== null &&
    active.predicted_up_share >= 0.85

  return (
    <div className="tv-forecast-review">
      <div className="tv-forecast-review-head">
        <div className="tv-mini-tabs">
          {(['日', '周', '月'] as const).map((key) => (
            <button key={key} type="button" className={horizon === key ? 'active' : ''} onClick={() => setHorizon(key)}>
              {key}度
            </button>
          ))}
        </div>
        {quality && <span className={`tv-review-badge tone-${quality.tone}`}>诊断：{quality.label}</span>}
        {active?.confidence_interval && (
          <span className="tv-review-ci">
            95% CI {(active.confidence_interval[0] * 100).toFixed(1)}%–
            {(active.confidence_interval[1] * 100).toFixed(1)}%
          </span>
        )}
        <div style={{ marginLeft: 'auto', display: 'inline-flex', gap: 10, alignItems: 'center' }}>
          {onOpenForecastCalendar && (
            <button type="button" className="tv-inline-action-btn" onClick={onOpenForecastCalendar}>
              历史预测日历
            </button>
          )}
          <Link to="/forecast" className="tv-review-link">
            完整预测页 ↗
          </Link>
        </div>
      </div>

      {active && (
        <>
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
              <strong>
                {active.sample_size} 次 · T+{active.holding_days}
              </strong>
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

          <div className="tv-review-bars-card">
            <div className="tv-review-bars">
              <div className="tv-review-bar-row">
                <span>模型命中</span>
                <div className="tv-review-bar-track">
                  <i
                    className="is-model"
                    style={{ width: `${Math.min(100, Math.max(0, (active.hit_rate ?? 0) * 100))}%` }}
                  />
                </div>
                <b>{active.hit_rate !== null ? `${(active.hit_rate * 100).toFixed(1)}%` : '—'}</b>
              </div>
              <div className="tv-review-bar-row">
                <span>多数基准</span>
                <div className="tv-review-bar-track">
                  <i
                    className="is-bench"
                    style={{ width: `${Math.min(100, Math.max(0, (active.majority_base ?? 0) * 100))}%` }}
                  />
                </div>
                <b>{active.majority_base !== null ? `${(active.majority_base * 100).toFixed(1)}%` : '—'}</b>
              </div>
            </div>
            <div className="tv-review-verdict">{QUALITY_VERDICT[active.quality] ?? QUALITY_VERDICT.noise}</div>
          </div>
        </>
      )}

      {hasBiasWarning && active && (
        <div className="tv-review-warn">
          偏置提示：{active.horizon}度 {(active.predicted_up_share! * 100).toFixed(0)}% 的预测看涨，而实际仅{' '}
          {active.actual_up_share !== null ? `${(active.actual_up_share * 100).toFixed(1)}%` : '—'}{' '}
          上涨，存在明显系统性方向偏置。
        </div>
      )}

      {active && (
        <div className="tv-forecast-diag-grid">
          <div className="tv-forecast-diag-box">
            <div className="tv-forecast-diag-head">
              <strong>校准度月度走势（{active.horizon}度）</strong>
              <small>预测看涨占比 vs 实际上涨占比</small>
            </div>
            {calibrationOption ? (
              <ReactECharts
                opts={CALIB_CHART_OPTS}
                option={calibrationOption}
                notMerge={true}
                style={CALIB_CHART_STYLE}
              />
            ) : (
              <p className="tv-method-copy">该周期暂无足够的月度样本绘制校准曲线。</p>
            )}
          </div>

          <div className="tv-forecast-diag-box">
            <div className="tv-forecast-diag-head">
              <strong>置信度分档命中率</strong>
              <small>仅展示样本 ≥ 20 的分档</small>
            </div>
            {confidenceRows.length === 0 ? (
              <p className="tv-method-copy">该周期各置信度分档样本均不足 20，暂不展示分档统计。</p>
            ) : (
              <div className="tv-table-wrap">
                <table className="tv-table">
                  <thead>
                    <tr>
                      <th>置信度区间</th>
                      <th>样本</th>
                      <th>命中率</th>
                      <th>多数类基准</th>
                      <th>平均误差</th>
                    </tr>
                  </thead>
                  <tbody>
                    {confidenceRows.map((row) => (
                      <tr key={`${active.horizon}-${row.label}`}>
                        <td>
                          <b>{row.label}</b>
                        </td>
                        <td>{row.sample_size}</td>
                        <td>{row.hit_rate !== null ? `${(row.hit_rate * 100).toFixed(1)}%` : '—'}</td>
                        <td>{row.majority_base !== null ? `${(row.majority_base * 100).toFixed(1)}%` : '—'}</td>
                        <td>{row.avg_abs_error_bp !== null ? `${row.avg_abs_error_bp.toFixed(2)}bp` : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {recentHistory.length > 0 && (
        <div className="tv-forecast-tape">
          <span className="tv-forecast-tape-label">近期日度方向（点击原位回看当日报告）</span>
          <div className="tv-forecast-tape-items">
            {recentHistory.map((item) =>
              onOpenForecastDate ? (
                <button
                  key={item.date}
                  type="button"
                  onClick={() => onOpenForecastDate(item.date)}
                  className={`tv-forecast-pill tone-${item.dir}`}
                  title={`原位查看 ${item.date} 预测报告 (${item.dir === 'up' ? '看涨' : '看跌'} ${item.probText})`}
                >
                  <span>{item.date.slice(5)}</span>
                  <b>{item.dir === 'up' ? '↑' : '↓'}</b>
                </button>
              ) : (
                <Link
                  key={item.date}
                  to={`/forecast?date=${item.date}`}
                  className={`tv-forecast-pill tone-${item.dir}`}
                  title={`${item.date} ${item.dir === 'up' ? '看涨' : '看跌'} ${item.probText}`}
                >
                  <span>{item.date.slice(5)}</span>
                  <b>{item.dir === 'up' ? '↑' : '↓'}</b>
                </Link>
              )
            )}
          </div>
        </div>
      )}

      {diagnosis && (
        <p className="tv-review-footnote">
          共 {diagnosis.report_count} 份报告 · 口径 {diagnosis.period} 国债收益率 · 按交易日对齐 ·
          对照基准为多数类基准（事后猜多数方向），非 50%
          {diagnosis.generated_at ? ` · 更新于 ${diagnosis.generated_at}` : ''}
        </p>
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
              久期{' '}
              {metrics?.weighted_duration !== null && metrics?.weighted_duration !== undefined
                ? `${metrics.weighted_duration.toFixed(2)}Y`
                : '—'}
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
                <span>
                  {p.holdings_count} 笔持仓 · 仓位 {(p.invested_weight ?? 0).toFixed(0)}%
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
