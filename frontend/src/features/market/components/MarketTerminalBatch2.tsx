import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { fetchAllFactors, fetchResearchFactors, fetchReturnsCalendar, type FactorDefinition } from '@/api/market'
import { Skeleton } from '@/components/ui'
import type { SingleAssetScope } from './MarketAssetResearchView'
import { TerminalWatchlistBtn } from './MarketResearchAnalysis'

const CATEGORY_LABELS: Record<string, string> = {
  ALL: '全部类别',
  LIQUIDITY: '货币流动性',
  POLICY: '政策监管',
  MACRO: '经济增长',
  RISK: '债券供需',
  INDUSTRY: '债券供需',
  CREDIT: '信用风险',
  MARKET: '市场交易',
  GLOBAL: '海外市场',
  SENTIMENT: '情绪风险',
}

const ASSET_LABELS: Record<string, string> = {
  cgb: '中国国债',
  credit: '信用债',
  futures: '国债期货',
  ust: '美债',
}

const STATUS_LABELS: Record<string, string> = {
  candidate: '候选',
  reviewing: '审核中',
  active: '正式',
  dormant: '休眠',
  watch: '观察',
  paused: '暂停',
  merged: '合并',
  rejected: '拒绝',
  retired: '退休',
}

function FactorMiniTrend({ values }: { values?: number[] }) {
  if (!values || values.length < 2 || values.every((v) => v === 0)) {
    return <span className="tv-mini-spark-empty">—</span>
  }
  const max = Math.max(...values, 1)
  const min = Math.min(...values, 0)
  const range = max - min || 1
  const coords = values.map((value, index) => ({
    x: index * (80 / Math.max(values.length - 1, 1)),
    y: 20 - ((value - min) / range) * 16,
  }))
  const clampY = (y: number) => Math.max(2, Math.min(22, y))
  let path = `M ${coords[0].x.toFixed(1)} ${coords[0].y.toFixed(1)}`
  for (let i = 0; i < coords.length - 1; i += 1) {
    const p0 = coords[i - 1] || coords[i]
    const p1 = coords[i]
    const p2 = coords[i + 1]
    const p3 = coords[i + 2] || p2
    const c1x = p1.x + (p2.x - p0.x) / 6
    const c1y = clampY(p1.y + (p2.y - p0.y) / 6)
    const c2x = p2.x - (p3.x - p1.x) / 6
    const c2y = clampY(p2.y - (p3.y - p1.y) / 6)
    path += ` C ${c1x.toFixed(1)} ${c1y.toFixed(1)}, ${c2x.toFixed(1)} ${c2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`
  }
  return (
    <svg
      className="tv-mini-spark"
      viewBox="0 0 80 24"
      preserveAspectRatio="none"
      aria-label={`近7日活跃度：${values.join('、')}`}
    >
      <path d={path} />
    </svg>
  )
}

function formatFactorUpdated(value: string | null | undefined): string {
  if (!value) return '暂无事件'
  const date = new Date(value.replace(' ', 'T'))
  if (Number.isNaN(date.getTime())) return value.slice(0, 10)
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

/* ── 1. 底部 Dock：四资产研究因子筛选器（Screener） ─────────────────── */

export function FactorScreenerPane({
  asset = 'cgb',
  pinnedFactorId,
  onPinFactor,
  onOpenFactor,
  onOpenResearchFactor,
}: {
  asset?: SingleAssetScope
  pinnedFactorId: number | null
  onPinFactor: (id: number, name: string) => void
  onOpenFactor: (id: number) => void
  onOpenResearchFactor?: (id: string) => void
}) {
  const [assetFilter, setAssetFilter] = useState<'ALL' | SingleAssetScope>(asset)
  const [scopeFilter, setScopeFilter] = useState<'ALL' | 'public' | 'asset_specific'>('ALL')
  const [category, setCategory] = useState('ALL')
  const [direction, setDirection] = useState<'ALL' | '利多' | '利空' | '中性'>('ALL')
  const [keyword, setKeyword] = useState('')
  const [page, setPage] = useState(1)
  const PAGE_SIZE = 10

  useEffect(() => {
    setAssetFilter(asset)
    setPage(1)
  }, [asset])

  const factorsQ = useQuery({
    queryKey: ['research-factors'],
    queryFn: () => fetchResearchFactors(),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  // /sapi/research-factors 仅返回 P3 元数据与活跃度，不含 current_direction；
  // 合并 /sapi/factors 的近30日多空方向统计，确保 利多/利空/中性 筛选准确可用。
  const legacyDirQ = useQuery({
    queryKey: ['market-terminal', 'all-factors'],
    queryFn: fetchAllFactors,
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  const allFactors = useMemo<FactorDefinition[]>(() => {
    const legacyList = legacyDirQ.data?.factors ?? []
    const legacyById = new Map<string, FactorDefinition>()
    const legacyByCode = new Map<string, FactorDefinition>()
    for (const item of legacyList) {
      legacyById.set(String(item.id), item)
      if (item.code) legacyByCode.set(item.code, item)
    }

    const baseList = (factorsQ.data?.factors ?? []).length > 0 ? (factorsQ.data?.factors ?? []) : legacyList

    return baseList.map((raw) => {
      const legacy = legacyById.get(String(raw.id)) ?? (raw.code ? legacyByCode.get(raw.code) : undefined)
      const activity30d = Number(raw.activity_30d ?? raw.recent_news_count ?? legacy?.activity_30d ?? 0)
      const pos = Number(raw.positive_count ?? legacy?.positive_count ?? 0)
      const neg = Number(raw.negative_count ?? legacy?.negative_count ?? 0)
      const neu = Number(raw.neutral_count ?? legacy?.neutral_count ?? 0)
      const computedDir: FactorDefinition['current_direction'] =
        raw.current_direction || legacy?.current_direction || (pos > neg ? '利多' : neg > pos ? '利空' : '中性')
      return {
        ...raw,
        activity_7d: Number(raw.activity_7d ?? legacy?.activity_7d ?? 0),
        activity_30d: activity30d,
        activity_365d: Number(raw.activity_365d ?? raw.news_count ?? legacy?.activity_365d ?? 0),
        positive_count: pos,
        negative_count: neg,
        neutral_count: neu,
        current_direction: computedDir,
        heat_level: raw.heat_level || legacy?.heat_level || (activity30d >= 20 ? '高' : activity30d >= 5 ? '中' : '低'),
        trend_7d: raw.trend_7d?.length ? raw.trend_7d : (legacy?.trend_7d ?? []),
        latest_event_at: raw.latest_event_at || legacy?.latest_event_at || null,
      }
    })
  }, [factorsQ.data, legacyDirQ.data])

  const dynamicCategories = useMemo(
    () => Array.from(new Set(allFactors.map((f) => f.category).filter(Boolean))),
    [allFactors]
  )

  const filtered = useMemo(() => {
    const q = keyword.trim().toLowerCase()
    return allFactors
      .filter((f) => {
        if (assetFilter !== 'ALL' && !(f.asset_scopes || ['cgb']).includes(assetFilter)) return false
        if (scopeFilter !== 'ALL' && f.scope_type !== scopeFilter) return false
        if (category !== 'ALL' && f.category !== category) return false
        if (direction !== 'ALL' && f.current_direction !== direction) return false
        if (q && !f.name.toLowerCase().includes(q) && !f.code.toLowerCase().includes(q)) return false
        return true
      })
      .sort((a, b) => (b.activity_30d ?? 0) - (a.activity_30d ?? 0))
  }, [allFactors, assetFilter, scopeFilter, category, direction, keyword])

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages)
  const paged = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  if (factorsQ.isLoading)
    return (
      <div className="tv-chart-skeleton">
        <Skeleton height="150px" variant="rectangular" />
      </div>
    )

  const openDetail = (f: FactorDefinition) => {
    const idStr = String(f.id)
    if (idStr.startsWith('r-')) {
      onOpenResearchFactor?.(idStr)
      return
    }
    const numId = Number(f.id)
    if (Number.isFinite(numId)) onOpenFactor(numId)
  }

  return (
    <div className="tv-screener-pane">
      <div className="tv-screener-bar">
        <input
          type="text"
          className="tv-screener-input"
          value={keyword}
          onChange={(e) => {
            setKeyword(e.target.value)
            setPage(1)
          }}
          placeholder="搜索因子名称或代码..."
        />
        <select
          className="tv-tool-select"
          value={assetFilter}
          onChange={(e) => {
            setAssetFilter(e.target.value as 'ALL' | SingleAssetScope)
            setPage(1)
          }}
          aria-label="按资产筛选因子"
        >
          <option value="ALL">全部资产</option>
          {Object.entries(ASSET_LABELS).map(([k, label]) => (
            <option key={k} value={k}>
              {label}
            </option>
          ))}
        </select>
        <select
          className="tv-tool-select"
          value={scopeFilter}
          onChange={(e) => {
            setScopeFilter(e.target.value as 'ALL' | 'public' | 'asset_specific')
            setPage(1)
          }}
          aria-label="按公共或专属属性筛选"
        >
          <option value="ALL">公共与专属</option>
          <option value="public">公共核心</option>
          <option value="asset_specific">资产专属</option>
        </select>
        <select
          className="tv-tool-select"
          value={category}
          onChange={(e) => {
            setCategory(e.target.value)
            setPage(1)
          }}
          aria-label="按分类筛选因子"
        >
          <option value="ALL">全部类别</option>
          {dynamicCategories.map((k) => (
            <option key={k} value={k}>
              {CATEGORY_LABELS[k] || k}
            </option>
          ))}
        </select>
        <div className="tv-mini-tabs">
          {(['ALL', '利多', '利空', '中性'] as const).map((dir) => (
            <button
              key={dir}
              type="button"
              className={direction === dir ? 'active' : ''}
              onClick={() => {
                setDirection(dir)
                setPage(1)
              }}
            >
              {dir === 'ALL' ? '全部方向' : dir}
            </button>
          ))}
        </div>
        <span className="tv-screener-count">共 {filtered.length} 个因子</span>
      </div>

      {filtered.length === 0 ? (
        <div className="tv-empty-state">无匹配因子</div>
      ) : (
        <>
          <div className="tv-table-wrap">
            <table className="tv-table">
              <thead>
                <tr>
                  <th>因子</th>
                  <th>方向</th>
                  <th>公共/专属</th>
                  <th>相关资产</th>
                  <th>状态</th>
                  <th>近30日 / 7日</th>
                  <th>7日趋势</th>
                  <th>历史有效性</th>
                  <th>更新</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {paged.map((f) => {
                  const idStr = String(f.id)
                  const isResearch = idStr.startsWith('r-')
                  const numId = isResearch ? NaN : Number(f.id)
                  const canPin = asset === 'cgb' && !isResearch && Number.isFinite(numId)
                  const isPinned = canPin && pinnedFactorId === numId
                  const dirClass =
                    f.current_direction === '利多' ? 'is-up' : f.current_direction === '利空' ? 'is-down' : ''
                  return (
                    <tr
                      key={`${f.source ?? 'f'}-${idStr}`}
                      className={isPinned ? 'is-active' : ''}
                      onClick={() => {
                        if (canPin) onPinFactor(numId, f.name)
                        else openDetail(f)
                      }}
                    >
                      <td>
                        <b>{f.name}</b>
                        <small style={{ display: 'block', fontSize: 10 }}>{f.code}</small>
                      </td>
                      <td
                        className={dirClass}
                        title={`近30日 利多 ${f.positive_count ?? 0} / 利空 ${f.negative_count ?? 0} / 中性 ${f.neutral_count ?? 0}`}
                      >
                        {f.current_direction}
                      </td>
                      <td>{f.scope_type === 'asset_specific' ? f.namespace || '资产专属' : '公共核心'}</td>
                      <td>{(f.asset_scopes || ['cgb']).map((item) => ASSET_LABELS[item] || item).join('、')}</td>
                      <td>{STATUS_LABELS[f.status || 'active'] || f.status || '正式'}</td>
                      <td>
                        {f.activity_30d}
                        <small> / {f.activity_7d}</small>
                      </td>
                      <td>
                        <FactorMiniTrend values={f.trend_7d} />
                      </td>
                      <td>
                        {f.historical_effectiveness?.sample_count
                          ? `${f.historical_effectiveness.sample_count} 样本`
                          : '证据不足'}
                      </td>
                      <td>{formatFactorUpdated(f.latest_event_at)}</td>
                      <td>
                        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                          {canPin && (
                            <button
                              type="button"
                              className="tv-inline-action-btn"
                              onClick={(e) => {
                                e.stopPropagation()
                                onPinFactor(numId, f.name)
                              }}
                              title="在国债主图叠加该因子触发点"
                            >
                              {isPinned ? '取消打点' : '打点'}
                            </button>
                          )}
                          <button
                            type="button"
                            className="tv-inline-action-btn"
                            onClick={(e) => {
                              e.stopPropagation()
                              openDetail(f)
                            }}
                          >
                            详情 ↗
                          </button>
                          <TerminalWatchlistBtn
                            objectType="factor"
                            objectId={idStr}
                            title={f.name}
                            sourceUrl={`/factor/${idStr}`}
                          />
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {totalPages > 1 && (
            <div className="tv-pager">
              <span>
                第 {safePage} / {totalPages} 页 · 共 {filtered.length} 条
              </span>
              <div className="tv-pager-btns">
                <button type="button" disabled={safePage <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
                  ‹ 上一页
                </button>
                <button
                  type="button"
                  disabled={safePage >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                >
                  下一页 ›
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}

/* ── 2. 底部 Dock：收益日历热力图 + 按日完整复盘（来自 /returns） ─── */

const CAL_TERMS = ['3M', '6M', '1Y', '2Y', '3Y', '5Y', '7Y', '10Y', '30Y'] as const

export function ReturnsCalendarPane({
  onOpenNews,
  onOpenFactor,
}: {
  onOpenNews: (newsId: number) => void
  onOpenFactor?: (factorId: number) => void
}) {
  const [cursor, setCursor] = useState(() => {
    const now = new Date()
    return new Date(now.getFullYear(), now.getMonth(), 1)
  })
  const [selectedDate, setSelectedDate] = useState<string>('')
  const [alignFilter, setAlignFilter] = useState<'all' | 'supporting' | 'opposing' | 'neutral'>('all')

  const year = cursor.getFullYear()
  const month = cursor.getMonth()
  const start = `${year}-${String(month + 1).padStart(2, '0')}-01`
  const lastDay = new Date(year, month + 1, 0).getDate()
  const end = `${year}-${String(month + 1).padStart(2, '0')}-${String(lastDay).padStart(2, '0')}`

  const calQ = useQuery({
    queryKey: ['market-terminal', 'returns-cal', start, end],
    queryFn: () => fetchReturnsCalendar({ start, end }),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  const firstWeekday = (new Date(year, month, 1).getDay() + 6) % 7
  const cells: Array<number | null> = [
    ...Array.from({ length: firstWeekday }, () => null),
    ...Array.from({ length: lastDay }, (_, i) => i + 1),
  ]

  const yieldsByDate = calQ.data?.yields_by_date ?? {}
  const newsByDate = calQ.data?.news_by_date ?? {}
  const daysByDate = useMemo(() => new Map((calQ.data?.days ?? []).map((d) => [d.date, d])), [calQ.data])

  // 默认选中本月最后一个有行情或新闻的交易日
  const activeDate = useMemo(() => {
    if (selectedDate && selectedDate >= start && selectedDate <= end) return selectedDate
    const allDates = Array.from(new Set([...Object.keys(yieldsByDate), ...Object.keys(newsByDate)])).sort()
    return allDates[allDates.length - 1] ?? ''
  }, [selectedDate, start, end, yieldsByDate, newsByDate])

  const activeYields = activeDate ? (yieldsByDate[activeDate] ?? {}) : {}
  const activeNews = activeDate ? (newsByDate[activeDate] ?? []) : []
  const activeDaySummary = activeDate ? daysByDate.get(activeDate) : undefined

  const supporting = activeNews.filter((n) => n.market_alignment === 'supporting')
  const opposing = activeNews.filter((n) => n.market_alignment === 'opposing')
  const neutral = activeNews.filter((n) => n.market_alignment !== 'supporting' && n.market_alignment !== 'opposing')
  const visibleNews =
    alignFilter === 'supporting'
      ? supporting
      : alignFilter === 'opposing'
        ? opposing
        : alignFilter === 'neutral'
          ? neutral
          : activeNews

  return (
    <div className="tv-cal-pane">
      <div className="tv-cal-head">
        <div className="tv-mini-tabs">
          <button
            type="button"
            onClick={() => {
              setCursor(new Date(year, month - 1, 1))
              setSelectedDate('')
            }}
          >
            ‹ 上月
          </button>
          <span className="tv-cal-title">
            {year}年{month + 1}月
          </span>
          <button
            type="button"
            onClick={() => {
              setCursor(new Date(year, month + 1, 1))
              setSelectedDate('')
            }}
          >
            下月 ›
          </button>
        </div>
        <span className="tv-cal-legend">点击任意交易日查看 9 期限变动 + AI 同向/反向新闻复盘</span>
        <Link to="/returns" className="tv-review-link">
          完整市场表现 ↗
        </Link>
      </div>

      {calQ.isLoading ? (
        <Skeleton height="180px" variant="rectangular" />
      ) : (
        <div className="tv-cal-split">
          <div className="tv-cal-grid">
            {['一', '二', '三', '四', '五', '六', '日'].map((w) => (
              <div key={w} className="tv-cal-weekday">
                {w}
              </div>
            ))}
            {cells.map((day, idx) => {
              if (day === null) return <div key={`e-${idx}`} className="tv-cal-cell is-empty" />
              const ds = `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`
              const y10 = yieldsByDate[ds]?.['10Y'] || yieldsByDate[ds]?.['10年']
              const news = newsByDate[ds] ?? []
              const summary = daysByDate.get(ds)
              const bp = y10?.diff_bp ?? null
              const tone = bp === null || bp === 0 ? 'flat' : bp > 0 ? 'up' : 'down'
              const isSelected = ds === activeDate
              const hasData = bp !== null || news.length > 0 || Boolean(summary)
              return (
                <button
                  key={ds}
                  type="button"
                  className={`tv-cal-cell tone-${tone}${hasData ? ' has-news' : ''}${isSelected ? ' is-selected' : ''}`}
                  disabled={!hasData}
                  onClick={() => setSelectedDate(ds)}
                  title={news[0] ? `${ds}：${news[0].title}` : ds}
                >
                  <span className="tv-cal-day">{day}</span>
                  {bp !== null && (
                    <strong className={`tone-${tone}`}>
                      {bp > 0 ? '+' : ''}
                      {bp.toFixed(1)}
                    </strong>
                  )}
                  {summary && (summary.bullish_count > 0 || summary.bearish_count > 0) && (
                    <small className="tv-cal-counts">
                      多{summary.bullish_count} 空{summary.bearish_count}
                    </small>
                  )}
                </button>
              )
            })}
          </div>

          <div className="tv-cal-detail">
            {!activeDate ? (
              <div className="tv-empty-state">本月暂无可复盘交易日</div>
            ) : (
              <>
                <div className="tv-subhead">
                  <span>{activeDate} 当日复盘</span>
                  <span>
                    同向 {supporting.length} · 反向 {opposing.length} · 中性 {neutral.length}
                  </span>
                </div>

                {/* 当日 9 期限国债变动 */}
                {Object.keys(activeYields).length > 0 && (
                  <div className="tv-cal-yield-strip">
                    {CAL_TERMS.map((term) => {
                      const item = activeYields[term]
                      if (!item) return null
                      const tone =
                        item.diff_bp == null || item.diff_bp === 0 ? 'flat' : item.diff_bp > 0 ? 'up' : 'down'
                      return (
                        <span key={term} className="tv-cal-yield-chip">
                          <em>{term}</em>
                          <b>{item.value.toFixed(2)}%</b>
                          {item.diff_bp != null && (
                            <i className={`tone-${tone}`}>
                              {item.diff_bp > 0 ? '+' : ''}
                              {item.diff_bp.toFixed(1)}bp
                            </i>
                          )}
                        </span>
                      )
                    })}
                  </div>
                )}

                {/* 当日活跃因子 Top 5 */}
                {(activeDaySummary?.active_factors ?? []).length > 0 && (
                  <div className="tv-cal-factors">
                    <span>当日因子：</span>
                    {activeDaySummary!.active_factors.slice(0, 5).map((f) => (
                      <button
                        key={f.id}
                        type="button"
                        className="tv-cal-factor-tag"
                        onClick={() => onOpenFactor?.(f.id)}
                      >
                        {f.name} ({f.news_count})
                      </button>
                    ))}
                  </div>
                )}

                {/* 新闻方向对齐分组 */}
                <div className="tv-intel-filter-row" style={{ marginBottom: 6 }}>
                  {(
                    [
                      ['all', `全部 (${activeNews.length})`],
                      ['supporting', `同向 (${supporting.length})`],
                      ['opposing', `反向 (${opposing.length})`],
                      ['neutral', `中性 (${neutral.length})`],
                    ] as const
                  ).map(([key, label]) => (
                    <button
                      key={key}
                      type="button"
                      className={alignFilter === key ? 'active' : ''}
                      onClick={() => setAlignFilter(key)}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                {visibleNews.length === 0 ? (
                  <div className="tv-empty-state">该分组暂无新闻</div>
                ) : (
                  <ul className="tv-cal-news-list">
                    {visibleNews.slice(0, 6).map((item) => (
                      <li key={item.id}>
                        <button type="button" onClick={() => onOpenNews(item.id)}>
                          <span className={`tv-cal-align is-${item.market_alignment}`}>
                            {item.market_alignment === 'supporting'
                              ? '同向'
                              : item.market_alignment === 'opposing'
                                ? '反向'
                                : '中性'}
                          </span>
                          <strong>{item.title}</strong>
                          <small>{item.source}</small>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
