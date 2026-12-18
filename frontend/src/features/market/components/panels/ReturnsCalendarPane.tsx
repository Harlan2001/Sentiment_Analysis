import { fetchReturnsCalendar } from '@/api/market'
import { Skeleton } from '@/components/ui'
import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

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
