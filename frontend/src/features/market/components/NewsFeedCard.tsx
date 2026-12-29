/**
 * 发现页资讯卡片 —— 与收益日历共用的 NewsListRow 独立，避免跨页面样式耦合。
 * 最新与推荐排序共用分析摘要；推荐模式复用统一的重要性评分组件。
 */
import React from 'react'
import { useInRouterContext, useNavigate } from 'react-router-dom'
import type { DiscoverNewsAssetImpact, DiscoverNewsItem } from '@/types'
import { fmtTime } from '../utils/format'
import { filterDisplayableAssetImpacts, formatNewsSummaryText } from '../utils/newsDisplay'
import { DirectionBadge, FactorChips } from './NewsListRow'
import ImportanceBadge from './ImportanceBadge'
import './market-alpha.css'

const SourceIcon: React.FC = () => (
  <svg viewBox="0 0 16 16" fill="none" aria-hidden="true">
    <path d="M3.25 2.75h7.5v10.5h-7.5a1 1 0 0 1-1-1v-8.5a1 1 0 0 1 1-1Z" />
    <path d="M10.75 5h2.25a.75.75 0 0 1 .75.75v6.5a1 1 0 0 1-1 1h-2M4.75 5.25h3.5M4.75 7.75h3.5M4.75 10.25h2.25" />
  </svg>
)

const ArrowIcon: React.FC = () => (
  <svg viewBox="0 0 16 16" fill="none" aria-hidden="true">
    <path d="M3.5 8h8M8.5 4.5 12 8l-3.5 3.5" />
  </svg>
)

interface Props {
  item: DiscoverNewsItem
  variant?: 'latest' | 'recommend'
  onClick: () => void
}

function buildImpactTerminalUrl(impact: DiscoverNewsAssetImpact): string {
  const params = new URLSearchParams({ asset: impact.asset_scope })
  const inst = impact.instrument_id?.trim()
  if (inst && inst !== 'ALL') {
    if (impact.asset_scope === 'futures') {
      const varietyMatch = inst.match(/^(TS|TF|T|TL)/i)
      if (varietyMatch) params.set('variety', varietyMatch[1].toUpperCase())
    } else {
      const tenorMatch = inst.match(/(3M|6M|1Y|2Y|3Y|5Y|7Y|10Y|30Y)/i)
      if (tenorMatch) params.set('tenor', tenorMatch[1].toUpperCase())
    }
  }
  return `/info?${params.toString()}`
}

function formatImpactLabel(impact: DiscoverNewsAssetImpact): string {
  const inst = impact.instrument_id?.trim()
  if (!inst || inst === 'ALL') return impact.asset_label
  const shortInst = inst
    .replace(/^CN_GB_/i, '')
    .replace(/^CN_CREDIT_/i, '')
    .replace(/^US_TREASURY_/i, '')
    .replace(/^UST_/i, '')
  return `${impact.asset_label} ${shortInst}`
}

interface CardInnerProps extends Props {
  onNavigateTo: (to: string) => void
}

const NewsFeedCardInner: React.FC<CardInnerProps> = ({ item, variant = 'latest', onClick, onNavigateTo }) => {
  const handleKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onClick()
    }
  }
  const description = formatNewsSummaryText(item.reason, item.summary)
  const impacts = filterDisplayableAssetImpacts(item.asset_impacts)

  const handleAskAi = (event: React.MouseEvent) => {
    event.stopPropagation()
    const prompt = `请结合当前债市行情，分析资讯《${item.title}》（新闻ID：${item.id}）的传导路径、多空影响及后续关注要点。`
    onNavigateTo(`/chat?prefill=${encodeURIComponent(prompt)}`)
  }

  return (
    <article
      className={`news-card news-card--${variant}`}
      role="button"
      tabIndex={0}
      onClick={onClick}
      onKeyDown={handleKeyDown}
    >
      <div className="news-card-header">
        {item.source_name && (
          <span className="news-card-source"><SourceIcon />{item.source_name}</span>
        )}
        <DirectionBadge direction={item.direction} state={item.direction_state} scope={item.direction_asset_scope} />
      </div>

      <div className="news-card-body">
        <div className="news-card-main">
          <h3 className="news-card-title">{item.title}</h3>
          {description && <p className="news-card-summary">{description}</p>}
          {impacts.length > 0 && (
            <div className="news-card-impacts" aria-label="关联资产影响">
              {impacts.map((impact) => (
                <button
                  key={`${impact.asset_scope}-${impact.instrument_id}`}
                  type="button"
                  className={`news-impact-pill is-${impact.market_effect}`}
                  title={`点击查看${impact.asset_label}行情终端`}
                  onClick={(event) => {
                    event.stopPropagation()
                    onNavigateTo(buildImpactTerminalUrl(impact))
                  }}
                >
                  <span>{formatImpactLabel(impact)}</span>
                  <em>{impact.direction_label}</em>
                </button>
              ))}
            </div>
          )}
        </div>
        {item.thumbnail && (
          <img className="news-card-thumb" src={item.thumbnail} alt="" loading="lazy" />
        )}
      </div>

      <div className="news-card-footer">
        <FactorChips factors={item.research_factors?.map(f => ({ id: f.factor_id, name: f.name, factor_ref: f.factor_ref })) ?? item.factors ?? []} />
        <div className="news-card-aside">
          <button
            type="button"
            className="news-ask-ai-btn"
            aria-label={`针对《${item.title}》问 AI`}
            onClick={handleAskAi}
          >
            问 AI
          </button>
          {variant === 'recommend' && (
            <span className="news-card-score">
              <span>推荐</span><ImportanceBadge score={item.final_score} mode="decayed" scoreStatus={item.score_status} />
            </span>
          )}
          {item.pub_time && <time className="news-card-time" dateTime={item.pub_time}>{fmtTime(item.pub_time)}</time>}
          <span className="news-card-open"><ArrowIcon /></span>
        </div>
      </div>
    </article>
  )
}

const RouterNewsFeedCard: React.FC<Props> = (props) => {
  const navigate = useNavigate()
  return <NewsFeedCardInner {...props} onNavigateTo={(to) => navigate(to)} />
}

const NewsFeedCard: React.FC<Props> = (props) => {
  const inRouter = useInRouterContext()
  if (inRouter) return <RouterNewsFeedCard {...props} />
  return <NewsFeedCardInner {...props} onNavigateTo={(to) => window.location.assign(to)} />
}

export default NewsFeedCard
