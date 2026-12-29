/**
 * 新闻详情 — 固定三栏一页纸阅读视图
 * 左栏（固定）：核心结论 + 四资产影响 + 近期收益率走势
 * 中栏（固定加宽）：标题 + 带中文首行缩进的新闻正文
 * 右栏（固定）：因子传导明细 + AI 推导过程 + 相似历史新闻
 * 外层一屏定高不下滑，三栏各守其位、各自顺滑独立滚动，所有关键信息同时展露。
 */
import React, { useEffect, useId, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { fetchNewsById, fetchNewsYieldData, fetchSimilarNews } from '@/api/market'
import { useChartTheme } from '@/contexts/AppearanceContext'
import NewsContentBlocks from './NewsContentBlocks'
import { Loading } from '@/components/ui'
import { WatchlistAction } from './WatchlistAction'
import NewsAssetImpactSummary from './NewsAssetImpactSummary'
import EventImpactDetail from './EventImpactDetail'
import NewsAnalysisProcessPanel from './NewsAnalysisProcess'
import NewsResearchFactors from './NewsResearchFactors'
import NewsSynthesisPanel, { synthesisNeedsPolling, usesMultiAssetPipeline } from './NewsSynthesisPanel'
import ImportanceBadge from './ImportanceBadge'
import ResearchFactorDetailPanel from './ResearchFactorDetailPanel'
import { buildResearchUrl } from '../utils/researchContext'
import { formatNewsSummaryText } from '../utils/newsDisplay'
import type { AssetScope, SimilarNews, YieldPoint } from '@/types'
import './news-detail-onepage.css'

interface Props {
  newsId: number
  onClose: () => void
  onNewsClick: (newsId: number) => void
  closeLabel?: string
}

const CATEGORY_LABELS: Record<string, string> = {
  POLICY: '政策',
  LIQUIDITY: '资金',
  MACRO: '宏观',
  SUPPLY: '供给',
  SENTIMENT: '情绪',
  CREDIT: '信用',
  MARKET: '市场',
  OVERSEAS: '海外',
  INFLATION: '通胀',
  INDUSTRY: '行业',
  REGULATION: '监管',
  GLOBAL: '海外',
}

function formatDateTime(value?: string) {
  if (!value) return '时间未知'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(parsed)
}

function usableReason(value?: string | null): string | undefined {
  const cleaned = formatNewsSummaryText(value)
  return cleaned || undefined
}

function shortDate(value?: string): string {
  if (!value) return ''
  const match = value.match(/(\d{4})-(\d{2})-(\d{2})/)
  return match ? `${match[2]}-${match[3]}` : value.slice(0, 10)
}

function categoryName(cat?: string | null): string {
  if (!cat) return '其他'
  return CATEGORY_LABELS[cat.toUpperCase()] ?? cat
}

function directionMeta(value?: string | null): { label: string; tone: 'is-pos' | 'is-neg' | 'is-neu' } | null {
  const normalized = (value ?? '').toLowerCase()
  if (['positive', 'bullish', '利多'].includes(normalized)) return { label: '利多债市', tone: 'is-pos' }
  if (['negative', 'bearish', '利空'].includes(normalized)) return { label: '利空债市', tone: 'is-neg' }
  if (['neutral', '中性'].includes(normalized)) return { label: '影响中性', tone: 'is-neu' }
  return null
}

function MiniYieldSection({
  points,
  publishDate,
  periodLabel,
}: {
  points: YieldPoint[]
  publishDate?: string
  periodLabel?: string
}) {
  const gradId = useId()
  const chartTheme = useChartTheme()
  const [showAllDates, setShowAllDates] = useState(false)

  const parsed = useMemo(() => {
    return points
      .map((pt) => {
        const numeric = Number(pt.value)
        return Number.isFinite(numeric)
          ? { date: pt.date, rawValue: String(pt.value), value: numeric }
          : null
      })
      .filter((item): item is { date: string; rawValue: string; value: number } => item !== null)
      .sort((a, b) => a.date.localeCompare(b.date))
  }, [points])

  if (!parsed.length) {
    return <div className="news-rail-empty">暂无近期收益率数据</div>
  }

  const values = parsed.map((p) => p.value)
  const minVal = Math.min(...values)
  const maxVal = Math.max(...values)
  const range = maxVal - minVal || 0.01
  const first = parsed[0]
  const last = parsed[parsed.length - 1]
  const deltaBp = parsed.length >= 2 ? (last.value - first.value) * 100 : null
  const deltaTone = deltaBp == null || Math.abs(deltaBp) < 0.05 ? 'is-neu' : deltaBp > 0 ? 'is-pos' : 'is-neg'

  const pubKey = publishDate?.slice(0, 10)
  const pubIndex = pubKey ? parsed.findIndex((p) => p.date.slice(0, 10) === pubKey) : -1

  const svgW = 280
  const svgH = 96
  const padL = 6
  const padR = 6
  const padT = 12
  const padB = 22
  const plotW = svgW - padL - padR
  const plotH = svgH - padT - padB
  const toX = (i: number) => padL + (parsed.length === 1 ? plotW / 2 : (i / (parsed.length - 1)) * plotW)
  const toY = (v: number) => padT + plotH - ((v - minVal) / range) * plotH

  const linePoints = parsed.map((p, i) => `${toX(i).toFixed(1)},${toY(p.value).toFixed(1)}`).join(' ')
  const areaPoints = `${toX(0).toFixed(1)},${(padT + plotH).toFixed(1)} ${linePoints} ${toX(parsed.length - 1).toFixed(1)},${(padT + plotH).toFixed(1)}`

  const reversed = [...parsed].reverse()
  const visibleRows = showAllDates ? reversed : reversed.slice(0, 6)

  return (
    <div className="news-yield-panel">
      <div className="news-yield-kpi">
        <div className="news-yield-kpi-main">
          <span className="news-yield-kpi-label">中债 {periodLabel || '10年'}</span>
          <strong>{last.rawValue}%</strong>
          {deltaBp != null && (
            <em className={deltaTone}>
              {deltaBp > 0 ? '+' : ''}
              {deltaBp.toFixed(1)}bp
            </em>
          )}
        </div>
        <div className="news-yield-kpi-range">
          区间 {minVal.toFixed(3)}% ~ {maxVal.toFixed(3)}%
        </div>
      </div>

      {parsed.length >= 2 && (
        <div className="news-yield-chart-wrap">
          <svg
            className="news-yield-svg"
            viewBox={`0 0 ${svgW} ${svgH}`}
            role="img"
            aria-label={`近${parsed.length}日收益率走势`}
          >
            <defs>
              <linearGradient id={gradId} x1="0" x2="0" y1="0" y2="1">
                <stop offset="0%" stopColor={chartTheme.accent} stopOpacity="0.24" />
                <stop offset="100%" stopColor={chartTheme.accent} stopOpacity="0.02" />
              </linearGradient>
            </defs>
            {[0, 0.5, 1].map((ratio) => {
              const y = padT + plotH * ratio
              return (
                <line
                  key={ratio}
                  x1={padL}
                  x2={svgW - padR}
                  y1={y}
                  y2={y}
                  stroke={chartTheme.splitLine}
                  strokeWidth="1"
                  strokeDasharray="3 3"
                />
              )
            })}
            <polygon points={areaPoints} fill={`url(#${gradId})`} />
            <polyline
              points={linePoints}
              fill="none"
              stroke={chartTheme.accent}
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            {pubIndex >= 0 && (
              <g>
                <line
                  x1={toX(pubIndex)}
                  x2={toX(pubIndex)}
                  y1={padT - 4}
                  y2={padT + plotH}
                  stroke={chartTheme.secondary}
                  strokeWidth="1.2"
                  strokeDasharray="3 2"
                />
                <circle
                  cx={toX(pubIndex)}
                  cy={toY(parsed[pubIndex].value)}
                  r="3.8"
                  fill={chartTheme.surfaceBg}
                  stroke={chartTheme.secondary}
                  strokeWidth="2"
                />
              </g>
            )}
            <circle cx={toX(parsed.length - 1)} cy={toY(last.value)} r="3" fill={chartTheme.accent} />
            <text
              x={padL}
              y={svgH - 4}
              fill={chartTheme.axisLabel}
              fontSize={chartTheme.axisFontSize}
              textAnchor="start"
            >
              {shortDate(first.date)}
            </text>
            {pubIndex > 0 && pubIndex < parsed.length - 1 && (
              <text
                x={toX(pubIndex)}
                y={svgH - 4}
                fill={chartTheme.secondary}
                fontSize={chartTheme.axisFontSize}
                textAnchor="middle"
              >
                发布日
              </text>
            )}
            <text
              x={svgW - padR}
              y={svgH - 4}
              fill={chartTheme.axisLabel}
              fontSize={chartTheme.axisFontSize}
              textAnchor="end"
            >
              {shortDate(last.date)}
            </text>
          </svg>
        </div>
      )}

      <div className="news-yield-table">
        {visibleRows.map((pt) => {
          const isPub = Boolean(pubKey && pt.date.slice(0, 10) === pubKey)
          return (
            <div key={pt.date} className={`news-yield-row${isPub ? ' is-pub' : ''}`} title={`${pt.date}${isPub ? '（发布日）' : ''} · ${pt.rawValue}%`}>
              <span className="news-yield-row-date">
                {shortDate(pt.date)}
                {isPub && <span className="news-yield-pub-dot" aria-label="发布日" />}
              </span>
              <strong>{pt.rawValue}%</strong>
            </div>
          )
        })}
      </div>

      {reversed.length > 6 && (
        <button
          type="button"
          className="news-inline-expand-btn"
          onClick={() => setShowAllDates((prev) => !prev)}
        >
          {showAllDates ? '收起历史日期 ▴' : `展开全部 ${reversed.length} 个交易日 ▾`}
        </button>
      )}
    </div>
  )
}

const NewsDetailPanel: React.FC<Props> = ({ newsId, onClose, onNewsClick, closeLabel = '返回发现页' }) => {
  const [selectedAsset, setSelectedAsset] = useState<AssetScope | null>(null)
  const [selectedFactor, setSelectedFactor] = useState<string | null>(null)
  const [articleCollapsed, setArticleCollapsed] = useState(false)
  const [conclusionExpanded, setConclusionExpanded] = useState(false)
  const [showAllFactors, setShowAllFactors] = useState(false)
  const [expandedFactors, setExpandedFactors] = useState<Record<string, boolean>>({})

  useEffect(() => {
    setSelectedFactor(null)
    setSelectedAsset(null)
    setArticleCollapsed(false)
    setConclusionExpanded(false)
    setShowAllFactors(false)
    setExpandedFactors({})
  }, [newsId])

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (selectedFactor) setSelectedFactor(null)
        else onClose()
      }
    }
    document.addEventListener('keydown', h)
    return () => document.removeEventListener('keydown', h)
  }, [onClose, selectedFactor])

  const { data: detail, isLoading } = useQuery({
    queryKey: ['news', 'detail', newsId],
    queryFn: () => fetchNewsById(newsId),
    staleTime: 0,
    refetchInterval: (query) => {
      const news = query.state.data
      const pending = ['queued', 'analyzing'].includes(news?.factor_analysis?.status ?? '')
      return pending || synthesisNeedsPolling(news?.synthesis_analysis?.status) ? 3000 : false
    },
  })

  const { data: yieldData } = useQuery({
    queryKey: ['news', 'yield', newsId],
    queryFn: () => fetchNewsYieldData(newsId, '10年', 10, 10),
    staleTime: 0,
  })

  const { data: similar } = useQuery({
    queryKey: ['news', 'similar', newsId],
    queryFn: () => fetchSimilarNews(newsId),
    staleTime: 0,
  })

  const visibleYieldData = (yieldData?.data ?? []).slice(0, 12)
  const multiAsset = usesMultiAssetPipeline(detail?.publish_time)
  const blocks = detail?.content_blocks ?? []
  const factors = detail?.factors ?? []
  const stagesCount = Array.isArray(detail?.analysis_process?.stages) ? detail.analysis_process.stages.length : 0
  const similarList: SimilarNews[] = (similar ?? []).slice(0, 5)
  const conclusion = usableReason(detail?.reason)
  const isLongConclusion = Boolean(conclusion && conclusion.length > 108)
  const dirInfo = !multiAsset && directionMeta(detail?.direction)

  const factorSummaryBadge = useMemo(() => {
    if (!factors.length) return ''
    const pos = factors.filter((f: any) => f.direction === 'positive').length
    const neg = factors.filter((f: any) => f.direction === 'negative').length
    if (pos || neg) return `${factors.length} · ${pos}多${neg}空`
    return `${factors.length}个`
  }, [factors])

  const displayedFactors = showAllFactors ? factors : factors.slice(0, 3)

  const handleSelectAsset = (asset: AssetScope) => {
    setSelectedAsset((prev) => (prev === asset ? null : asset))
  }

  if (selectedFactor) {
    return (
      <ResearchFactorDetailPanel
        factorId={selectedFactor}
        onClose={() => setSelectedFactor(null)}
        onNavigateContext={(pathname, context) => window.location.assign(buildResearchUrl(pathname, context))}
      />
    )
  }

  const askPrompt = detail
    ? `请帮我深度解读新闻《${detail.title}》对利率债、信用债及国债期货的影响逻辑与关键风险点。`
    : ''

  return (
    <div className="news-onepage" data-testid="news-onepage-panel">
      {/* 极简顶部导航条 */}
      <header className="news-onepage-topbar">
        <button type="button" onClick={onClose} className="news-onepage-back">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path strokeLinecap="round" strokeLinejoin="round" d="M19 12H5m0 0l7 7m-7-7l7-7" />
          </svg>
          {closeLabel}
        </button>

        {detail && articleCollapsed && (
          <h1 className="news-onepage-collapsed-title" title={detail.title}>
            {detail.title}
          </h1>
        )}

        {detail && (
          <div className="news-onepage-topbar-actions">
            <button
              type="button"
              className={`news-onepage-action-btn${articleCollapsed ? ' is-accent' : ''}`}
              aria-expanded={!articleCollapsed}
              onClick={() => setArticleCollapsed((prev) => !prev)}
              title={articleCollapsed ? '恢复三栏正文阅读视图' : '收起正文，为左右研判与行情栏提供更大空间'}
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                {articleCollapsed ? (
                  <path strokeLinecap="round" strokeLinejoin="round" d="M4 6h16M4 12h16M4 18h10" />
                ) : (
                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 3v18M15 3v18M4 12h2m12 0h2" />
                )}
              </svg>
              {articleCollapsed ? '展开正文' : '收起正文'}
            </button>
            <WatchlistAction
              objectType="news"
              objectId={String(detail.id)}
              title={detail.title}
              sourceUrl={`/news/${detail.id}`}
            />
            <Link to={`/chat?q=${encodeURIComponent(askPrompt)}`} className="news-onepage-action-btn is-accent">
              ✦ 问 AI 解读
            </Link>
          </div>
        )}
      </header>

      {/* 固定三栏主体：左定调行情 · 中加宽正文（可收起腾出空间） · 右归因参照 */}
      <div className="news-onepage-body">
        {isLoading ? (
          <div className="news-onepage-loading">
            <Loading text="加载中..." />
          </div>
        ) : detail ? (
          <div className={`news-fixed-grid${articleCollapsed ? ' is-article-collapsed' : ''}`}>
            {/* 左栏（固定）：核心结论 · 四资产影响 · 近期收益率走势 */}
            <aside className="news-col news-col-left" aria-label="核心结论与行情定调">
              {multiAsset ? (
                <NewsSynthesisPanel
                  result={detail.multi_asset_synthesis}
                  analysis={detail.synthesis_analysis}
                  factors={detail.research_factors}
                  onSelectAsset={setSelectedAsset}
                  onSelectFactor={setSelectedFactor}
                />
              ) : (
                <section className="news-rail-block" aria-label="核心分析结论">
                  <div className="news-rail-head">
                    <h2>核心结论</h2>
                    {detail.horizon && <span className="news-rail-tag">{detail.horizon}</span>}
                  </div>
                  {conclusion ? (
                    <>
                      <div className={`news-conclusion-box${!conclusionExpanded && isLongConclusion ? ' is-clamped' : ''}`}>
                        <p>{conclusion}</p>
                      </div>
                      {isLongConclusion && (
                        <button
                          type="button"
                          className="news-inline-expand-btn"
                          onClick={() => setConclusionExpanded((prev) => !prev)}
                        >
                          {conclusionExpanded ? '收起结论 ▴' : '展开完整结论 ▾'}
                        </button>
                      )}
                    </>
                  ) : (
                    <p className="news-rail-empty">暂无 AI 综合结论摘要</p>
                  )}
                </section>
              )}

              <section className="news-rail-block" aria-label="四资产影响">
                <div className="news-rail-head">
                  <h2>四资产影响</h2>
                  {selectedAsset ? (
                    <button
                      type="button"
                      className="news-rail-link-btn"
                      onClick={() => setSelectedAsset(null)}
                    >
                      ← 返回总览
                    </button>
                  ) : (
                    <span className="news-rail-hint">点击查看明细</span>
                  )}
                </div>
                <NewsAssetImpactSummary
                  news={detail}
                  compact
                  selectedAsset={selectedAsset}
                  onSelect={handleSelectAsset}
                />
                {selectedAsset && (
                  <div className="news-asset-detail-inline">
                    <EventImpactDetail news={detail} asset={selectedAsset} onClose={() => setSelectedAsset(null)} />
                  </div>
                )}
              </section>

              <section className="news-rail-block" aria-label="新闻重要性">
                <div className="news-rail-head">
                  <h2>综合重要性</h2>
                  <ImportanceBadge score={detail.importance_score} mode="static" scoreVersion={detail.score_version} scoreStatus={detail.score_status} />
                </div>
                {detail.score_details && (
                  <details className="news-process-step">
                    <summary className="news-process-summary">
                      <span className="news-process-step-title">查看各资产组依据</span>
                      <span className="news-process-step-caret" aria-hidden="true">▸</span>
                    </summary>
                    <div className="news-process-step-body news-importance-details">
                      {Object.entries(detail.score_details.asset_components).map(([scope, group]) => group && (
                        <p key={scope}>
                          {({ cgb: '中国国债', credit: '信用债', futures: '国债期货', ust: '美债' } as Record<string, string>)[scope]}：{group.score.toFixed(1)} 分，{group.asset_factor_count} 个合格因子
                        </p>
                      ))}
                    </div>
                  </details>
                )}
              </section>

              {!multiAsset && (
                <section className="news-rail-block" aria-label="近期收益率走势">
                  <div className="news-rail-head">
                    <h2>近期收益率走势</h2>
                    {visibleYieldData.length > 0 && (
                      <span className="news-rail-tag">近{visibleYieldData.length}日</span>
                    )}
                  </div>
                  <MiniYieldSection
                    points={visibleYieldData}
                    publishDate={yieldData?.publish_date || detail.publish_time}
                    periodLabel={yieldData?.period || '10年'}
                  />
                </section>
              )}
            </aside>

            {/* 中栏（固定加宽）：标题与新闻正文（默认展开，可收起为按钮以扩展左右两栏空间） */}
            {!articleCollapsed && (
              <article className="news-col news-col-center" aria-label="新闻正文">
                <div className="news-article-inner">
                  <header className="news-article-header">
                    <h1 className="news-article-title">{detail.title}</h1>
                    <div className="news-article-meta">
                      {dirInfo && <span className={`news-article-dir ${dirInfo.tone}`}>{dirInfo.label}</span>}
                      {!multiAsset && detail.horizon && <span className="news-article-chip">{detail.horizon}视角</span>}
                      <span>{detail.source}</span>
                      <span aria-hidden="true">·</span>
                      <time>{formatDateTime(detail.publish_time)}</time>
                    </div>
                  </header>

                  <div className="news-article-content">
                    {blocks.length > 0 ? (
                      <NewsContentBlocks blocks={blocks} indent />
                    ) : (
                      <div className="news-rail-empty">暂无正文内容</div>
                    )}
                  </div>
                </div>
              </article>
            )}

            {/* 右栏（固定）：多资产因子关联/因子传导 · 近期收益率/AI推导 · 相似历史新闻 */}
            <aside className="news-col news-col-right" aria-label="深度归因与历史参照">
              <NewsResearchFactors
                items={detail.research_factors}
                analysis={detail.factor_analysis}
                onSelect={setSelectedFactor}
              />
              {multiAsset && (
                <section className="news-rail-block" aria-label="近期收益率走势">
                  <div className="news-rail-head">
                    <h2>近期收益率走势</h2>
                    {visibleYieldData.length > 0 && (
                      <span className="news-rail-tag">近{visibleYieldData.length}日</span>
                    )}
                  </div>
                  <MiniYieldSection
                    points={visibleYieldData}
                    publishDate={yieldData?.publish_date || detail.publish_time}
                    periodLabel={yieldData?.period || '10年'}
                  />
                </section>
              )}
              {!multiAsset && (
                <section className="news-rail-block" aria-label="因子传导明细">
                  <div className="news-rail-head">
                    <h2>因子传导明细</h2>
                    {factorSummaryBadge && <span className="news-rail-tag">{factorSummaryBadge}</span>}
                  </div>
                  {factors.length > 0 ? (
                    <>
                      <div className="news-factor-list">
                        {displayedFactors.map((f: any) => {
                          const factorKey = String(f.code || f.name)
                          const isExpanded = Boolean(expandedFactors[factorKey])
                          const factorDirection =
                            f.direction === 'positive' ? '利多' : f.direction === 'negative' ? '利空' : '中性'
                          const tone =
                            f.direction === 'positive' ? 'is-pos' : f.direction === 'negative' ? 'is-neg' : 'is-neu'
                          return (
                            <div
                              key={factorKey}
                              className={`news-factor-card${f.driver ? ' is-clickable' : ''}`}
                              onClick={
                                f.driver
                                  ? () => setExpandedFactors((prev) => ({ ...prev, [factorKey]: !prev[factorKey] }))
                                  : undefined
                              }
                              title={f.driver ? (isExpanded ? '点击收起传导说明' : '点击展开完整传导说明') : undefined}
                            >
                              <div className="news-factor-card-head">
                                <strong>{f.name || f.code}</strong>
                                <span className="news-factor-cat">{categoryName(f.category)}</span>
                                <span className={`news-factor-dir ${tone}`}>{factorDirection}</span>
                              </div>
                              {f.driver && (
                                <p className={`news-factor-driver${isExpanded ? ' is-expanded' : ''}`}>{f.driver}</p>
                              )}
                            </div>
                          )
                        })}
                      </div>
                      {factors.length > 3 && (
                        <button
                          type="button"
                          className="news-inline-expand-btn"
                          onClick={() => setShowAllFactors((prev) => !prev)}
                        >
                          {showAllFactors ? '收起部分因子 ▴' : `展开其余 ${factors.length - 3} 个因子 ▾`}
                        </button>
                      )}
                    </>
                  ) : (
                    <p className="news-rail-empty">暂无关联因子传导明细</p>
                  )}
                </section>
              )}

              {!multiAsset && (
                <section className="news-rail-block" aria-label="AI 推导过程">
                  <div className="news-rail-head">
                    <h2>AI 推导过程</h2>
                    {stagesCount > 0 && <span className="news-rail-tag">{stagesCount} 步</span>}
                  </div>
                  {stagesCount > 0 ? (
                    <NewsAnalysisProcessPanel
                      reason={detail.reason}
                      horizon={detail.horizon}
                      process={detail.analysis_process}
                      hideConclusion
                      bare
                    />
                  ) : (
                    <p className="news-rail-empty">暂无 AI 推导过程明细</p>
                  )}
                </section>
              )}

              <section className="news-rail-block" aria-label="相似历史新闻">
                <div className="news-rail-head">
                  <h2>相似历史新闻</h2>
                  {similarList.length > 0 && <span className="news-rail-tag">{similarList.length} 条</span>}
                </div>
                {similarList.length > 0 ? (
                  <div className="news-similar-list">
                    {similarList.map((s) => (
                      <button
                        type="button"
                        key={s.news_id}
                        onClick={() => onNewsClick(s.news_id)}
                        className="news-similar-item"
                      >
                        <span className="news-similar-item-title">{s.title}</span>
                        {typeof s.score === 'number' && Number.isFinite(s.score) && s.score > 0 && (
                          <span className="news-similar-item-meta">
                            <span>相似度 {s.score <= 1 ? `${Math.round(s.score * 100)}%` : s.score.toFixed(2)}</span>
                            <span>查看 →</span>
                          </span>
                        )}
                      </button>
                    ))}
                  </div>
                ) : (
                  <p className="news-rail-empty">暂无相似历史新闻</p>
                )}
              </section>
            </aside>
          </div>
        ) : (
          <div className="news-rail-empty">新闻数据不可用</div>
        )}
      </div>
    </div>
  )
}

export default NewsDetailPanel
