import { fetchDiscoverNews, fetchRecommendRankings } from '@/api/market'
import { getDailyNewsSummaries } from '@/api/newsSummary'
import { fetchPolicyDocuments } from '@/api/policyDocuments'
import { getReportSources } from '@/api/reportGeneration'
import { Skeleton } from '@/components/ui'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { SingleAssetScope } from '../MarketAssetResearchView'

export function IntelFeedPanel({
  asset,
  onOpenNews,
  onOpenFactor,
  onOpenResearchFactor,
  onOpenPolicy,
  onOpenSummary,
  onAskAi,
}: {
  asset: SingleAssetScope
  onOpenNews: (newsId: number) => void
  onOpenFactor?: (factorId: number) => void
  onOpenResearchFactor?: (factorRef: string) => void
  onOpenPolicy?: (docId: number) => void
  onOpenSummary?: (taskId: number) => void
  onAskAi?: (prompt: string) => void
}) {
  const [subTab, setSubTab] = useState<'news' | 'hot' | 'policy' | 'reports' | 'summary'>('news')
  const [sortMode, setSortMode] = useState<'latest' | 'recommend'>('latest')
  const [hotTab, setHotTab] = useState<'news' | 'factor' | 'direction'>('news')
  const [hotDays, setHotDays] = useState<7 | 30>(7)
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
        asset_scope: asset,
        ...(effectiveDirection ? { direction: effectiveDirection } : {}),
      }),
    enabled: subTab === 'news',
    staleTime: 2 * 60 * 1000,
  })
  const hotQ = useQuery({
    queryKey: ['market-intel', 'recommend-rankings', hotDays, asset, 'multi_asset_v2'],
    queryFn: () => fetchRecommendRankings(hotDays, { asset_scope: asset }),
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
                {filteredNews.slice(0, newsVisibleCount).map((item) => {
                  const directionTag = item.direction === 'positive'
                    ? '利多'
                    : item.direction === 'negative'
                      ? '利空'
                      : item.direction === 'neutral'
                        ? '中性'
                        : item.direction_state === 'mixed'
                          ? '期限方向不同'
                          : item.direction_state === 'conflicted'
                            ? '方向有冲突'
                            : null
                  return (
                  <li key={item.id} className="tv-event-item">
                    <button type="button" className="tv-event-main-btn" onClick={() => onOpenNews(item.id)}>
                      <div className="tv-event-row-top">
                        {directionTag && <span className="tv-event-tag">{directionTag}</span>}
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
                  )
                })}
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
          <div className="tv-hot-controls">
            <div className="tv-intel-filter-row tv-hot-tabs">
              {(
                [
                  ['news', '新闻榜'],
                  ['factor', '因子榜'],
                  ['direction', '多空榜'],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={hotTab === key ? 'active' : ''}
                  onClick={() => setHotTab(key)}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="tv-intel-filter-row tv-hot-days" role="group" aria-label="热榜时间窗口">
              {([7, 30] as const).map((days) => (
                <button
                  key={days}
                  type="button"
                  className={hotDays === days ? 'active' : ''}
                  onClick={() => setHotDays(days)}
                >
                  近{days}天
                </button>
              ))}
            </div>
          </div>
          {hotQ.isLoading ? (
            <Skeleton height="200px" variant="rectangular" />
          ) : hotQ.isError || !hotQ.data ? (
            <div className="tv-empty-state">
              热榜暂不可用{' '}
              <button type="button" onClick={() => void hotQ.refetch()}>
                重试
              </button>
            </div>
          ) : hotTab === 'news' ? (
            (hotQ.data.top_news ?? []).length === 0 ? (
              <div className="tv-empty-state">
                近 {hotDays} 天暂无上榜新闻
                {hotDays === 7 && (
                  <button type="button" onClick={() => setHotDays(30)}>
                    查看近 30 天
                  </button>
                )}
              </div>
            ) : (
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
            )
          ) : hotTab === 'factor' ? (
            (hotQ.data.hot_factors ?? []).length === 0 ? (
              <div className="tv-empty-state">
                近 {hotDays} 天暂无活跃因子上榜
                {hotDays === 7 && (
                  <button type="button" onClick={() => setHotDays(30)}>
                    查看近 30 天
                  </button>
                )}
              </div>
            ) : (
              <ul className="tv-factor-rows">
                {(hotQ.data.hot_factors ?? []).slice(0, 10).map((f, idx) => {
                  const maxCnt = Math.max(...(hotQ.data?.hot_factors ?? []).map((x) => x.news_count), 1)
                  return (
                    <li key={f.id}>
                      <button type="button" className="tv-factor-pin-btn" onClick={() => f.factor_ref ? onOpenResearchFactor?.(f.factor_ref) : onOpenFactor?.(f.id)}>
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
            )
          ) : (() => {
            const positive = (hotQ.data.direction_board?.positive ?? []).slice(0, 5)
            const negative = (hotQ.data.direction_board?.negative ?? []).slice(0, 5)
            return (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {positive.length === 0 && negative.length === 0 && hotDays === 7 && (
                  <div className="tv-empty-state" style={{ padding: '14px 10px' }}>
                    近 7 天暂无带方向打分的多空上榜新闻
                    <button type="button" onClick={() => setHotDays(30)}>
                      切换近 30 天
                    </button>
                  </div>
                )}
                <div className="tv-subhead">
                  <span className="tone-up">利多 Top 5</span>
                  <span>{positive.length} 条</span>
                </div>
                {positive.length === 0 ? (
                  <p className="tv-inline-empty">近 {hotDays} 天暂无利多上榜新闻</p>
                ) : (
                  <ul className="tv-event-list">
                    {positive.map((item) => (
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
                )}
                <div className="tv-subhead">
                  <span className="tone-down">利空 Top 5</span>
                  <span>{negative.length} 条</span>
                </div>
                {negative.length === 0 ? (
                  <p className="tv-inline-empty">近 {hotDays} 天暂无利空上榜新闻</p>
                ) : (
                  <ul className="tv-event-list">
                    {negative.map((item) => (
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
                )}
              </div>
            )
          })()}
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
          ) : policyQ.isError ? (
            <div className="tv-empty-state">
              政策文件加载失败{' '}
              <button type="button" onClick={() => void policyQ.refetch()}>
                重试
              </button>
            </div>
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
          ) : reportsQ.isError ? (
            <div className="tv-empty-state">
              研报库加载失败{' '}
              <button type="button" onClick={() => void reportsQ.refetch()}>
                重试
              </button>
            </div>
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
          ) : summaryQ.isError ? (
            <div className="tv-empty-state">
              每日新闻总结加载失败{' '}
              <button type="button" onClick={() => void summaryQ.refetch()}>
                重试
              </button>
            </div>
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
