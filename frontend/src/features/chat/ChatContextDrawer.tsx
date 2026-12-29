import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ChatAttachmentPreview, ChatCitation, ChatEntity, getChatAttachmentPreview } from '@/api/chat'
import { fetchCreditSpreadOverview } from '@/api/creditSpread'
import { fetchFuturesOverview, fetchFuturesTrend } from '@/api/futures'
import { fetchMarketPanel, fetchNewsById } from '@/api/market'
import { fetchTreasurySpread } from '@/api/treasury'
import { formatNewsSummaryText } from '@/features/market/utils/newsDisplay'
import type {
  CreditSpreadOverview,
  FuturesOverviewResponse,
  FuturesTrendResponse,
  MarketPanelResponse,
  NewsItem,
  TreasurySpreadOverview,
} from '@/types'

export type ChatDrawerTarget =
  | { kind: 'news'; newsId: number; title?: string }
  | { kind: 'attachment'; conversationId: string; attachmentId: string; filename: string; locationHint?: string }
  | { kind: 'entity'; entity: ChatEntity }
  | { kind: 'web'; citation: ChatCitation }

interface ChatContextDrawerProps {
  target: ChatDrawerTarget
  onClose: () => void
  onAskFollowUp: (prompt: string) => void
}

type DrawerPayload =
  | { kind: 'news'; data: NewsItem }
  | { kind: 'attachment'; data: ChatAttachmentPreview }
  | { kind: 'web'; data: ChatCitation }
  | { kind: 'cn_gov_bond'; data: MarketPanelResponse }
  | { kind: 'credit_bond'; data: CreditSpreadOverview }
  | { kind: 'treasury_futures'; overview: FuturesOverviewResponse; trend: FuturesTrendResponse | null }
  | { kind: 'us_treasury'; data: TreasurySpreadOverview }

function termToCnLabel(term?: string | null): string {
  const normalized = (term || '10Y').toUpperCase()
  const map: Record<string, string> = {
    '3M': '3月',
    '6M': '6月',
    '1Y': '1年',
    '2Y': '2年',
    '3Y': '3年',
    '5Y': '5年',
    '7Y': '7年',
    '10Y': '10年',
    '30Y': '30年',
  }
  return map[normalized] || '10年'
}

function fmtBp(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  const sign = value > 0 ? '+' : ''
  return `${sign}${value.toFixed(2)} bp`
}

function fmtPct(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return `${value.toFixed(3)}%`
}

export function ChatContextDrawer({ target, onClose, onAskFollowUp }: ChatContextDrawerProps) {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [payload, setPayload] = useState<DrawerPayload | null>(null)
  const [reloadTick, setReloadTick] = useState(0)

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    setPayload(null)

    async function load() {
      if (target.kind === 'news') {
        const data = await fetchNewsById(target.newsId)
        if (!cancelled) setPayload({ kind: 'news', data })
        return
      }
      if (target.kind === 'attachment') {
        const data = await getChatAttachmentPreview(target.conversationId, target.attachmentId)
        if (!cancelled) setPayload({ kind: 'attachment', data })
        return
      }
      if (target.kind === 'web') {
        if (!cancelled) setPayload({ kind: 'web', data: target.citation })
        return
      }
      const { entity } = target
      if (entity.asset === 'cn_gov_bond') {
        const data = await fetchMarketPanel()
        if (!cancelled) setPayload({ kind: 'cn_gov_bond', data })
      } else if (entity.asset === 'credit_bond') {
        const data = await fetchCreditSpreadOverview(entity.term || '10Y')
        if (!cancelled) setPayload({ kind: 'credit_bond', data })
      } else if (entity.asset === 'treasury_futures') {
        const variety = entity.variety || 'T'
        const [overview, trend] = await Promise.all([
          fetchFuturesOverview(),
          fetchFuturesTrend(variety, 15).catch(() => null),
        ])
        if (!cancelled) setPayload({ kind: 'treasury_futures', overview, trend })
      } else if (entity.asset === 'us_treasury') {
        const data = await fetchTreasurySpread(entity.term || '10Y')
        if (!cancelled) setPayload({ kind: 'us_treasury', data })
      }
    }

    load()
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : '加载详情失败')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [target, reloadTick])

  const headerTitle =
    target.kind === 'news'
      ? `新闻原文 · #${target.newsId}`
      : target.kind === 'attachment'
        ? `文档原文 · ${target.filename}`
        : target.kind === 'web'
          ? `网页证据 · ${target.citation.publisher || '外部来源'}`
          : `资产详情 · ${target.entity.label}`

  return (
    <aside className="chat-context-drawer" aria-label={headerTitle}>
      <header className="chat-drawer-header">
        <div className="chat-drawer-title-wrap">
          <span className="chat-drawer-kicker">
            {target.kind === 'news'
              ? '新闻证据'
              : target.kind === 'attachment'
                ? '附件摘录'
                : target.kind === 'web'
                  ? '联网网页证据'
                  : '四资产详情'}
          </span>
          <strong title={headerTitle}>{headerTitle}</strong>
        </div>
        <button type="button" className="chat-drawer-close" aria-label="关闭右侧详情" onClick={onClose}>
          ×
        </button>
      </header>

      <div className="chat-drawer-body">
        {loading && <p className="chat-drawer-state">正在加载详情…</p>}

        {!loading && error && (
          <div className="chat-drawer-error" role="alert">
            <p>{error}</p>
            <button type="button" onClick={() => setReloadTick((tick) => tick + 1)}>
              重试
            </button>
          </div>
        )}

        {!loading && !error && payload?.kind === 'news' && (
          <div className="chat-drawer-section">
            <h3 className="chat-drawer-heading">{payload.data.title}</h3>
            <div className="chat-drawer-meta-row">
              {(payload.data.publisher || payload.data.source) && (
                <span>来源：{payload.data.publisher || payload.data.source}</span>
              )}
              {payload.data.publish_time && <span>发布：{payload.data.publish_time}</span>}
              {payload.data.direction && <span className="chat-drawer-badge">{payload.data.direction}</span>}
            </div>
            {formatNewsSummaryText(payload.data.reason, payload.data.summary) && (
              <div className="chat-drawer-card">
                <small>AI 分析摘要</small>
                <p>{formatNewsSummaryText(payload.data.reason, payload.data.summary)}</p>
              </div>
            )}
            <div className="chat-drawer-article">
              {payload.data.content || '该条新闻暂无正文内容。'}
            </div>
            <div className="chat-drawer-footer-actions">
              <Link to={`/news/${payload.data.id}`} className="chat-drawer-link">
                打开完整新闻页 →
              </Link>
              <button
                type="button"
                className="chat-drawer-action"
                onClick={() => onAskFollowUp(`请结合新闻「${payload.data.title}」（新闻ID：${payload.data.id}）进一步分析对债券市场的影响。`)}
              >
                继续追问
              </button>
            </div>
          </div>
        )}

        {!loading && !error && payload?.kind === 'attachment' && (
          <div className="chat-drawer-section">
            <div className="chat-drawer-meta-row">
              <span>{payload.data.original_filename}</span>
              {payload.data.page_count ? <span>共 {payload.data.page_count} 页</span> : null}
              <span>{payload.data.chunks.length} 个文本片段</span>
            </div>
            {payload.data.chunks.length === 0 ? (
              <p className="chat-drawer-state">该附件暂无可展示的解析文本。</p>
            ) : (
              <div className="chat-drawer-chunks">
                {payload.data.chunks.map((chunk) => {
                  const hint = target.kind === 'attachment' ? target.locationHint : undefined
                  const isHighlighted = Boolean(hint && chunk.source_location.includes(hint))
                  return (
                    <article
                      key={chunk.chunk_index}
                      className={'chat-drawer-chunk' + (isHighlighted ? ' is-highlighted' : '')}
                    >
                      <header>{chunk.source_location}</header>
                      <p>{chunk.content}</p>
                    </article>
                  )
                })}
              </div>
            )}
          </div>
        )}

        {!loading && !error && payload?.kind === 'cn_gov_bond' && (() => {
          const termLabel = termToCnLabel(target.kind === 'entity' ? target.entity.term : '10Y')
          const curves = payload.data.yields?.items || []
          const activePoint =
            curves.find((item) => item.label === termLabel || item.period === termLabel)
            || curves.find((item) => item.label === '10年' || item.period === '10Y')
            || curves[0]
          const spread10y2y = payload.data.yields?.spread_10y2y
          return (
            <div className="chat-drawer-section">
              <div className="chat-drawer-kpi-grid">
                <div className="chat-drawer-kpi">
                  <small>中国国债 {activePoint?.label || termLabel}</small>
                  <strong>{fmtPct(activePoint?.value)}</strong>
                  <span>日变动 {fmtBp(activePoint?.diff_bp)}</span>
                </div>
                <div className="chat-drawer-kpi">
                  <small>期限利差 10Y-2Y</small>
                  <strong>{spread10y2y ? `${spread10y2y.value.toFixed(2)}%` : '—'}</strong>
                  <span>数据日期：{payload.data.yields?.update_date || '—'}</span>
                </div>
              </div>
              {curves.length > 0 ? (
                <div className="chat-drawer-card">
                  <small>国债期限曲线快照（单位：%）</small>
                  <table className="chat-drawer-table">
                    <thead>
                      <tr>
                        <th>期限</th>
                        <th>收益率</th>
                        <th>日变动</th>
                      </tr>
                    </thead>
                    <tbody>
                      {curves.map((item) => (
                        <tr key={item.period} className={item.period === activePoint?.period ? 'is-active' : ''}>
                          <td>{item.label || item.period}</td>
                          <td>{fmtPct(item.value)}</td>
                          <td>{fmtBp(item.diff_bp)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="chat-drawer-state">暂无国债收益率曲线数据。</p>
              )}
              <div className="chat-drawer-footer-actions">
                <Link to="/info" className="chat-drawer-link">
                  查看市场数据 →
                </Link>
                <button
                  type="button"
                  className="chat-drawer-action"
                  onClick={() => onAskFollowUp(`请结合最新中国国债 ${activePoint?.label || termLabel} 收益率走势，分析近期驱动因素与风险点。`)}
                >
                  继续追问
                </button>
              </div>
            </div>
          )
        })()}

        {!loading && !error && payload?.kind === 'credit_bond' && (
          <div className="chat-drawer-section">
            <div className="chat-drawer-kpi-grid">
              <div className="chat-drawer-kpi">
                <small>整体信用利差（{payload.data.term}）</small>
                <strong>{payload.data.latest ? `${payload.data.latest.spread_bp.toFixed(1)} bp` : '—'}</strong>
                <span>{payload.data.percentile != null ? `历史分位 ${payload.data.percentile.toFixed(1)}%` : '整体曲线'}</span>
              </div>
              <div className="chat-drawer-kpi">
                <small>信用债 vs 同期限国债</small>
                <strong>{fmtPct(payload.data.latest?.credit)}</strong>
                <span>国债 {fmtPct(payload.data.latest?.gov)}</span>
              </div>
            </div>
            <div className="chat-drawer-note">
              数据源：中债中短期票据整体曲线与同期限国债（截至 {payload.data.latest?.date || '—'}）。
            </div>
            {payload.data.series?.length > 0 && (
              <div className="chat-drawer-card">
                <small>近 8 个交易日利差走势</small>
                <table className="chat-drawer-table">
                  <thead>
                    <tr>
                      <th>日期</th>
                      <th>信用债</th>
                      <th>国债</th>
                      <th>利差</th>
                    </tr>
                  </thead>
                  <tbody>
                    {payload.data.series.slice(-8).reverse().map((point) => (
                      <tr key={point.date}>
                        <td>{point.date}</td>
                        <td>{fmtPct(point.credit)}</td>
                        <td>{fmtPct(point.gov)}</td>
                        <td>{point.spread_bp.toFixed(1)} bp</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div className="chat-drawer-footer-actions">
              <Link to="/info?asset=credit" className="chat-drawer-link">
                打开信用债看板 →
              </Link>
              <button
                type="button"
                className="chat-drawer-action"
                onClick={() => onAskFollowUp(`请分析当前 ${payload.data.term} 整体信用利差的变化原因与性价比边界。`)}
              >
                继续追问
              </button>
            </div>
          </div>
        )}

        {!loading && !error && payload?.kind === 'treasury_futures' && (() => {
          const activeVariety = target.kind === 'entity' && target.entity.variety ? target.entity.variety : 'T'
          const cards = payload.overview.comparison || []
          const activeCard = cards.find((item) => item.variety === activeVariety) || cards[0]
          return (
            <div className="chat-drawer-section">
              <div className="chat-drawer-kpi-grid">
                <div className="chat-drawer-kpi">
                  <small>国债期货 {activeCard?.variety || activeVariety}（{activeCard?.label || '会员持仓'}）</small>
                  <strong>{activeCard?.ratio != null ? activeCard.ratio.toFixed(3) : '—'}</strong>
                  <span>会员多空比 · {payload.overview.trade_date || '—'}</span>
                </div>
                <div className="chat-drawer-kpi">
                  <small>前 20 会员多 / 空合计</small>
                  <strong>{activeCard ? `${activeCard.long_total.toLocaleString()}` : '—'}</strong>
                  <span>空头 {activeCard ? activeCard.short_total.toLocaleString() : '—'}</span>
                </div>
              </div>
              <div className="chat-drawer-note">
                数据源：中金所每日会员成交持仓排名（前 20 会员多空结构）。
              </div>
              {cards.length > 0 && (
                <div className="chat-drawer-card">
                  <small>四品种会员多空比对照</small>
                  <table className="chat-drawer-table">
                    <thead>
                      <tr>
                        <th>品种</th>
                        <th>多头</th>
                        <th>空头</th>
                        <th>多空比</th>
                      </tr>
                    </thead>
                    <tbody>
                      {cards.map((item) => (
                        <tr key={item.variety} className={item.variety === activeCard?.variety ? 'is-active' : ''}>
                          <td>{item.variety}</td>
                          <td>{item.long_total.toLocaleString()}</td>
                          <td>{item.short_total.toLocaleString()}</td>
                          <td>{item.ratio != null ? item.ratio.toFixed(3) : '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {payload.trend?.series && payload.trend.series.length > 0 && (
                <div className="chat-drawer-card">
                  <small>{activeVariety} 近期多空比趋势</small>
                  <table className="chat-drawer-table">
                    <thead>
                      <tr>
                        <th>交易日</th>
                        <th>多空比</th>
                        <th>多/空</th>
                      </tr>
                    </thead>
                    <tbody>
                      {payload.trend.series.slice(-6).reverse().map((row) => (
                        <tr key={row.date}>
                          <td>{row.date}</td>
                          <td>{row.ratio != null ? row.ratio.toFixed(3) : '—'}</td>
                          <td>{row.long_total.toLocaleString()} / {row.short_total.toLocaleString()}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <div className="chat-drawer-footer-actions">
                <Link to="/info?asset=futures" className="chat-drawer-link">
                  打开国债期货看板 →
                </Link>
                <button
                  type="button"
                  className="chat-drawer-action"
                  onClick={() => onAskFollowUp(`请结合国债期货 ${activeVariety} 最新会员多空比变化，分析机构情绪与现券传导。`)}
                >
                  继续追问
                </button>
              </div>
            </div>
          )
        })()}

        {!loading && !error && payload?.kind === 'us_treasury' && (
          <div className="chat-drawer-section">
            <div className="chat-drawer-kpi-grid">
              <div className="chat-drawer-kpi">
                <small>美债收益率（{payload.data.term}）</small>
                <strong>{fmtPct(payload.data.latest?.us)}</strong>
                <span>{payload.data.percentile != null ? `利差分位 ${payload.data.percentile.toFixed(1)}%` : '美国财政部口径'}</span>
              </div>
              <div className="chat-drawer-kpi">
                <small>中美利差（{payload.data.term}）</small>
                <strong>{payload.data.latest ? `${payload.data.latest.spread_bp.toFixed(1)} bp` : '—'}</strong>
                <span>中债 {fmtPct(payload.data.latest?.cn)}</span>
              </div>
            </div>
            <div className="chat-drawer-note">
              数据源：美国财政部官方收益率曲线（截至 {payload.data.latest?.date || '—'}），中美利差仅在双边共同交易日计算。
            </div>
            {payload.data.series?.length > 0 && (
              <div className="chat-drawer-card">
                <small>近期美债与中美利差走势</small>
                <table className="chat-drawer-table">
                  <thead>
                    <tr>
                      <th>日期</th>
                      <th>美债</th>
                      <th>中债</th>
                      <th>利差</th>
                    </tr>
                  </thead>
                  <tbody>
                    {payload.data.series.slice(-8).reverse().map((point) => (
                      <tr key={point.date}>
                        <td>{point.date}</td>
                        <td>{fmtPct(point.us)}</td>
                        <td>{fmtPct(point.cn)}</td>
                        <td>{point.spread_bp.toFixed(1)} bp</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div className="chat-drawer-footer-actions">
              <Link to="/info?asset=ust" className="chat-drawer-link">
                打开美债看板 →
              </Link>
              <button
                type="button"
                className="chat-drawer-action"
                onClick={() => onAskFollowUp(`请结合最新 ${payload.data.term} 美债收益率与中美利差变化，分析对中国国债的外部约束。`)}
              >
                继续追问
              </button>
            </div>
          </div>
        )}

        {!loading && !error && payload?.kind === 'web' && (
          <div className="chat-drawer-section">
            <h3 className="chat-drawer-article-title">{payload.data.title}</h3>
            <div className="chat-drawer-meta">
              <span>发布方：{payload.data.publisher || '未知'}</span>
              {payload.data.published_at && <span>发布时间：{payload.data.published_at}</span>}
              {payload.data.fetched_at && <span>检索时间：{payload.data.fetched_at}</span>}
            </div>
            <div className="chat-drawer-note">
              来源类型：外部联网检索（已由服务端校验为本次工具实际返回结果，不替代专业行情源）。
            </div>
            {payload.data.snippet && (
              <div className="chat-drawer-card">
                <small>检索摘要</small>
                <p className="chat-drawer-paragraph">{payload.data.snippet}</p>
              </div>
            )}
            <div className="chat-drawer-footer-actions">
              {(payload.data.url || payload.data.source_url) && (
                <a
                  href={payload.data.url || payload.data.source_url || '#'}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="chat-drawer-link"
                >
                  打开原始网页 ↗
                </a>
              )}
              <button
                type="button"
                className="chat-drawer-action"
                onClick={() => onAskFollowUp(`请结合外部来源「${payload.data.title}」进一步核查对债市的影响与反向证据。`)}
              >
                继续追问
              </button>
            </div>
          </div>
        )}
      </div>
    </aside>
  )
}
