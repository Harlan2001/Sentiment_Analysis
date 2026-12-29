import { type MouseEvent, useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import ReactECharts from '@/components/ECharts'
import {
  fetchForecastCapabilities,
  fetchMacroData,
  fetchMacroIndicators,
  fetchResearchFactors,
  type FactorDefinition,
} from '@/api/market'
import { addWatchlistItem, getWatchlistItems, type WatchlistObjectType } from '@/api/watchlist'
import { Skeleton } from '@/components/ui'
import type { ForecastCapabilityTarget } from '@/types'
import type { SingleAssetScope } from './MarketAssetResearchView'

/* ── 共用：终端内轻量化一键关注按钮（复用同一 watchlist 缓存，避免 N+1 请求） ── */

export function TerminalWatchlistBtn({
  objectType,
  objectId,
  title,
  sourceUrl,
}: {
  objectType: WatchlistObjectType
  objectId: string
  title: string
  sourceUrl?: string
}) {
  const queryClient = useQueryClient()
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(false)

  const wlQ = useQuery({
    queryKey: ['market-terminal', 'watchlist'],
    queryFn: getWatchlistItems,
    staleTime: 2 * 60 * 1000,
    retry: false,
  })

  const isSaved = (wlQ.data?.items ?? []).some((item) => item.object_type === objectType && item.object_id === objectId)

  const handleFollow = async (event: MouseEvent<HTMLButtonElement>) => {
    event.preventDefault()
    event.stopPropagation()
    if (saving || isSaved) return
    setSaving(true)
    setFailed(false)
    try {
      await addWatchlistItem({
        object_type: objectType,
        object_id: objectId,
        title,
        source_url: sourceUrl,
      })
      await queryClient.invalidateQueries({ queryKey: ['market-terminal', 'watchlist'] })
      window.dispatchEvent(new Event('bondsense-watchlist-changed'))
    } catch {
      setFailed(true)
    } finally {
      setSaving(false)
    }
  }

  if (isSaved) {
    return <span className="tv-wl-badge">已关注</span>
  }
  return (
    <button
      type="button"
      className="tv-inline-action-btn tv-wl-btn"
      onClick={handleFollow}
      disabled={saving}
      title="加入我的关注列表"
    >
      {saving ? '...' : failed ? '重试' : '+ 关注'}
    </button>
  )
}

const ASSET_LABELS: Record<SingleAssetScope, string> = {
  cgb: '中国国债',
  credit: '信用债',
  futures: '国债期货',
  ust: '美债',
}

const CAPABILITY_SCOPE_MAP: Record<SingleAssetScope, ForecastCapabilityTarget['asset_scope']> = {
  cgb: 'cn_gov_bond',
  credit: 'credit_bond',
  futures: 'cn_treasury_futures',
  ust: 'us_treasury',
}

const HORIZON_LABELS: Record<string, string> = {
  '1D': '日度 · 1个有效观察日',
  '5D': '周度 · 5个有效观察日',
  '20D': '月度 · 20个有效观察日',
}

const METRIC_LABELS: Record<string, string> = {
  yield: '收益率方向',
  credit_yield: '整体信用收益率方向',
  futures_price: '具体合约价格方向',
}

const MACRO_DOMAINS: Array<[string, string]> = [
  ['price', '通胀与价格'],
  ['real', '实体景气'],
  ['real_estate', '房地产'],
  ['trade', '进出口'],
  ['fiscal', '财政'],
  ['industry', '产业'],
]

const MACRO_LINE_COLORS = ['var(--chart-2)', 'var(--chart-1)', 'var(--chart-3)', 'var(--chart-4)']

const MACRO_CHART_OPTS = { renderer: 'svg' as const }
const MACRO_CHART_STYLE = { height: 248 }

export type ActivityPeriodKey = '7d' | '30d' | '365d'

function normalizeFactorActivity(raw: FactorDefinition): FactorDefinition {
  const activity30d = Number(raw.activity_30d ?? raw.recent_news_count ?? 0)
  return {
    ...raw,
    activity_7d: Number(raw.activity_7d ?? 0),
    activity_30d: activity30d,
    activity_365d: Number(raw.activity_365d ?? raw.news_count ?? 0),
  }
}

/* ── 1. 右栏：活跃因子多周期排行 Top 10（近7日 / 近30日 / 近1年） ───────── */

export function FactorActivityRankingCard({
  asset,
  pinnedFactorId,
  onPinFactor,
  onOpenFactor,
  onOpenResearchFactor,
}: {
  asset: SingleAssetScope
  pinnedFactorId?: number | null
  onPinFactor?: (id: number, name: string) => void
  onOpenFactor: (id: number) => void
  onOpenResearchFactor: (id: string) => void
}) {
  const [period, setPeriod] = useState<ActivityPeriodKey>('7d')
  const [onlyCurrentAsset, setOnlyCurrentAsset] = useState(true)

  const factorsQ = useQuery({
    queryKey: ['research-factors'],
    queryFn: () => fetchResearchFactors(),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  const ranking = useMemo(() => {
    const raw = (factorsQ.data?.factors ?? []).map(normalizeFactorActivity)
    const filtered = onlyCurrentAsset ? raw.filter((f) => (f.asset_scopes || ['cgb']).includes(asset)) : raw
    const field: Record<ActivityPeriodKey, 'activity_7d' | 'activity_30d' | 'activity_365d'> = {
      '7d': 'activity_7d',
      '30d': 'activity_30d',
      '365d': 'activity_365d',
    }
    const key = field[period]
    return [...filtered]
      .sort((a, b) => Number(b[key] ?? 0) - Number(a[key] ?? 0))
      .slice(0, 10)
      .map((item) => ({
        item,
        count: Number(item[key] ?? 0),
      }))
  }, [factorsQ.data, asset, period, onlyCurrentAsset])

  const maxCount = Math.max(...ranking.map((r) => r.count), 1)

  const openItem = (factor: FactorDefinition) => {
    const idStr = String(factor.id)
    if (idStr.startsWith('r-')) {
      onOpenResearchFactor(idStr)
      return
    }
    const numId = Number(factor.id)
    if (Number.isFinite(numId)) onOpenFactor(numId)
  }

  return (
    <div className="tv-factor-pin-list">
      <div className="tv-subhead">
        <span>活跃因子 Top 10</span>
        <button
          type="button"
          className="tv-clear-link"
          onClick={() => setOnlyCurrentAsset((v) => !v)}
          title="切换当前资产专属视图或全市场因子视图"
        >
          {onlyCurrentAsset ? `${ASSET_LABELS[asset]} · 切全部` : '全部资产 · 仅本资产'}
        </button>
      </div>

      <div className="tv-mini-tabs" style={{ marginBottom: 6 }}>
        {(
          [
            ['7d', '近7日'],
            ['30d', '近30日'],
            ['365d', '近1年'],
          ] as const
        ).map(([key, label]) => (
          <button key={key} type="button" className={period === key ? 'active' : ''} onClick={() => setPeriod(key)}>
            {label}
          </button>
        ))}
      </div>

      {factorsQ.isLoading ? (
        <Skeleton height="120px" variant="rectangular" />
      ) : ranking.length === 0 ? (
        <p className="tv-method-copy">当前筛选条件下暂无活跃研究因子</p>
      ) : (
        <ul className="tv-factor-rows">
          {ranking.map(({ item, count }, idx) => {
            const idStr = String(item.id)
            const isResearch = idStr.startsWith('r-')
            const numId = isResearch ? NaN : Number(item.id)
            const canPin = asset === 'cgb' && !isResearch && Number.isFinite(numId) && Boolean(onPinFactor)
            const pinned = canPin && pinnedFactorId === numId
            const pct = count > 0 ? Math.max(4, Math.round((count / maxCount) * 100)) : 0
            return (
              <li key={`${item.source ?? 'f'}-${idStr}`} className={pinned ? 'is-pinned' : ''}>
                <button
                  type="button"
                  className="tv-factor-pin-btn"
                  onClick={() => {
                    if (canPin && onPinFactor) onPinFactor(numId, item.name)
                    else openItem(item)
                  }}
                  title={canPin ? (pinned ? '点击取消主图打点' : '点击在主图叠加该因子触发点') : '点击查看研究因子详情'}
                >
                  <span className="tv-factor-rank">{idx + 1}</span>
                  <span className="tv-factor-name">{item.name}</span>
                  <span className="tv-factor-bar">
                    <i style={{ width: `${pct}%` }} />
                  </span>
                  <span className="tv-factor-score">{count}</span>
                </button>
                <button
                  type="button"
                  className="tv-factor-detail-btn"
                  onClick={() => openItem(item)}
                  title="查看因子详情"
                >
                  ↗
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

/* ── 2. 底部 Dock：宏观数据 6 领域 + 最多 4 指标双轴对比 ─────────────── */

export function MacroCompareDockPane({ onPinMacroSubPane }: { onPinMacroSubPane?: (code: string) => void }) {
  const [domain, setDomain] = useState<string>('price')
  const [mode, setMode] = useState<'compare' | 'single'>('compare')
  const [selected, setSelected] = useState<string[]>([])

  const indicatorsQ = useQuery({
    queryKey: ['market-terminal', 'macro-indicators'],
    queryFn: fetchMacroIndicators,
    staleTime: 10 * 60 * 1000,
    retry: false,
  })

  const allIndicators = indicatorsQ.data?.indicators ?? []

  // 动态按领域过滤；若后端返回的 domain 字段不匹配预设（例如测试 mock），回退展示全部
  const domainList = useMemo(() => {
    const matched = allIndicators.filter((i) => i.domain === domain)
    if (matched.length > 0) return matched
    return allIndicators
  }, [allIndicators, domain])

  useEffect(() => {
    if (!domainList.length) return
    setSelected((prev) => {
      const stillValid = prev.filter((code) => domainList.some((item) => item.code === code))
      if (mode === 'single') {
        return stillValid.length ? [stillValid[0]] : [domainList[0].code]
      }
      if (stillValid.length > 0) return stillValid.slice(0, 4)
      return domainList.slice(0, 3).map((item) => item.code)
    })
  }, [domain, mode, domainList])

  const macroDataQ = useQuery({
    queryKey: ['market-terminal', 'macro-compare', selected.join(',')],
    queryFn: () => fetchMacroData(selected, '202101', '202612'),
    enabled: selected.length > 0,
    staleTime: 10 * 60 * 1000,
    retry: false,
  })

  const toggleCode = (code: string) => {
    setSelected((prev) => {
      if (mode === 'single') return [code]
      if (prev.includes(code)) {
        return prev.length > 1 ? prev.filter((c) => c !== code) : prev
      }
      return prev.length < 4 ? [...prev, code] : prev
    })
  }

  const chartOption = useMemo(() => {
    const items = macroDataQ.data?.indicators ?? []
    if (items.length === 0) return null

    // 合并所有指标的日期并排序，避免不同指标起止时间不一致导致错位
    const dateSet = new Set<string>()
    for (const item of items) {
      for (const pt of item.data ?? []) {
        if (pt.datestr) dateSet.add(pt.datestr)
      }
    }
    const dates = Array.from(dateSet).sort()

    const series = items.map((item, idx) => {
      const isPercent = item.name.includes('增速') || item.name.includes('(%)') || item.name.includes('%')
      const valMap = new Map<string, number | null>()
      for (const pt of item.data ?? []) {
        valMap.set(pt.datestr, pt.value)
      }
      return {
        name: item.name,
        type: 'line',
        smooth: true,
        showSymbol: false,
        connectNulls: true,
        yAxisIndex: isPercent ? 1 : 0,
        lineStyle: { width: 1.8, color: MACRO_LINE_COLORS[idx % MACRO_LINE_COLORS.length] },
        itemStyle: { color: MACRO_LINE_COLORS[idx % MACRO_LINE_COLORS.length] },
        data: dates.map((d) => valMap.get(d) ?? null),
      }
    })

    const hasLeft = series.some((s) => s.yAxisIndex === 0)
    const hasRight = series.some((s) => s.yAxisIndex === 1)

    return {
      animation: false,
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        confine: true,
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12, fontFamily: 'ui-monospace, Consolas, monospace' },
      },
      legend: {
        top: 2,
        left: 8,
        right: 8,
        type: 'scroll',
        itemWidth: 10,
        itemHeight: 6,
        textStyle: { color: 'var(--text-secondary)', fontSize: 12 },
      },
      grid: { left: hasLeft ? 50 : 20, right: hasRight ? 54 : 20, top: 34, bottom: 26 },
      xAxis: {
        type: 'category',
        data: dates,
        axisLabel: { color: 'var(--text-muted)', fontSize: 12, hideOverlap: true },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      yAxis: [
        {
          type: 'value',
          show: hasLeft,
          scale: true,
          splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
          axisLabel: { color: 'var(--text-muted)', fontSize: 12 },
        },
        {
          type: 'value',
          show: hasRight,
          position: 'right',
          scale: true,
          splitLine: { show: !hasLeft, lineStyle: { color: 'var(--bg-elevated)' } },
          axisLabel: { color: 'var(--text-muted)', fontSize: 12, formatter: '{value}%' },
        },
      ],
      series,
    }
  }, [macroDataQ.data])

  return (
    <div className="tv-macro-compare-pane">
      <div className="tv-macro-compare-main">
        <div className="tv-macro-compare-head">
          <div>
            <strong>{mode === 'compare' ? '多宏观指标双轴对比' : '单宏观指标走势'}</strong>
            <small>
              已选 {selected.length} / {mode === 'compare' ? 4 : 1} 项（绝对值左轴 · 增速%右轴）
            </small>
          </div>
          <div className="tv-mini-tabs">
            <button type="button" className={mode === 'compare' ? 'active' : ''} onClick={() => setMode('compare')}>
              多指标对比
            </button>
            <button type="button" className={mode === 'single' ? 'active' : ''} onClick={() => setMode('single')}>
              单指标
            </button>
          </div>
        </div>

        {macroDataQ.isLoading ? (
          <Skeleton height="248px" variant="rectangular" />
        ) : !chartOption ? (
          <div className="tv-empty-state">请从右侧选择宏观指标进行对比</div>
        ) : (
          <ReactECharts opts={MACRO_CHART_OPTS} option={chartOption} notMerge={true} style={MACRO_CHART_STYLE} />
        )}
      </div>

      <div className="tv-macro-compare-side">
        <div className="tv-macro-domain-tabs" role="tablist" aria-label="宏观指标领域">
          {MACRO_DOMAINS.map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={domain === key}
              className={domain === key ? 'active' : ''}
              onClick={() => setDomain(key)}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="tv-macro-pick-list">
          {indicatorsQ.isLoading ? (
            <Skeleton height="160px" variant="rectangular" />
          ) : domainList.length === 0 ? (
            <div className="tv-empty-state">暂无宏观指标</div>
          ) : (
            domainList.map((ind) => {
              const checked = selected.includes(ind.code)
              const disabled = mode === 'compare' && !checked && selected.length >= 4
              return (
                <div key={ind.code} className={'tv-macro-pick-row' + (checked ? ' is-checked' : '')}>
                  <label>
                    <input
                      type={mode === 'single' ? 'radio' : 'checkbox'}
                      name="tv-macro-compare"
                      checked={checked}
                      disabled={disabled}
                      onChange={() => toggleCode(ind.code)}
                    />
                    <span>
                      <b>{ind.name}</b>
                      <small>{ind.code}</small>
                    </span>
                  </label>
                  <div style={{ display: 'inline-flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
                    {onPinMacroSubPane && (
                      <button
                        type="button"
                        className="tv-inline-action-btn"
                        onClick={() => onPinMacroSubPane(ind.code)}
                        title="将该指标设为主图下方的联动宏观副图"
                      >
                        设副图
                      </button>
                    )}
                    <TerminalWatchlistBtn
                      objectType="macro_signal"
                      objectId={ind.code}
                      title={ind.name}
                      sourceUrl="/factors?view=macro"
                    />
                  </div>
                </div>
              )
            })
          )}
        </div>
      </div>
    </div>
  )
}

/* ── 3. 右栏（非国债看板）：多资产预测能力登记状态卡 ──────────────────── */

export function AssetForecastCapabilityCard({
  asset,
  selector,
}: {
  asset: Exclude<SingleAssetScope, 'cgb'>
  selector: string
}) {
  const capQ = useQuery({
    queryKey: ['forecast', 'capabilities'],
    queryFn: fetchForecastCapabilities,
    staleTime: 30 * 60 * 1000,
    retry: false,
  })

  const scope = CAPABILITY_SCOPE_MAP[asset]
  const targets = useMemo(() => (capQ.data?.targets ?? []).filter((t) => t.asset_scope === scope), [capQ.data, scope])

  const [selectedInstrument, setSelectedInstrument] = useState<string>('')
  const [selectedMetric, setSelectedMetric] = useState<string>('')
  const [selectedHorizon, setSelectedHorizon] = useState<string>('5D')

  const instruments = useMemo(() => Array.from(new Set(targets.map((t) => t.instrument_id))), [targets])

  useEffect(() => {
    const matched = targets.find((t) => t.instrument_id.toUpperCase().includes(selector.toUpperCase()))
    setSelectedInstrument(matched?.instrument_id ?? targets[0]?.instrument_id ?? '')
  }, [asset, selector, targets])

  const activeInstrument = instruments.includes(selectedInstrument) ? selectedInstrument : (instruments[0] ?? '')

  const metrics = useMemo(
    () => Array.from(new Set(targets.filter((t) => t.instrument_id === activeInstrument).map((t) => t.target_metric))),
    [targets, activeInstrument]
  )

  const activeMetric = metrics.includes(selectedMetric) ? selectedMetric : (metrics[0] ?? '')

  const metricTargets = useMemo(
    () => targets.filter((t) => t.instrument_id === activeInstrument && t.target_metric === activeMetric),
    [targets, activeInstrument, activeMetric]
  )

  const horizons = useMemo(() => Array.from(new Set(metricTargets.map((t) => t.horizon))), [metricTargets])

  const activeTarget =
    metricTargets.find((t) => t.horizon === selectedHorizon) ??
    metricTargets.find((t) => t.horizon === '5D') ??
    metricTargets[0]

  if (capQ.isLoading) {
    return <Skeleton height="84px" variant="rectangular" />
  }

  if (!activeTarget) {
    return null
  }

  const isBlocked = activeTarget.capability_status === 'blocked'
  const isFormal = activeTarget.capability_status === 'formal' || activeTarget.capability_status === 'legacy_compatible'
  const statusBadge = isBlocked ? '暂不具备预测资格' : isFormal ? '正式预测可用' : '工程链路可验证 · 暂不生成正式预测'

  return (
    <div className="tv-capability-card" role="status">
      <div className="tv-subhead">
        <span>预测能力状态</span>
        <Link to={`/forecast?asset=${scope}`}>完整登记 ↗</Link>
      </div>
      <div className="tv-capability-head">
        <strong>{activeTarget.instrument_id}</strong>
        <span className={`tv-capability-badge ${isBlocked ? 'is-blocked' : 'is-pending'}`}>{statusBadge}</span>
      </div>
      {(instruments.length > 1 || metrics.length > 1) && (
        <div className="tv-capability-selects">
          {instruments.length > 1 && (
            <select
              className="tv-tool-select"
              aria-label="切换预测标的"
              value={activeInstrument}
              onChange={(e) => setSelectedInstrument(e.target.value)}
            >
              {instruments.map((inst) => (
                <option key={inst} value={inst}>
                  {inst}
                </option>
              ))}
            </select>
          )}
          {metrics.length > 1 && (
            <select
              className="tv-tool-select"
              aria-label="切换预测目标指标"
              value={activeMetric}
              onChange={(e) => setSelectedMetric(e.target.value)}
            >
              {metrics.map((m) => (
                <option key={m} value={m}>
                  {METRIC_LABELS[m] ?? m}
                </option>
              ))}
            </select>
          )}
        </div>
      )}
      {horizons.length > 1 && (
        <div className="tv-mini-tabs" style={{ marginBottom: 6 }}>
          {horizons.map((h) => (
            <button
              key={h}
              type="button"
              className={activeTarget.horizon === h ? 'active' : ''}
              onClick={() => setSelectedHorizon(h)}
            >
              {h}
            </button>
          ))}
        </div>
      )}
      <div className="tv-capability-meta">
        <span>{METRIC_LABELS[activeTarget.target_metric] ?? activeTarget.target_metric}</span>
        <span>{HORIZON_LABELS[activeTarget.horizon] ?? activeTarget.horizon}</span>
        <span>类型：{activeTarget.forecast_type === 'direction' ? '方向' : activeTarget.forecast_type}</span>
        <span>单位：{activeTarget.unit}</span>
        <span>日历：{activeTarget.calendar_id}</span>
      </div>
      <p className="tv-method-copy">{activeTarget.capability_reason}</p>
      {activeTarget.blockers.length > 0 && (
        <ul className="tv-capability-blockers">
          {activeTarget.blockers.slice(0, 3).map((b) => (
            <li key={b}>{b}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
