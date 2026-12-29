/**
 * 紧凑新闻行 — latest / recommend / calendar 共用最小展示结构。
 * recommend 显示时间衰减后 final_score；calendar 只显示静态 importance_score 与绝对 HH:mm。
 */
import React from 'react'
import { fmtClockTime, fmtTime } from '../utils/format'
import { formatNewsSummaryText } from '../utils/newsDisplay'
import ImportanceBadge from './ImportanceBadge'
import '../market-news.css'

const DIR_META: Record<string, { label: string; cls: string }> = {
  positive: { label: '利多', cls: 'news-dir--up' },
  negative: { label: '利空', cls: 'news-dir--down' },
  neutral: { label: '中性', cls: 'news-dir--neutral' },
}

export const DirectionBadge: React.FC<{ direction?: string | null; state?: string; scope?: string | null }> = ({ direction, state, scope }) => {
  const meta = DIR_META[direction || '']
  if (!meta) return state === 'mixed' || state === 'conflicted'
    ? <span className="news-dir-badge news-dir--neutral">{state === 'mixed' ? '期限方向不同' : '方向有冲突'}</span> : null
  const names: Record<string, string> = { cgb: '中国国债', credit: '信用债', futures: '国债期货', ust: '美债' }
  return <span className={`news-dir-badge ${meta.cls}`} title={scope ? `${names[scope]}：${meta.label}` : undefined}>{meta.label}</span>
}

export const FactorChips: React.FC<{
  factors: { id: number; name: string; factor_ref?: string }[]
  maxVisible?: number
}> = ({ factors, maxVisible = 2 }) => {
  if (!factors?.length) return null
  const unique = [...new Map(factors.map(f => [f.factor_ref ?? f.id, f])).values()]
  const visible = unique.slice(0, maxVisible)
  const rest = unique.length - visible.length
  return (
    <span className="news-factor-chips">
      {visible.map((factor) => (
        <span key={factor.factor_ref ?? factor.id} className="news-factor-chip" title={factor.name}>{factor.name}</span>
      ))}
      {rest > 0 && <span className="news-factor-chip">+{rest}</span>}
    </span>
  )
}

/** DiscoverNewsItem 与此结构天然兼容；收益新闻通过显式 adapter 传入。 */
export interface NewsListRowItem {
  id: number
  title: string
  pub_time?: string | null
  source_name?: string | null
  thumbnail?: string | null
  direction?: string | null
  reason?: string | null
  horizon?: string | null
  factors?: { id: number; name: string }[]
  importance_score?: number | null
  final_score?: number | null
  score_version?: string | null
  score_status?: string
  direction_state?: string
  direction_asset_scope?: string | null
  research_factors?: { factor_id: number; name: string; factor_ref: string }[]
}

interface Props {
  item: NewsListRowItem
  variant?: 'latest' | 'recommend' | 'calendar'
  onClick: () => void
}

const NewsListRow: React.FC<Props> = ({ item, variant = 'latest', onClick }) => {
  const handleKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onClick()
    }
  }
  const showReason = variant === 'recommend' || variant === 'calendar'
  const reasonText = showReason ? formatNewsSummaryText(item.reason) : ''
  const time = variant === 'calendar' ? fmtClockTime(item.pub_time) : fmtTime(item.pub_time)

  return (
    <article
      className={`news-row${variant === 'calendar' ? ' news-row--calendar' : ''}`}
      role="button"
      tabIndex={0}
      onClick={onClick}
      onKeyDown={handleKeyDown}
    >
      {item.thumbnail && (
        <img className="news-row-thumb" src={item.thumbnail} alt="" loading="lazy" />
      )}
      <div className="news-row-main">
        <h3 className="news-row-title">{item.title}</h3>
        {reasonText && <p className="news-row-summary">{reasonText}</p>}
        <div className="news-row-meta">
          {time && <time className="news-row-time" dateTime={item.pub_time ?? undefined}>{time}</time>}
          {item.source_name && <span className="news-row-source">{item.source_name}</span>}
          {variant === 'calendar' && item.horizon && <span className="news-row-horizon">{item.horizon}</span>}
          <FactorChips factors={item.research_factors?.map(f => ({ id: f.factor_id, name: f.name, factor_ref: f.factor_ref })) ?? item.factors ?? []} maxVisible={variant === 'calendar' ? 3 : 2} />
        </div>
      </div>
      <div className="news-row-aside">
        {variant === 'recommend' && (
          <ImportanceBadge score={item.final_score} mode="decayed" scoreStatus={item.score_status} />
        )}
        {variant === 'calendar' && (
          <ImportanceBadge score={item.importance_score} mode="static" scoreVersion={item.score_version} scoreStatus={item.score_status} />
        )}
        <DirectionBadge direction={item.direction} state={item.direction_state} scope={item.direction_asset_scope} />
      </div>
    </article>
  )
}

export default NewsListRow
