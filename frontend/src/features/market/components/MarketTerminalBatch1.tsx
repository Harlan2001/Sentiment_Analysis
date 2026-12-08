import { FormEvent, useEffect, useRef, useState } from 'react'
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
import { createConversation, createResearchCard, sendMessage } from '@/api/chat'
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
    ['1Y', '3Y', '5Y', '7Y', '10Y', '30Y'].includes(row.period)
  )
  const futuresItems = futuresQ.data?.comparison ?? []

  return (
    <div className="tv-quotes-panel">
      {/* 中国国债 */}
      <div className="tv-quote-group">
        <button type="button" className="tv-quote-group-head" onClick={() => toggleGroup('cgb')}>
          <span>{collapsed.cgb ? '▸' : '▾'} 中国国债</span>
          <small>收益率 %</small>
        </button>
        {!collapsed.cgb && (
          <ul className="tv-quote-rows">
            {cgbItems.length === 0 ? (
              <li className="tv-quote-empty">加载中...</li>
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
          <small>bp</small>
        </button>
        {!collapsed.credit && (
          <ul className="tv-quote-rows">
            {['1Y', '2Y', '3Y', '5Y', '7Y', '10Y'].map((term) => {
              const isActive = activeAsset === 'credit' && activeTenor === term
              const latest10 = term === '10Y' ? creditQ.data?.latest?.spread_bp : null
              return (
                <li key={term}>
                  <button
                    type="button"
                    className={'tv-quote-row' + (isActive ? ' active' : '')}
                    onClick={() => onSelectInstrument('credit', { tenor: term })}
                  >
                    <span className="tv-quote-sym">信用利差 {term}</span>
                    <strong>{latest10 != null ? `${latest10.toFixed(1)}bp` : '查看'}</strong>
                    <em className="tone-flat">整体口径</em>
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
          <small>前20会员</small>
        </button>
        {!collapsed.futures && (
          <ul className="tv-quote-rows">
            {(['TS', 'TF', 'T', 'TL'] as const).map((code) => {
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
          <small>收益率 %</small>
        </button>
        {!collapsed.ust && (
          <ul className="tv-quote-rows">
            {['2Y', '10Y', '30Y'].map((term) => {
              const isActive = activeAsset === 'ust' && activeTenor === term
              const latest10 = term === '10Y' ? ustQ.data?.latest : null
              const curvePt = (ustQ.data?.curve ?? []).find((c) => c.term === term)
              const yieldVal = latest10 ? latest10.us : (curvePt?.value ?? null)
              return (
                <li key={term}>
                  <button
                    type="button"
                    className={'tv-quote-row' + (isActive ? ' active' : '')}
                    onClick={() => onSelectInstrument('ust', { tenor: term })}
                  >
                    <span className="tv-quote-sym">UST {term}</span>
                    <strong>{yieldVal != null ? `${yieldVal.toFixed(3)}%` : '查看'}</strong>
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
}: {
  asset: SingleAssetScope
  onOpenNews: (newsId: number) => void
  onOpenFactor?: (factorId: number) => void
  onOpenPolicy?: (docId: number) => void
  onOpenSummary?: (taskId: number) => void
}) {
  const [subTab, setSubTab] = useState<'news' | 'hot' | 'policy' | 'reports' | 'summary'>('news')
  const [sortMode, setSortMode] = useState<'latest' | 'recommend'>('latest')
  const [hotTab, setHotTab] = useState<'news' | 'factor' | 'direction'>('news')
  const [directionFilter, setDirectionFilter] = useState<'all' | 'positive' | 'negative'>('all')
  const [expandedReportId, setExpandedReportId] = useState<number | null>(null)

  const effectiveDirection = asset === 'cgb' && directionFilter !== 'all' ? directionFilter : undefined

  const newsQ = useQuery({
    queryKey: ['market-intel', 'news', asset, sortMode, effectiveDirection ?? 'all'],
    queryFn: () =>
      fetchDiscoverNews({
        page: 1,
        page_size: 16,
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
    queryFn: () => fetchPolicyDocuments(1, 10),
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

  const filteredNews = (newsQ.data?.items ?? []).filter((item) => {
    if (!effectiveDirection) return true
    return item.direction === effectiveDirection
  })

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
                  onClick={() => setSortMode(key)}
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
                    onClick={() => setDirectionFilter(key)}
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
            <ul className="tv-event-list">
              {filteredNews.slice(0, 10).map((item) => (
                <li key={item.id}>
                  <button type="button" onClick={() => onOpenNews(item.id)}>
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
                </li>
              ))}
            </ul>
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
                <li key={item.id}>
                  <button type="button" onClick={() => onOpenNews(item.id)}>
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
          ) : (policyQ.data?.items ?? []).length === 0 ? (
            <div className="tv-empty-state">暂无已解析政策文件</div>
          ) : (
            <ul className="tv-event-list">
              {(policyQ.data?.items ?? []).slice(0, 8).map((doc) => (
                <li key={doc.id}>
                  <button type="button" onClick={() => onOpenPolicy?.(doc.id)}>
                    <div className="tv-event-row-top">
                      <span className="tv-event-tag">{doc.issuer || '政策文件'}</span>
                      <time>{(doc.publish_date || doc.created_at || '').slice(0, 10)}</time>
                    </div>
                    <strong>{doc.title}</strong>
                  </button>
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
          ) : (reportsQ.data?.items ?? []).length === 0 ? (
            <div className="tv-empty-state">暂无已解析研报</div>
          ) : (
            <ul className="tv-event-list">
              {(reportsQ.data?.items ?? []).slice(0, 8).map((rep) => {
                const open = expandedReportId === rep.id
                return (
                  <li key={rep.id}>
                    <button type="button" onClick={() => setExpandedReportId(open ? null : rep.id)}>
                      <div className="tv-event-row-top">
                        <span className="tv-event-tag">{rep.institution || '研报'}</span>
                        <time>{(rep.publish_date || '').slice(0, 10)}</time>
                      </div>
                      <strong>{rep.title}</strong>
                      {open && (rep.ai_summary || rep.ai_market_view) && (
                        <small className="tv-report-excerpt">{rep.ai_summary || rep.ai_market_view}</small>
                      )}
                    </button>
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
          ) : (summaryQ.data?.items ?? []).length === 0 ? (
            <div className="tv-empty-state">暂无新闻总结任务</div>
          ) : (
            <ul className="tv-event-list">
              {(summaryQ.data?.items ?? []).slice(0, 6).map((task) => (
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

/* ── 3. 看板内直接流式 AI 对话（无需离开图表） ───────────────────── */

interface InlineMsg {
  id: string
  role: 'user' | 'assistant'
  content: string
  status?: 'streaming' | 'done' | 'error'
  toolHint?: string
  savedCard?: boolean
}

export function InlineAiDock({
  assetKey,
  assetLabel,
  tenor,
  metricLabel,
  asOf,
  externalPrompt,
  onExternalPromptConsumed,
}: {
  assetKey: SingleAssetScope
  assetLabel: string
  tenor?: string
  metricLabel: string
  asOf: string
  externalPrompt?: { id: number; text: string } | null
  onExternalPromptConsumed?: () => void
}) {
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState<InlineMsg[]>([])
  const [sending, setSending] = useState(false)
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [savingId, setSavingId] = useState<string | null>(null)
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
    const displayText = alreadyHasContext ? trimmed.replace(/^\[研究上下文[^\]]*\]\s*/, '') : trimmed
    const userMsgId = `u-${Date.now()}`
    const asstMsgId = `a-${Date.now() + 1}`
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: 'user', content: displayText, status: 'done' },
      { id: asstMsgId, role: 'assistant', content: '', status: 'streaming', toolHint: '正在连接投研助手...' },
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
                ? { ...m, content: ev.data.message.content || m.content, status: 'done', toolHint: undefined }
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

  const handleSaveCard = async (msg: InlineMsg) => {
    if (!msg.content || savingId) return
    setSavingId(msg.id)
    try {
      await createResearchCard({
        title: `${assetLabel}${tenor ? ` ${tenor}` : ''} 看板研判`,
        conclusion_markdown: msg.content,
        asset_key: assetKey,
        asset_label: assetLabel,
        date_range: asOf,
        conversation_id: conversationId ?? undefined,
      })
      setMessages((prev) => prev.map((m) => (m.id === msg.id ? { ...m, savedCard: true } : m)))
    } finally {
      setSavingId(null)
    }
  }

  const quickPrompts = [
    `总结 ${assetLabel}${tenor ? ` ${tenor}` : ''} 近期核心驱动`,
    `当前 ${metricLabel} 处于什么历史位置？`,
    `结合最新政策和新闻，给下一步关注点`,
  ]

  const handleNewChat = () => {
    if (sending) return
    setMessages([])
    setConversationId(null)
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
            <p>不离开当前看板直接向 AI 提问，自动附带当前资产与指标上下文。</p>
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
              {m.role === 'assistant' && m.status === 'done' && m.content && (
                <div className="tv-inline-msg-actions">
                  <button
                    type="button"
                    disabled={m.savedCard || savingId === m.id}
                    onClick={() => void handleSaveCard(m)}
                  >
                    {m.savedCard ? '已存研究卡片' : savingId === m.id ? '保存中...' : '存为研究卡片'}
                  </button>
                </div>
              )}
            </div>
          ))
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
    </div>
  )
}
