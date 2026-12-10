import { FormEvent, useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { fetchDiscoverNews, fetchMarketPanel, fetchRecommendRankings } from '@/api/market'
import { fetchCreditSpreadOverview } from '@/api/creditSpread'
import { fetchFuturesOverview } from '@/api/futures'
import { fetchTreasurySpread } from '@/api/treasury'
import { fetchPolicyDocuments } from '@/api/policyDocuments'
import { getReportSources } from '@/api/reportGeneration'
import { getDailyNewsSummaries } from '@/api/newsSummary'
import {
  createConversation,
  createResearchCard,
  sendMessage,
  type ChatChart,
  type ChatCitation,
  type ChatEntity,
} from '@/api/chat'
import { ChatInlineChartCard } from '@/features/chat/ChatInlineChart'
import { ComplianceDisclaimer } from '@/components/ComplianceDisclaimer'
import { Skeleton } from '@/components/ui'
import type { SingleAssetScope } from './MarketAssetResearchView'

/* ── 纯函数：均线 / 分位线 / 对比曲线对齐 ─────────────────────────── */

export type IndicatorKey = 'ma5' | 'ma20' | 'ma60' | 'percentiles' | 'dailyBars'

export type CompareSymbolKey = '' | 'cgb:10Y' | 'cgb:30Y' | 'credit:10Y' | 'futures:T' | 'ust:10Y'

export const COMPARE_OPTIONS: Array<{ key: CompareSymbolKey; label: string; unit: string; color: string }> = [
  { key: '', label: '+ 叠加对比', unit: '', color: '#9bb4f0' },
  { key: 'cgb:10Y', label: '中国国债 10Y (%)', unit: '%', color: '#9bb4f0' },
  { key: 'cgb:30Y', label: '中国国债 30Y (%)', unit: '%', color: '#c792ea' },
  { key: 'credit:10Y', label: '信用利差 10Y (bp)', unit: 'bp', color: '#e7b66f' },
  { key: 'futures:T', label: '期货 T 多空比', unit: '', color: '#f7768e' },
  { key: 'ust:10Y', label: '美债 10Y (%)', unit: '%', color: '#7dcfff' },
]

export function computeMovingAverage(values: Array<number | null>, period: number): Array<number | null> {
  return values.map((_, idx) => {
    if (idx < period - 1) return null
    let sum = 0
    let count = 0
    for (let j = idx - period + 1; j <= idx; j += 1) {
      const v = values[j]
      if (v !== null && Number.isFinite(v)) {
        sum += v
        count += 1
      }
    }
    return count === period ? Number((sum / period).toFixed(4)) : null
  })
}

export function computePercentiles(values: Array<number | null>): { p25: number; p50: number; p75: number } | null {
  const sorted = values.filter((v): v is number => v !== null && Number.isFinite(v)).sort((a, b) => a - b)
  if (sorted.length < 4) return null
  const pick = (q: number) => sorted[Math.min(sorted.length - 1, Math.floor(q * (sorted.length - 1)))]
  return { p25: pick(0.25), p50: pick(0.5), p75: pick(0.75) }
}

export interface AdaptiveEventMarker {
  dayIndex: number
  eventDate: string
  score: number
  newsCount: number
}

export interface EventMarkerLod {
  bucketStep: number
  compact: boolean
  thinned: boolean
  lodKey: string
}

const LOD_QUANTIZED_STEPS = [2, 3, 4, 6, 8, 10, 14, 18, 24, 32]

/**
 * 计算离散事件渲染 LOD 档位（Level of Detail）：
 * 按主图常见 800–1100px 宽度控制屏幕同时可见事件圈 <= 14~18 个，保证圈与圈之间留足呼吸空间、不遮挡主曲线：
 * - 可视交易日 <= 18（如 15D 或深度放大）：全量展示，常规尺寸（bucketStep = 1）；
 * - 可视交易日 > 18（如 1M / 3M / All）：量化到稳定离散网格步长，在固定网格上挑最高重要度代表日。
 */
export function resolveEventMarkerLod(
  visibleSpanDays: number,
  opts?: { fullShowThreshold?: number; compactThreshold?: number; maxDenseMarkers?: number }
): EventMarkerLod {
  const fullShowThreshold = opts?.fullShowThreshold ?? 18
  const compactThreshold = opts?.compactThreshold ?? 18
  const maxDenseMarkers = opts?.maxDenseMarkers ?? 14

  if (visibleSpanDays <= fullShowThreshold) {
    return {
      bucketStep: 1,
      compact: visibleSpanDays > compactThreshold,
      thinned: false,
      lodKey: 'full-normal',
    }
  }
  const rawStep = Math.max(2, Math.ceil(visibleSpanDays / Math.max(1, maxDenseMarkers)))
  const bucketStep = LOD_QUANTIZED_STEPS.find((s) => s >= rawStep) ?? Math.ceil(rawStep / 10) * 10
  return { bucketStep, compact: true, thinned: true, lodKey: `lod-${bucketStep}` }
}

/**
 * 按当前可视 X 轴窗口计算稳定 LOD 事件集合：
 * - 深度放大视图（如 15D，可视交易日 <= fullShowThreshold）：全量返回所有事件日，配合 scatter `clip: true`
 *   由 ECharts Canvas 原生 60fps 裁剪与跟随平移，平移时零 setOption；
 * - 中/宽视图（1M / 3M / All）：基于绝对 `dayIndex` 对齐固定时间网格分桶，每桶取 `importance_score` 最高
 *   （同分按新闻条数多、日期新优先）的代表日，同屏始终约 12–16 个不重叠事件点，左右平移不跳变。
 */
export function selectVisibleEventMarkers<T extends AdaptiveEventMarker>(
  allMarkers: T[],
  totalPoints: number,
  startPct: number,
  endPct: number,
  opts?: {
    fullShowThreshold?: number
    compactThreshold?: number
    maxDenseMarkers?: number
    scope?: 'timeline' | 'viewport'
  }
): {
  markers: T[]
  visibleSpanDays: number
  thinned: boolean
  compact: boolean
  bucketStep: number
  lodKey: string
} {
  if (allMarkers.length === 0 || totalPoints <= 0) {
    return { markers: [], visibleSpanDays: 0, thinned: false, compact: false, bucketStep: 1, lodKey: 'empty' }
  }
  const maxDenseMarkers = opts?.maxDenseMarkers ?? 14
  const scope = opts?.scope ?? 'timeline'
  const maxIdx = Math.max(0, totalPoints - 1)
  const clampedStart = Math.max(0, Math.min(100, startPct))
  const clampedEnd = Math.max(clampedStart, Math.min(100, endPct))
  const visStartIdx = Math.max(0, Math.floor((clampedStart / 100) * maxIdx))
  const visEndIdx = Math.min(maxIdx, Math.ceil((clampedEnd / 100) * maxIdx))
  const visibleSpanDays = visEndIdx - visStartIdx + 1

  const lod = resolveEventMarkerLod(visibleSpanDays, opts)
  const pool =
    scope === 'viewport' ? allMarkers.filter((m) => m.dayIndex >= visStartIdx && m.dayIndex <= visEndIdx) : allMarkers

  if (!lod.thinned || allMarkers.length <= maxDenseMarkers) {
    return {
      markers: pool,
      visibleSpanDays,
      thinned: false,
      compact: lod.compact,
      bucketStep: 1,
      lodKey: lod.compact ? 'full-compact' : 'full-normal',
    }
  }

  // 基于绝对 dayIndex 固定网格分桶，保证平移时各桶赢家完全稳定
  const winners = new Map<number, T>()
  for (const item of pool) {
    const bucket = Math.floor(item.dayIndex / lod.bucketStep)
    const prev = winners.get(bucket)
    if (
      !prev ||
      item.score > prev.score ||
      (item.score === prev.score && item.newsCount > prev.newsCount) ||
      (item.score === prev.score && item.newsCount === prev.newsCount && item.dayIndex > prev.dayIndex)
    ) {
      winners.set(bucket, item)
    }
  }
  return {
    markers: Array.from(winners.values()).sort((a, b) => a.dayIndex - b.dayIndex),
    visibleSpanDays,
    thinned: true,
    compact: lod.compact,
    bucketStep: lod.bucketStep,
    lodKey: lod.lodKey,
  }
}

export function alignCompareSeries(
  baseDates: string[],
  compareDates: string[],
  compareValues: Array<number | null>,
  asOfYear: string
): Array<number | null> {
  const map = new Map<string, number | null>()
  const normalize = (d: string) => {
    if (/^\d{4}-\d{2}-\d{2}$/.test(d)) return d
    if (/^\d{2}-\d{2}$/.test(d) && /^\d{4}$/.test(asOfYear)) return `${asOfYear}-${d}`
    return d
  }
  compareDates.forEach((d, idx) => {
    const key = normalize(d)
    map.set(key, compareValues[idx] ?? null)
    if (key.length === 10) map.set(key.slice(5), compareValues[idx] ?? null)
  })
  return baseDates.map((d) => {
    const norm = normalize(d)
    if (map.has(norm)) return map.get(norm) ?? null
    if (map.has(d)) return map.get(d) ?? null
    return null
  })
}

function shortDate(raw?: string | null): string {
  if (!raw) return ''
  return raw.length >= 10 ? raw.slice(5, 10) : raw
}

function mapEntityToInstrument(entity: ChatEntity): {
  asset: SingleAssetScope
  opts: { tenor?: string; variety?: string }
} {
  if (entity.asset === 'credit_bond') return { asset: 'credit', opts: { tenor: entity.term || '10Y' } }
  if (entity.asset === 'treasury_futures') return { asset: 'futures', opts: { variety: entity.variety || 'T' } }
  if (entity.asset === 'us_treasury') return { asset: 'ust', opts: { tenor: entity.term || '10Y' } }
  return { asset: 'cgb', opts: { tenor: entity.term || '10Y' } }
}

/* ── 1. TradingView 风格右侧全品种行情自选栏 ─────────────────────── */

export function MarketQuotesPanel({
  activeAsset,
  activeTenor,
  activeVariety,
  onSelectInstrument,
}: {
  activeAsset: SingleAssetScope
  activeTenor: string
  activeVariety: string
  onSelectInstrument: (asset: SingleAssetScope, opts: { tenor?: string; variety?: string }) => void
}) {
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({})
  const toggleGroup = (key: string) => setCollapsed((prev) => ({ ...prev, [key]: !prev[key] }))

  const cgbQ = useQuery({
    queryKey: ['market-quotes', 'cgb'],
    queryFn: fetchMarketPanel,
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const creditQ = useQuery({
    queryKey: ['market-quotes', 'credit-10y'],
    queryFn: () => fetchCreditSpreadOverview('10Y'),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const futuresQ = useQuery({
    queryKey: ['market-quotes', 'futures'],
    queryFn: fetchFuturesOverview,
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const ustQ = useQuery({
    queryKey: ['market-quotes', 'ust-10y'],
    queryFn: () => fetchTreasurySpread('10Y'),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  const cgbItems = (cgbQ.data?.yields.items ?? []).filter((row) =>
    ['1Y', '2Y', '3Y', '5Y', '7Y', '10Y', '30Y'].includes(row.period)
  )
  const creditTerms = ['1Y', '2Y', '3Y', '5Y', '7Y', '10Y']
  const creditTermMap = useMemo(() => {
    const map = new Map<string, { spread_bp: number; credit: number }>()
    for (const row of creditQ.data?.term_structure ?? []) {
      map.set(row.term, { spread_bp: row.spread_bp, credit: row.credit })
    }
    return map
  }, [creditQ.data?.term_structure])

  const futuresItems = futuresQ.data?.comparison ?? []
  const futuresCodes = ['TS', 'TF', 'T', 'TL'] as const
  const ustTerms = ['2Y', '5Y', '10Y', '30Y']

  return (
    <div className="tv-quotes-panel">
      {/* 中国国债 */}
      <div className="tv-quote-group">
        <button type="button" className="tv-quote-group-head" onClick={() => toggleGroup('cgb')}>
          <span>{collapsed.cgb ? '▸' : '▾'} 中国国债</span>
          <small>{shortDate(cgbQ.data?.yields.data_as_of) || '收益率 %'}</small>
        </button>
        {!collapsed.cgb && (
          <ul className="tv-quote-rows">
            {cgbItems.length === 0 ? (
              <li className="tv-quote-empty">{cgbQ.isLoading ? '加载中...' : '暂无数据'}</li>
            ) : (
              cgbItems.map((row) => {
                const isActive = activeAsset === 'cgb' && activeTenor === row.period
                const tone = row.diff_bp > 0 ? 'up' : row.diff_bp < 0 ? 'down' : 'flat'
                return (
                  <li key={row.period}>
                    <button
                      type="button"
                      className={'tv-quote-row' + (isActive ? ' active' : '')}
                      onClick={() => onSelectInstrument('cgb', { tenor: row.period })}
                    >
                      <span className="tv-quote-sym">CGB {row.period}</span>
                      <strong>{row.value.toFixed(3)}%</strong>
                      <em className={`tone-${tone}`}>
                        {row.diff_bp > 0 ? '+' : ''}
                        {row.diff_bp.toFixed(1)}bp
                      </em>
                    </button>
                  </li>
                )
              })
            )}
          </ul>
        )}
      </div>

      {/* 信用利差 */}
      <div className="tv-quote-group">
        <button type="button" className="tv-quote-group-head" onClick={() => toggleGroup('credit')}>
          <span>{collapsed.credit ? '▸' : '▾'} 信用债整体利差</span>
          <small>{shortDate(creditQ.data?.latest?.date) || 'bp'}</small>
        </button>
        {!collapsed.credit && (
          <ul className="tv-quote-rows">
            {creditTerms.map((term) => {
              const isActive = activeAsset === 'credit' && activeTenor === term
              const ts = creditTermMap.get(term)
              const spreadVal = ts?.spread_bp ?? (term === '10Y' ? creditQ.data?.latest?.spread_bp : null)
              const yieldVal = ts?.credit ?? (term === '10Y' ? creditQ.data?.latest?.credit : null)
              return (
                <li key={term}>
                  <button
                    type="button"
                    className={'tv-quote-row' + (isActive ? ' active' : '')}
                    onClick={() => onSelectInstrument('credit', { tenor: term })}
                  >
                    <span className="tv-quote-sym">信用利差 {term}</span>
                    <strong>{spreadVal != null ? `${spreadVal.toFixed(1)}bp` : '—'}</strong>
                    <em className="tone-flat">{yieldVal != null ? `${yieldVal.toFixed(2)}%` : '整体口径'}</em>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>

      {/* 国债期货 */}
      <div className="tv-quote-group">
        <button type="button" className="tv-quote-group-head" onClick={() => toggleGroup('futures')}>
          <span>{collapsed.futures ? '▸' : '▾'} 国债期货多空比</span>
          <small>{shortDate(futuresQ.data?.trade_date) || '前20会员'}</small>
        </button>
        {!collapsed.futures && (
          <ul className="tv-quote-rows">
            {futuresCodes.map((code) => {
              const row = futuresItems.find((c) => c.variety === code)
              const isActive = activeAsset === 'futures' && activeVariety === code
              const net = row ? row.long_total - row.short_total : null
              return (
                <li key={code}>
                  <button
                    type="button"
                    className={'tv-quote-row' + (isActive ? ' active' : '')}
                    onClick={() => onSelectInstrument('futures', { variety: code })}
                  >
                    <span className="tv-quote-sym">{code} 合约</span>
                    <strong>{row?.ratio != null ? row.ratio.toFixed(3) : '—'}</strong>
                    <em className={net != null && net > 0 ? 'tone-up' : 'tone-down'}>
                      {net != null ? `${net >= 0 ? '+' : ''}${net}` : '—'}
                    </em>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>

      {/* 美债与中美利差 */}
      <div className="tv-quote-group">
        <button type="button" className="tv-quote-group-head" onClick={() => toggleGroup('ust')}>
          <span>{collapsed.ust ? '▸' : '▾'} 美债与中美利差</span>
          <small>{shortDate(ustQ.data?.latest?.date) || '收益率 %'}</small>
        </button>
        {!collapsed.ust && (
          <ul className="tv-quote-rows">
            {ustTerms.map((term) => {
              const isActive = activeAsset === 'ust' && activeTenor === term
              const latest10 = term === '10Y' ? ustQ.data?.latest : null
              const curvePt = (ustQ.data?.curve ?? []).find((c) => c.term === term)
              const yieldVal = latest10 ? latest10.us : (curvePt?.value ?? null)
              const clickableTerm = term === '5Y' ? '10Y' : term
              return (
                <li key={term}>
                  <button
                    type="button"
                    className={'tv-quote-row' + (isActive ? ' active' : '')}
                    onClick={() => onSelectInstrument('ust', { tenor: clickableTerm })}
                  >
                    <span className="tv-quote-sym">UST {term}</span>
                    <strong>{yieldVal != null ? `${yieldVal.toFixed(3)}%` : '—'}</strong>
                    <em className="tone-flat">
                      {latest10 ? `利差 ${latest10.spread_bp.toFixed(0)}bp` : curvePt ? '美债曲线' : '双边对齐'}
                    </em>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </div>
  )
}

/* ── 2. 右侧「相关动态」融合快讯 / 政策 / 研报 / 每日总结 ─────────── */

export function IntelFeedPanel({
  asset,
  onOpenNews,
  onOpenFactor,
  onOpenPolicy,
  onOpenSummary,
  onAskAi,
}: {
  asset: SingleAssetScope
  onOpenNews: (newsId: number) => void
  onOpenFactor?: (factorId: number) => void
  onOpenPolicy?: (docId: number) => void
  onOpenSummary?: (taskId: number) => void
  onAskAi?: (prompt: string) => void
}) {
  const [subTab, setSubTab] = useState<'news' | 'hot' | 'policy' | 'reports' | 'summary'>('news')
  const [sortMode, setSortMode] = useState<'latest' | 'recommend'>('latest')
  const [hotTab, setHotTab] = useState<'news' | 'factor' | 'direction'>('news')
  const [directionFilter, setDirectionFilter] = useState<'all' | 'positive' | 'negative'>('all')
  const [expandedReportId, setExpandedReportId] = useState<number | null>(null)
  const [searchText, setSearchText] = useState('')
  const [newsVisibleCount, setNewsVisibleCount] = useState(10)

  const effectiveDirection = asset === 'cgb' && directionFilter !== 'all' ? directionFilter : undefined

  const newsQ = useQuery({
    queryKey: ['market-intel', 'news', asset, sortMode, effectiveDirection ?? 'all'],
    queryFn: () =>
      fetchDiscoverNews({
        page: 1,
        page_size: 24,
        sort: sortMode,
        ...(effectiveDirection ? { direction: effectiveDirection } : {}),
      }),
    enabled: subTab === 'news',
    staleTime: 2 * 60 * 1000,
  })
  const hotQ = useQuery({
    queryKey: ['market-intel', 'recommend-rankings', 7],
    queryFn: () => fetchRecommendRankings(7),
    enabled: subTab === 'hot',
    staleTime: 2 * 60 * 1000,
    retry: false,
  })
  const policyQ = useQuery({
    queryKey: ['market-intel', 'policy'],
    queryFn: () => fetchPolicyDocuments(1, 12),
    enabled: subTab === 'policy',
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const reportsQ = useQuery({
    queryKey: ['market-intel', 'reports'],
    queryFn: () => getReportSources({}),
    enabled: subTab === 'reports',
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const summaryQ = useQuery({
    queryKey: ['market-intel', 'summaries'],
    queryFn: () => getDailyNewsSummaries(8),
    enabled: subTab === 'summary',
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  const kw = searchText.trim().toLowerCase()
  const filteredNews = (newsQ.data?.items ?? []).filter((item) => {
    if (effectiveDirection && item.direction !== effectiveDirection) return false
    if (!kw) return true
    return (item.title || '').toLowerCase().includes(kw) || (item.source || '').toLowerCase().includes(kw)
  })
  const filteredPolicies = (policyQ.data?.items ?? []).filter((doc) => {
    if (!kw) return true
    return (doc.title || '').toLowerCase().includes(kw) || (doc.issuer || '').toLowerCase().includes(kw)
  })
  const filteredReports = (reportsQ.data?.items ?? []).filter((rep) => {
    if (!kw) return true
    return (rep.title || '').toLowerCase().includes(kw) || (rep.institution || '').toLowerCase().includes(kw)
  })
  const filteredSummaries = (summaryQ.data?.items ?? []).filter((task) => {
    if (!kw) return true
    return (
      (task.focus || '').toLowerCase().includes(kw) ||
      (task.start_date || '').includes(kw) ||
      (task.end_date || '').includes(kw)
    )
  })

  const activeRefetch = () => {
    if (subTab === 'news') void newsQ.refetch()
    else if (subTab === 'hot') void hotQ.refetch()
    else if (subTab === 'policy') void policyQ.refetch()
    else if (subTab === 'reports') void reportsQ.refetch()
    else void summaryQ.refetch()
  }

  return (
    <div className="tv-inspector-section">
      <div className="tv-intel-subtabs" role="tablist" aria-label="资讯与投研来源">
        {(
          [
            ['news', '快讯'],
            ['hot', '热榜'],
            ['policy', '政策'],
            ['reports', '研报'],
            ['summary', '日报'],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={subTab === key}
            className={subTab === key ? 'active' : ''}
            onClick={() => setSubTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {subTab !== 'hot' && (
        <div className="tv-side-search-bar">
          <input
            type="search"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            placeholder={
              subTab === 'news'
                ? '检索快讯标题或来源…'
                : subTab === 'policy'
                  ? '检索政策标题或发文机构…'
                  : subTab === 'reports'
                    ? '检索研报标题或机构…'
                    : '检索日报日期或主题…'
            }
            aria-label="筛选相关动态"
          />
          <button
            type="button"
            className="tv-side-icon-btn"
            onClick={activeRefetch}
            title="刷新当前列表"
            aria-label="刷新当前列表"
          >
            ↻
          </button>
        </div>
      )}

      {subTab === 'news' && (
        <>
          <div className="tv-intel-filter-row" style={{ justifyContent: 'space-between' }}>
            <div style={{ display: 'inline-flex', gap: 4 }}>
              {(
                [
                  ['latest', '最新'],
                  ['recommend', '重要'],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={sortMode === key ? 'active' : ''}
                  onClick={() => {
                    setSortMode(key)
                    setNewsVisibleCount(10)
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
            {asset === 'cgb' && (
              <div style={{ display: 'inline-flex', gap: 4 }}>
                {(
                  [
                    ['all', '全部'],
                    ['positive', '利多'],
                    ['negative', '利空'],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    className={directionFilter === key ? 'active' : ''}
                    onClick={() => {
                      setDirectionFilter(key)
                      setNewsVisibleCount(10)
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
            )}
          </div>
          {asset !== 'cgb' && <p className="tv-scope-hint">以下为公共债市事件，不直接等同于当前资产的方向标签。</p>}
          {newsQ.isLoading ? (
            <Skeleton height="220px" variant="rectangular" />
          ) : newsQ.isError ? (
            <div className="tv-empty-state">
              动态加载失败{' '}
              <button type="button" onClick={() => void newsQ.refetch()}>
                重试
              </button>
            </div>
          ) : filteredNews.length === 0 ? (
            <div className="tv-empty-state">暂无匹配的市场动态</div>
          ) : (
            <>
              <ul className="tv-event-list">
                {filteredNews.slice(0, newsVisibleCount).map((item) => (
                  <li key={item.id} className="tv-event-item">
                    <button type="button" className="tv-event-main-btn" onClick={() => onOpenNews(item.id)}>
                      <div className="tv-event-row-top">
                        <span className="tv-event-tag">
                          {asset === 'cgb'
                            ? item.direction === 'positive'
                              ? '国债利多'
                              : item.direction === 'negative'
                                ? '国债利空'
                                : '国债中性'
                            : '公共市场事件'}
                        </span>
                        <time>{(item.pub_time || '').slice(5, 16)}</time>
                      </div>
                      <strong>{item.title}</strong>
                      <small>{item.source || '公开资讯'}</small>
                    </button>
                    {onAskAi && (
                      <button
                        type="button"
                        className="tv-event-ask-btn"
                        title="带着该条新闻在侧栏追问 AI"
                        onClick={() =>
                          onAskAi(
                            `请结合新闻「${item.title}」（新闻ID：${item.id}），分析对当前所选资产及债市的影响、传导逻辑与反向风险。`
                          )
                        }
                      >
                        问 AI
                      </button>
                    )}
                  </li>
                ))}
              </ul>
              {filteredNews.length > newsVisibleCount && (
                <button type="button" className="tv-load-more-btn" onClick={() => setNewsVisibleCount((c) => c + 10)}>
                  展开更多（已显 {newsVisibleCount} / {filteredNews.length}）
                </button>
              )}
            </>
          )}
        </>
      )}

      {subTab === 'hot' && (
        <>
          <div className="tv-intel-filter-row">
            {(
              [
                ['news', '新闻榜 Top10'],
                ['factor', '因子榜 Top10'],
                ['direction', '多空榜 Top5'],
              ] as const
            ).map(([key, label]) => (
              <button key={key} type="button" className={hotTab === key ? 'active' : ''} onClick={() => setHotTab(key)}>
                {label}
              </button>
            ))}
          </div>
          {hotQ.isLoading ? (
            <Skeleton height="200px" variant="rectangular" />
          ) : !hotQ.data ? (
            <div className="tv-empty-state">热榜暂不可用</div>
          ) : hotTab === 'news' ? (
            <ul className="tv-event-list">
              {(hotQ.data.top_news ?? []).slice(0, 10).map((item, idx) => (
                <li key={item.id} className="tv-event-item">
                  <button type="button" className="tv-event-main-btn" onClick={() => onOpenNews(item.id)}>
                    <div className="tv-event-row-top">
                      <span className="tv-event-tag">
                        #{idx + 1} ·{' '}
                        {item.direction === 'positive' ? '利多' : item.direction === 'negative' ? '利空' : '中性'}
                      </span>
                      <time>{(item.pub_time || '').slice(5, 16)}</time>
                    </div>
                    <strong>{item.title}</strong>
                    <small>{item.final_score != null ? `重要度 ${Math.round(item.final_score)}` : '推荐热榜'}</small>
                  </button>
                </li>
              ))}
            </ul>
          ) : hotTab === 'factor' ? (
            <ul className="tv-factor-rows">
              {(hotQ.data.hot_factors ?? []).slice(0, 10).map((f, idx) => {
                const maxCnt = Math.max(...(hotQ.data?.hot_factors ?? []).map((x) => x.news_count), 1)
                return (
                  <li key={f.id}>
                    <button type="button" className="tv-factor-pin-btn" onClick={() => onOpenFactor?.(f.id)}>
                      <span className="tv-factor-rank">{idx + 1}</span>
                      <span className="tv-factor-name" title={f.name}>
                        {f.name}
                      </span>
                      <span className="tv-factor-bar">
                        <i style={{ width: `${Math.max(6, Math.round((f.news_count / maxCnt) * 100))}%` }} />
                      </span>
                      <span className="tv-factor-score">{f.news_count}</span>
                    </button>
                  </li>
                )
              })}
            </ul>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div className="tv-subhead">
                <span className="tone-up">利多 Top 5</span>
              </div>
              <ul className="tv-event-list">
                {(hotQ.data.direction_board?.positive ?? []).slice(0, 5).map((item) => (
                  <li key={item.id}>
                    <button type="button" onClick={() => onOpenNews(item.id)}>
                      <strong>{item.title}</strong>
                      <small>
                        {item.final_score != null ? `重要度 ${Math.round(item.final_score)} · ` : ''}
                        {(item.pub_time || '').slice(5, 16)}
                      </small>
                    </button>
                  </li>
                ))}
              </ul>
              <div className="tv-subhead">
                <span className="tone-down">利空 Top 5</span>
              </div>
              <ul className="tv-event-list">
                {(hotQ.data.direction_board?.negative ?? []).slice(0, 5).map((item) => (
                  <li key={item.id}>
                    <button type="button" onClick={() => onOpenNews(item.id)}>
                      <strong>{item.title}</strong>
                      <small>
                        {item.final_score != null ? `重要度 ${Math.round(item.final_score)} · ` : ''}
                        {(item.pub_time || '').slice(5, 16)}
                      </small>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}

      {subTab === 'policy' && (
        <>
          <div className="tv-subhead">
            <span>最新政策文件解读</span>
            <Link to="/computer/policy">全部政策 ↗</Link>
          </div>
          {policyQ.isLoading ? (
            <Skeleton height="180px" variant="rectangular" />
          ) : filteredPolicies.length === 0 ? (
            <div className="tv-empty-state">暂无匹配的政策文件</div>
          ) : (
            <ul className="tv-event-list">
              {filteredPolicies.slice(0, 10).map((doc) => (
                <li key={doc.id} className="tv-event-item">
                  <button type="button" className="tv-event-main-btn" onClick={() => onOpenPolicy?.(doc.id)}>
                    <div className="tv-event-row-top">
                      <span className="tv-event-tag">{doc.issuer || '政策文件'}</span>
                      <time>{(doc.publish_date || doc.created_at || '').slice(0, 10)}</time>
                    </div>
                    <strong>{doc.title}</strong>
                  </button>
                  {onAskAi && (
                    <button
                      type="button"
                      className="tv-event-ask-btn"
                      title="针对该政策文件追问 AI"
                      onClick={() =>
                        onAskAi(`请解读政策文件「${doc.title}」对债市流动性、曲线形态及当前所选资产的核心影响。`)
                      }
                    >
                      问 AI
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      {subTab === 'reports' && (
        <>
          <div className="tv-subhead">
            <span>研报库精选</span>
            <Link to="/computer/reports/library">研报库 ↗</Link>
          </div>
          {reportsQ.isLoading ? (
            <Skeleton height="180px" variant="rectangular" />
          ) : filteredReports.length === 0 ? (
            <div className="tv-empty-state">暂无匹配的已解析研报</div>
          ) : (
            <ul className="tv-event-list">
              {filteredReports.slice(0, 10).map((rep) => {
                const open = expandedReportId === rep.id
                return (
                  <li key={rep.id} className="tv-event-item">
                    <button
                      type="button"
                      className="tv-event-main-btn"
                      onClick={() => setExpandedReportId(open ? null : rep.id)}
                    >
                      <div className="tv-event-row-top">
                        <span className="tv-event-tag">{rep.institution || '研报'}</span>
                        <time>{(rep.publish_date || '').slice(0, 10)}</time>
                      </div>
                      <strong>{rep.title}</strong>
                      {open && (rep.ai_summary || rep.ai_market_view) && (
                        <small className="tv-report-excerpt">{rep.ai_summary || rep.ai_market_view}</small>
                      )}
                    </button>
                    {onAskAi && (
                      <button
                        type="button"
                        className="tv-event-ask-btn"
                        title="结合该研报观点追问 AI"
                        onClick={() =>
                          onAskAi(
                            `请提炼${rep.institution || '机构'}研报「${rep.title}」的核心论点，并与当前市场数据交叉验证，给出反向风险。`
                          )
                        }
                      >
                        问 AI
                      </button>
                    )}
                  </li>
                )
              })}
            </ul>
          )}
        </>
      )}

      {subTab === 'summary' && (
        <>
          <div className="tv-subhead">
            <span>每日新闻总结</span>
            <Link to="/computer/news">新闻总结 ↗</Link>
          </div>
          {summaryQ.isLoading ? (
            <Skeleton height="180px" variant="rectangular" />
          ) : filteredSummaries.length === 0 ? (
            <div className="tv-empty-state">暂无匹配的新闻总结任务</div>
          ) : (
            <ul className="tv-event-list">
              {filteredSummaries.slice(0, 8).map((task) => (
                <li key={task.id}>
                  <button type="button" onClick={() => onOpenSummary?.(task.id)}>
                    <div className="tv-event-row-top">
                      <span className="tv-event-tag">{task.news_count} 条资讯</span>
                      <time>{task.start_date}</time>
                    </div>
                    <strong>
                      {task.start_date === task.end_date
                        ? `${task.start_date} 债市日报`
                        : `${task.start_date} ~ ${task.end_date} 总结`}
                    </strong>
                    <small>{task.focus || '综合复盘'}</small>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  )
}

/* ── 3. 看板内直接流式 AI 对话（支持走势小图、引用核查与四资产实体联动） ── */

interface InlineMsg {
  id: string
  role: 'user' | 'assistant'
  content: string
  rawPrompt?: string
  status?: 'streaming' | 'done' | 'error'
  toolHint?: string
  savedCard?: boolean
  charts?: ChatChart[]
  citations?: ChatCitation[]
  entities?: ChatEntity[]
}

export function InlineAiDock({
  assetKey,
  assetLabel,
  tenor,
  metricLabel,
  asOf,
  externalPrompt,
  onExternalPromptConsumed,
  onOpenNews,
  onSelectInstrument,
}: {
  assetKey: SingleAssetScope
  assetLabel: string
  tenor?: string
  metricLabel: string
  asOf: string
  externalPrompt?: { id: number; text: string } | null
  onExternalPromptConsumed?: () => void
  onOpenNews?: (newsId: number) => void
  onSelectInstrument?: (asset: SingleAssetScope, opts: { tenor?: string; variety?: string }) => void
}) {
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState<InlineMsg[]>([])
  const [sending, setSending] = useState(false)
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [savingId, setSavingId] = useState<string | null>(null)
  const [activeWebCitation, setActiveWebCitation] = useState<ChatCitation | null>(null)
  const convIdRef = useRef<string | null>(null)
  const lastExternalIdRef = useRef<number>(0)
  const threadRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const el = threadRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages])

  const sendQuestion = async (question: string, alreadyHasContext = false) => {
    const trimmed = question.trim()
    if (!trimmed || sending) return

    setSending(true)
    setInput('')
    setActiveWebCitation(null)
    const displayText = alreadyHasContext ? trimmed.replace(/^\[研究上下文[^\]]*\]\s*/, '') : trimmed
    const userMsgId = `u-${Date.now()}`
    const asstMsgId = `a-${Date.now() + 1}`
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: 'user', content: displayText, rawPrompt: trimmed, status: 'done' },
      {
        id: asstMsgId,
        role: 'assistant',
        content: '',
        rawPrompt: trimmed,
        status: 'streaming',
        toolHint: '正在连接投研助手...',
      },
    ])

    try {
      let cid = convIdRef.current
      if (!cid) {
        const conv = await createConversation({ source: 'home' })
        cid = conv.id
        convIdRef.current = cid
        setConversationId(cid)
      }
      const payload = alreadyHasContext
        ? trimmed
        : `[研究上下文 | 资产：${assetLabel}${tenor ? ` · ${tenor}` : ''} | 指标：${metricLabel} | 数据截至：${asOf}]\n${trimmed}`
      await sendMessage(cid, payload, `mkt-${Date.now()}`, (ev) => {
        if (ev.event === 'assistant.thinking') {
          const hint = ev.data.tool_name ? `正在调用 ${ev.data.tool_name}...` : '正在分析...'
          setMessages((prev) => prev.map((m) => (m.id === asstMsgId ? { ...m, toolHint: hint } : m)))
        } else if (ev.event === 'assistant.delta') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId ? { ...m, content: m.content + ev.data.delta, toolHint: undefined } : m
            )
          )
        } else if (ev.event === 'assistant.completed') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId
                ? {
                    ...m,
                    content: ev.data.message.content || m.content,
                    charts: ev.data.message.charts ?? [],
                    citations: ev.data.message.citations ?? [],
                    entities: ev.data.message.entities ?? [],
                    status: 'done',
                    toolHint: undefined,
                  }
                : m
            )
          )
        } else if (ev.event === 'assistant.failed') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId
                ? { ...m, content: ev.data.error?.message || '生成失败', status: 'error', toolHint: undefined }
                : m
            )
          )
        }
      })
      setMessages((prev) =>
        prev.map((m) =>
          m.id === asstMsgId && m.status === 'streaming' ? { ...m, status: 'done', toolHint: undefined } : m
        )
      )
    } catch (err) {
      const msg = err instanceof Error ? err.message : '发送失败，请稍后重试'
      setMessages((prev) =>
        prev.map((m) => (m.id === asstMsgId ? { ...m, content: msg, status: 'error', toolHint: undefined } : m))
      )
    } finally {
      setSending(false)
    }
  }

  useEffect(() => {
    if (!externalPrompt || externalPrompt.id === lastExternalIdRef.current) return
    lastExternalIdRef.current = externalPrompt.id
    void sendQuestion(externalPrompt.text, true)
    onExternalPromptConsumed?.()
  }, [externalPrompt])

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault()
    void sendQuestion(input)
  }

  const [saveFeedback, setSaveFeedback] = useState<{ id: string; text: string; isError?: boolean } | null>(null)

  const handleSaveCard = async (msg: InlineMsg) => {
    if (!msg.content || savingId) return
    setSavingId(msg.id)
    setSaveFeedback(null)
    try {
      const created = await createResearchCard({
        title: `${assetLabel}${tenor ? ` ${tenor}` : ''} 看板研判`,
        conclusion_markdown: msg.content,
        asset_key: assetKey,
        asset_label: assetLabel,
        date_range: asOf,
        conversation_id: conversationId ?? undefined,
        citations: msg.citations ?? [],
        charts: msg.charts ?? [],
      })
      setMessages((prev) => prev.map((m) => (m.id === msg.id ? { ...m, savedCard: true } : m)))
      setSaveFeedback({
        id: msg.id,
        text: created?.id ? '已归档至文件库' : '已保存研究卡',
      })
    } catch (err) {
      setSaveFeedback({
        id: msg.id,
        text: err instanceof Error ? err.message : '保存失败，请确认已登录后重试',
        isError: true,
      })
    } finally {
      setSavingId(null)
    }
  }

  const quickPrompts = [
    `总结 ${assetLabel}${tenor ? ` ${tenor}` : ''} 近期核心驱动`,
    `当前 ${metricLabel} 处于什么历史位置？`,
    `结合最新政策和新闻，给下一步关注点与反向风险`,
  ]

  const handleNewChat = () => {
    if (sending) return
    setMessages([])
    setConversationId(null)
    setActiveWebCitation(null)
    convIdRef.current = null
  }

  return (
    <div className="tv-inline-ai">
      <div className="tv-inline-ai-head">
        <span>
          上下文：{assetLabel}
          {tenor ? ` · ${tenor}` : ''}
        </span>
        <div className="tv-inline-ai-head-actions">
          {messages.length > 0 && (
            <button type="button" className="tv-clear-link" onClick={handleNewChat} disabled={sending}>
              + 新对话
            </button>
          )}
          {conversationId && <Link to={`/chat/${conversationId}`}>全屏对话 ↗</Link>}
        </div>
      </div>

      <div className="tv-inline-ai-thread" ref={threadRef}>
        {messages.length === 0 ? (
          <div className="tv-inline-ai-empty">
            <p>不离开当前看板直接向 AI 提问，自动附带当前资产与指标上下文；回答支持走势小图、原文引用与资产联动。</p>
            <div className="tv-ai-chips">
              {quickPrompts.map((p) => (
                <button key={p} type="button" onClick={() => void sendQuestion(p)}>
                  {p}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => (
            <div key={m.id} className={`tv-inline-msg is-${m.role}`}>
              <div className="tv-inline-msg-body">
                {m.content ? (
                  m.role === 'assistant' ? (
                    <div className="tv-inline-md">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
                    </div>
                  ) : (
                    m.content
                  )
                ) : m.toolHint ? (
                  <em className="tv-inline-hint">{m.toolHint}</em>
                ) : (
                  '...'
                )}
              </div>

              {m.role === 'assistant' && m.charts && m.charts.length > 0 && (
                <div className="tv-inline-charts">
                  {m.charts.map((chart) => (
                    <ChatInlineChartCard key={chart.id} chart={chart} />
                  ))}
                </div>
              )}

              {m.role === 'assistant' && m.citations && m.citations.length > 0 && (
                <div className="tv-inline-pill-row" aria-label="引用来源">
                  <span className="tv-inline-pill-label">引用</span>
                  {m.citations.map((cit, idx) => (
                    <button
                      key={cit.citation_id || `${cit.source_type}-${cit.news_id || cit.url || idx}`}
                      type="button"
                      className={`tv-inline-pill is-${cit.source_type}`}
                      title={cit.title}
                      onClick={() => {
                        if (cit.source_type === 'news' && cit.news_id && onOpenNews) {
                          onOpenNews(cit.news_id)
                        } else {
                          setActiveWebCitation((prev) =>
                            prev?.citation_id === cit.citation_id && prev?.url === cit.url ? null : cit
                          )
                        }
                      }}
                    >
                      <em>{cit.source_type === 'web' ? '网页' : '新闻'}</em>
                      <span>
                        [{cit.index ?? idx + 1}] {cit.title}
                      </span>
                    </button>
                  ))}
                </div>
              )}

              {m.role === 'assistant' && m.entities && m.entities.length > 0 && onSelectInstrument && (
                <div className="tv-inline-pill-row" aria-label="联动切换资产">
                  <span className="tv-inline-pill-label">切换</span>
                  {m.entities.map((entity) => (
                    <button
                      key={entity.id}
                      type="button"
                      className="tv-inline-pill is-entity"
                      onClick={() => {
                        const target = mapEntityToInstrument(entity)
                        onSelectInstrument(target.asset, target.opts)
                      }}
                    >
                      {entity.label}
                    </button>
                  ))}
                </div>
              )}

              {m.role === 'assistant' && m.status === 'error' && m.rawPrompt && (
                <div className="tv-inline-msg-actions">
                  <button type="button" disabled={sending} onClick={() => void sendQuestion(m.rawPrompt!, true)}>
                    重试提问
                  </button>
                </div>
              )}

              {m.role === 'assistant' && m.status === 'done' && m.content && (
                <div className="tv-inline-msg-actions">
                  <button
                    type="button"
                    disabled={m.savedCard || savingId === m.id}
                    onClick={() => void handleSaveCard(m)}
                  >
                    {m.savedCard ? '已存研究卡片' : savingId === m.id ? '保存中...' : '存为研究卡片'}
                  </button>
                  {saveFeedback?.id === m.id && (
                    <span
                      className={saveFeedback.isError ? 'text-[11px] text-red-400' : 'text-[11px] text-emerald-400'}
                      role="status"
                    >
                      {saveFeedback.text}
                    </span>
                  )}
                </div>
              )}
            </div>
          ))
        )}

        {activeWebCitation && (
          <div className="tv-inline-web-card" role="region" aria-label="网页证据详情">
            <div className="tv-inline-web-head">
              <strong>{activeWebCitation.title}</strong>
              <button type="button" onClick={() => setActiveWebCitation(null)} aria-label="关闭网页证据">
                ×
              </button>
            </div>
            <div className="tv-inline-web-meta">
              <span>发布方：{activeWebCitation.publisher || '外部网页'}</span>
              {activeWebCitation.published_at && <span>发布：{activeWebCitation.published_at}</span>}
              {activeWebCitation.fetched_at && <span>检索：{activeWebCitation.fetched_at.slice(0, 16)}</span>}
            </div>
            {activeWebCitation.snippet && <p>{activeWebCitation.snippet}</p>}
            {(activeWebCitation.url || activeWebCitation.source_url) && (
              <a
                href={activeWebCitation.url || activeWebCitation.source_url || '#'}
                target="_blank"
                rel="noopener noreferrer"
              >
                打开原始网页 ↗
              </a>
            )}
          </div>
        )}
      </div>

      <form className="tv-inline-ai-form" onSubmit={handleSubmit}>
        <input
          type="text"
          value={input}
          disabled={sending}
          onChange={(e) => setInput(e.target.value)}
          placeholder={`针对 ${assetLabel} 直接提问...`}
        />
        <button type="submit" disabled={sending || !input.trim()}>
          {sending ? '...' : '发送'}
        </button>
      </form>
      <ComplianceDisclaimer compact />
    </div>
  )
}
