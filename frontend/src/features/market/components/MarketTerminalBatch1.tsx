import { FormEvent, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { fetchDiscoverNews, fetchMarketPanel } from '@/api/market'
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

export type IndicatorKey = 'ma5' | 'ma20' | 'ma60' | 'percentiles'

export type CompareSymbolKey =
  | ''
  | 'cgb:10Y'
  | 'cgb:30Y'
  | 'credit:10Y'
  | 'futures:T'
  | 'ust:10Y'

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
  const sorted = values
    .filter((v): v is number => v !== null && Number.isFinite(v))
    .sort((a, b) => a - b)
  if (sorted.length < 4) return null
  const pick = (q: number) => sorted[Math.min(sorted.length - 1, Math.floor(q * (sorted.length - 1)))]
  return { p25: pick(0.25), p50: pick(0.5), p75: pick(0.75) }
}

export function alignCompareSeries(
  baseDates: string[],
  compareDates: string[],
  compareValues: Array<number | null>,
  asOfYear: string,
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
    ['1Y', '3Y', '5Y', '7Y', '10Y', '30Y'].includes(row.period),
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
            {['1Y', '3Y', '5Y', '10Y'].map((term) => {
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
              return (
                <li key={term}>
                  <button
                    type="button"
                    className={'tv-quote-row' + (isActive ? ' active' : '')}
                    onClick={() => onSelectInstrument('ust', { tenor: term })}
                  >
                    <span className="tv-quote-sym">UST {term}</span>
                    <strong>{latest10 ? `${latest10.us.toFixed(3)}%` : '查看'}</strong>
                    <em className="tone-flat">
                      {latest10 ? `利差 ${latest10.spread_bp.toFixed(0)}bp` : '双边对齐'}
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
}: {
  asset: SingleAssetScope
  onOpenNews: (newsId: number) => void
}) {
  const [subTab, setSubTab] = useState<'news' | 'policy' | 'reports' | 'summary'>('news')
  const [directionFilter, setDirectionFilter] = useState<'all' | 'positive' | 'negative'>('all')
  const [expandedReportId, setExpandedReportId] = useState<number | null>(null)

  const newsQ = useQuery({
    queryKey: ['market-intel', 'news', asset],
    queryFn: () => fetchDiscoverNews({ page: 1, page_size: 16, sort: 'latest' }),
    enabled: subTab === 'news',
    staleTime: 2 * 60 * 1000,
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
    if (directionFilter === 'all') return true
    return item.direction === directionFilter
  })

  return (
    <div className="tv-inspector-section">
      <div className="tv-intel-subtabs" role="tablist" aria-label="资讯与投研来源">
        {(
          [
            ['news', '快讯'],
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
          {asset === 'cgb' && (
            <div className="tv-intel-filter-row">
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
          {asset !== 'cgb' && (
            <p className="tv-scope-hint">
              以下为公共债市事件，不直接等同于当前资产的方向标签。
            </p>
          )}
          {newsQ.isLoading ? (
            <Skeleton height="220px" variant="rectangular" />
          ) : newsQ.isError ? (
            <div className="tv-empty-state">
              动态加载失败 <button type="button" onClick={() => void newsQ.refetch()}>重试</button>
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
            <ul className="tv-link-list">
              {(policyQ.data?.items ?? []).slice(0, 8).map((doc) => (
                <li key={doc.id}>
                  <Link to={`/computer/policy/${doc.id}`}>
                    <strong>{doc.title}</strong>
                    <span>
                      {doc.issuer || '政策文件'} · {(doc.publish_date || doc.created_at || '').slice(0, 10)}
                    </span>
                  </Link>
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
                    <button
                      type="button"
                      onClick={() => setExpandedReportId(open ? null : rep.id)}
                    >
                      <div className="tv-event-row-top">
                        <span className="tv-event-tag">{rep.institution || '研报'}</span>
                        <time>{(rep.publish_date || '').slice(0, 10)}</time>
                      </div>
                      <strong>{rep.title}</strong>
                      {open && (rep.ai_summary || rep.ai_market_view) && (
                        <small className="tv-report-excerpt">
                          {rep.ai_summary || rep.ai_market_view}
                        </small>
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
            <ul className="tv-link-list">
              {(summaryQ.data?.items ?? []).slice(0, 6).map((task) => (
                <li key={task.id}>
                  <Link to={`/computer/news/${task.id}`}>
                    <strong>
                      {task.start_date === task.end_date
                        ? `${task.start_date} 债市日报`
                        : `${task.start_date} ~ ${task.end_date} 总结`}
                    </strong>
                    <span>
                      {task.news_count} 条资讯 · {task.focus || '综合复盘'}
                    </span>
                  </Link>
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
}: {
  assetKey: SingleAssetScope
  assetLabel: string
  tenor?: string
  metricLabel: string
  asOf: string
}) {
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState<InlineMsg[]>([])
  const [sending, setSending] = useState(false)
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [savingId, setSavingId] = useState<string | null>(null)
  const convIdRef = useRef<string | null>(null)

  const sendQuestion = async (question: string) => {
    const trimmed = question.trim()
    if (!trimmed || sending) return

    setSending(true)
    setInput('')
    const userMsgId = `u-${Date.now()}`
    const asstMsgId = `a-${Date.now() + 1}`
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: 'user', content: trimmed, status: 'done' },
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
      const ctx = `[研究上下文 | 资产：${assetLabel}${tenor ? ` · ${tenor}` : ''} | 指标：${metricLabel} | 数据截至：${asOf}]`
      await sendMessage(cid, `${ctx}\n${trimmed}`, `mkt-${Date.now()}`, (ev) => {
        if (ev.event === 'assistant.thinking') {
          const hint = ev.data.tool_name ? `正在调用 ${ev.data.tool_name}...` : '正在分析...'
          setMessages((prev) => prev.map((m) => (m.id === asstMsgId ? { ...m, toolHint: hint } : m)))
        } else if (ev.event === 'assistant.delta') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId ? { ...m, content: m.content + ev.data.delta, toolHint: undefined } : m,
            ),
          )
        } else if (ev.event === 'assistant.completed') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId
                ? { ...m, content: ev.data.message.content || m.content, status: 'done', toolHint: undefined }
                : m,
            ),
          )
        } else if (ev.event === 'assistant.failed') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId
                ? { ...m, content: ev.data.error?.message || '生成失败', status: 'error', toolHint: undefined }
                : m,
            ),
          )
        }
      })
      setMessages((prev) =>
        prev.map((m) => (m.id === asstMsgId && m.status === 'streaming' ? { ...m, status: 'done', toolHint: undefined } : m)),
      )
    } catch (err) {
      const msg = err instanceof Error ? err.message : '发送失败，请稍后重试'
      setMessages((prev) =>
        prev.map((m) => (m.id === asstMsgId ? { ...m, content: msg, status: 'error', toolHint: undefined } : m)),
      )
    } finally {
      setSending(false)
    }
  }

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

  return (
    <div className="tv-inline-ai">
      <div className="tv-inline-ai-head">
        <span>上下文：{assetLabel}{tenor ? ` · ${tenor}` : ''}</span>
        {conversationId && (
          <Link to={`/chat/${conversationId}`}>全屏对话 ↗</Link>
        )}
      </div>

      <div className="tv-inline-ai-thread">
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
                {m.content || (m.toolHint ? <em className="tv-inline-hint">{m.toolHint}</em> : '...')}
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
