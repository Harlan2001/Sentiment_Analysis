import { fetchReturnsCalendar } from '@/api/market'
import { Skeleton } from '@/components/ui'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import {
  bpArrow,
  dateKey,
  formatBp,
  formatYieldValue,
  hasUsableBenchmark,
  isValidDateKey,
  normalizeCalendarDirection,
} from '../../utils/returnsCalendar'

const CAL_TERMS = ['3M', '6M', '1Y', '2Y', '3Y', '5Y', '7Y', '10Y', '30Y'] as const

function monthStartFromDate(value?: string) {
  if (isValidDateKey(value)) {
    return new Date(Number(value.slice(0, 4)), Number(value.slice(5, 7)) - 1, 1)
  }
  const now = new Date()
  return new Date(now.getFullYear(), now.getMonth(), 1)
}

export function ReturnsCalendarPane({
  initialDate,
  onDateChange,
  onOpenNews,
  onOpenFactor,
  onOpenResearchFactor,
}: {
  initialDate?: string
  onDateChange?: (date: string) => void
  onOpenNews: (newsId: number) => void
  onOpenFactor?: (factorId: number) => void
  onOpenResearchFactor?: (factorRef: string) => void
}) {
  const today = useMemo(() => dateKey(new Date()), [])
  const [cursor, setCursor] = useState(() => monthStartFromDate(initialDate))
  const [selectedDate, setSelectedDate] = useState<string>(() => (isValidDateKey(initialDate) ? initialDate : ''))
  const [alignFilter, setAlignFilter] = useState<'all' | 'group1' | 'group2' | 'group3'>('all')
  const [showAllNews, setShowAllNews] = useState(false)

  useEffect(() => {
    if (isValidDateKey(initialDate)) {
      setCursor(monthStartFromDate(initialDate))
      setSelectedDate(initialDate)
      setAlignFilter('all')
      setShowAllNews(false)
    }
  }, [initialDate])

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
  const activeBenchmark = activeYields['10Y'] || activeYields['10年']
  const aligned = hasUsableBenchmark(activeBenchmark)
  const activeNews = activeDate ? (newsByDate[activeDate] ?? []) : []
  const activeDaySummary = activeDate ? daysByDate.get(activeDate) : undefined

  const group1 = aligned
    ? activeNews.filter((n) => n.market_alignment === 'supporting')
    : activeNews.filter((n) => normalizeCalendarDirection(n.direction) === 'positive')
  const group2 = aligned
    ? activeNews.filter((n) => n.market_alignment === 'opposing')
    : activeNews.filter((n) => normalizeCalendarDirection(n.direction) === 'negative')
  const group3 = aligned
    ? activeNews.filter((n) => n.market_alignment !== 'supporting' && n.market_alignment !== 'opposing')
    : activeNews.filter((n) => {
        const dir = normalizeCalendarDirection(n.direction)
        return dir !== 'positive' && dir !== 'negative'
      })

  const groupLabels: [string, string, string] = aligned ? ['同向', '反向', '中性/未对齐'] : ['利多', '利空', '中性/未形成方向']
  const visibleNews =
    alignFilter === 'group1'
      ? group1
      : alignFilter === 'group2'
        ? group2
        : alignFilter === 'group3'
          ? group3
          : activeNews

  const displayedNews = showAllNews ? visibleNews : visibleNews.slice(0, 8)

  const selectDate = (ds: string) => {
    setSelectedDate(ds)
    setAlignFilter('all')
    setShowAllNews(false)
    onDateChange?.(ds)
  }

  const jumpToToday = () => {
    setCursor(monthStartFromDate(today))
    selectDate(today)
  }

  return (
    <div className="tv-cal-pane">
      <div className="tv-cal-head">
        <div className="tv-mini-tabs">
          <button
            type="button"
            onClick={() => {
              setCursor(new Date(year, month - 1, 1))
              setSelectedDate('')
              setAlignFilter('all')
              setShowAllNews(false)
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
              setAlignFilter('all')
              setShowAllNews(false)
            }}
          >
            下月 ›
          </button>
          <button type="button" onClick={jumpToToday}>
            回到今天
          </button>
        </div>
        <span className="tv-cal-legend">
          多 = 利多 · 空 = 利空 · BP 为 10Y 较上一有效交易日变动
        </span>
      </div>

      {calQ.isLoading ? (
        <Skeleton height="180px" variant="rectangular" />
      ) : calQ.isError ? (
        <div className="tv-empty-state">
          收益日历数据加载失败{' '}
          <button type="button" onClick={() => void calQ.refetch()}>
            重试
          </button>
        </div>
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
              const isToday = ds === today
              const hasData = bp !== null || news.length > 0 || Boolean(summary)
              return (
                <button
                  key={ds}
                  type="button"
                  data-date={ds}
                  className={`tv-cal-cell tone-${tone}${hasData ? ' has-news' : ''}${isSelected ? ' is-selected' : ''}${isToday ? ' is-today' : ''}`}
                  disabled={!hasData}
                  onClick={() => selectDate(ds)}
                  title={news[0] ? `${ds}：${news[0].title}` : ds}
                >
                  <span className="tv-cal-day">{day}</span>
                  {bp !== null ? (
                    <strong className={`tone-${tone}`}>
                      {bpArrow(y10)}
                      {bp > 0 ? '+' : ''}
                      {bp.toFixed(1)}
                    </strong>
                  ) : (
                    <strong className="tone-flat">—</strong>
                  )}
                  {summary && (summary.bullish_count > 0 || summary.bearish_count > 0) && (
                    <small className="tv-cal-counts">
                      <span className="is-bull">多 {summary.bullish_count}</span>
                      <span className="is-bear">空 {summary.bearish_count}</span>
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
                  <span>
                    {activeDate} 当日复盘
                    {activeBenchmark?.previous_date ? `（10Y 较 ${activeBenchmark.previous_date}）` : ''}
                  </span>
                  <span>
                    {groupLabels[0]} {group1.length} · {groupLabels[1]} {group2.length} · {groupLabels[2]}{' '}
                    {group3.length}
                  </span>
                </div>

                {/* 当日 9 期限国债变动 */}
                {Object.keys(activeYields).length > 0 ? (
                  <div className="tv-cal-yield-strip" aria-label="九期限国债收益率">
                    {CAL_TERMS.map((term) => {
                      const item = activeYields[term]
                      if (!item) return null
                      const tone =
                        item.diff_bp == null || item.diff_bp === 0 ? 'flat' : item.diff_bp > 0 ? 'up' : 'down'
                      return (
                        <span key={term} className="tv-cal-yield-chip">
                          <em>{term}</em>
                          <b>{formatYieldValue(item)}</b>
                          {item.diff_bp != null && (
                            <i className={`tone-${tone}`}>
                              {bpArrow(item)}
                              {formatBp(item).replace(' BP', 'bp')}
                            </i>
                          )}
                        </span>
                      )
                    })}
                  </div>
                ) : (
                  <p className="tv-pane-footnote">该日期暂无国债收益率数据，下方新闻按 AI 方向分组展示。</p>
                )}

                {/* 当日活跃因子 Top 5 */}
                {(activeDaySummary?.active_factors ?? []).length > 0 && (
                  <div className="tv-cal-factors">
                    <span>当日活跃因子：</span>
                    {activeDaySummary!.active_factors.slice(0, 5).map((f) => (
                      <button
                        key={f.factor_ref ?? f.id}
                        type="button"
                        className="tv-cal-factor-tag"
                        onClick={() => f.factor_ref ? onOpenResearchFactor?.(f.factor_ref) : onOpenFactor?.(f.id)}
                      >
                        {f.name} ({f.news_count})
                      </button>
                    ))}
                  </div>
                )}

                {/* 新闻方向对齐分组 */}
                <div className="tv-intel-filter-row" style={{ marginBottom: 4 }}>
                  {(
                    [
                      ['all', `全部 (${activeNews.length})`],
                      ['group1', `${groupLabels[0]} (${group1.length})`],
                      ['group2', `${groupLabels[1]} (${group2.length})`],
                      ['group3', `${groupLabels[2]} (${group3.length})`],
                    ] as const
                  ).map(([key, label]) => (
                    <button
                      key={key}
                      type="button"
                      className={alignFilter === key ? 'active' : ''}
                      onClick={() => {
                        setAlignFilter(key)
                        setShowAllNews(false)
                      }}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                {visibleNews.length === 0 ? (
                  <div className="tv-empty-state">该分组暂无新闻</div>
                ) : (
                  <>
                    <ul className="tv-cal-news-list">
                      {displayedNews.map((item) => {
                        const badgeClass = aligned
                          ? `is-${item.market_alignment}`
                          : normalizeCalendarDirection(item.direction) === 'positive'
                            ? 'is-supporting'
                            : normalizeCalendarDirection(item.direction) === 'negative'
                              ? 'is-opposing'
                              : 'is-neutral'
                        const badgeText = aligned
                          ? item.market_alignment === 'supporting'
                            ? '同向'
                            : item.market_alignment === 'opposing'
                              ? '反向'
                              : item.market_alignment === 'neutral' ? '中性' : '未对齐'
                          : normalizeCalendarDirection(item.direction) === 'positive'
                            ? '利多'
                            : normalizeCalendarDirection(item.direction) === 'negative'
                              ? '利空'
                              : normalizeCalendarDirection(item.direction) === 'neutral' ? '中性' : '未形成方向'
                        return (
                          <li key={item.id}>
                            <button type="button" onClick={() => onOpenNews(item.id)} title={item.reason || item.title}>
                              <span className={`tv-cal-align ${badgeClass}`}>{badgeText}</span>
                              <strong>{item.title}</strong>
                              <small>{item.source}</small>
                            </button>
                          </li>
                        )
                      })}
                    </ul>
                    {visibleNews.length > 8 && (
                      <button
                        type="button"
                        className="tv-cal-show-all"
                        onClick={() => setShowAllNews((v) => !v)}
                      >
                        {showAllNews ? '收起列表' : `展开全部 ${visibleNews.length} 条`}
                      </button>
                    )}
                  </>
                )}

                {!aligned && (
                  <p className="tv-pane-footnote">10Y 暂无基准，当前按 AI 方向分组。</p>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
