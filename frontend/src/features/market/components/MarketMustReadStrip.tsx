import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { fetchMarketPanel } from '@/api/market'
import { useRecommendRankings } from '../hooks/useRecommendRankings'
import { DirectionBadge } from './NewsListRow'
import { fmtTime } from '../utils/format'
import './market-alpha.css'
import type { AssetScope } from '@/types'

const STORAGE_KEY = 'market:must-read:collapsed'

const CATEGORY_LABELS: Record<string, string> = {
  POLICY: '政策监管',
  MACRO: '宏观经济',
  LIQUIDITY: '资金流动',
  MARKET: '市场供需',
  CREDIT: '信用风险',
  GLOBAL: '海外市场',
  INDUSTRY: '行业产业',
  SENTIMENT: '市场情绪',
}

interface Props {
  onNewsClick: (newsId: number) => void
  onSwitchToRecommend?: () => void
  isRecommendMode?: boolean
  assetScope?: AssetScope
}

function readInitialCollapsed(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === '1'
  } catch {
    return false
  }
}

/**
 * Alpha 派风格常驻「今日债市必看」摘要带：
 * - 复用 /sapi/discover/recommend-rankings (top_news) 与 /sapi/discover/market-panel (ai_summary / 10Y 基准)
 * - 可折叠并记忆状态；严格使用真实库内数据，不虚构单条新闻涨跌幅度。
 */
export const MarketMustReadStrip: React.FC<Props> = ({
  onNewsClick,
  onSwitchToRecommend,
  isRecommendMode = false,
  assetScope,
}) => {
  const navigate = useNavigate()
  const [collapsed, setCollapsed] = useState<boolean>(readInitialCollapsed)
  const rankings = useRecommendRankings(7, { asset_scope: assetScope })
  const panel = useQuery({
    queryKey: ['discover', 'market-panel'],
    queryFn: fetchMarketPanel,
    staleTime: 60 * 1000,
  })

  const topNews = (rankings.data?.top_news ?? []).slice(0, 4)
  const aiSummary = panel.data?.ai_summary ?? null
  const cgb10y = panel.data?.yields?.items?.find((item) => item.period === '10Y') ?? null

  if (!rankings.isLoading && topNews.length === 0 && !aiSummary) {
    return null
  }

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev
      try {
        window.localStorage.setItem(STORAGE_KEY, next ? '1' : '0')
      } catch {
        // ignore storage restrictions
      }
      return next
    })
  }

  const askAboutNews = (event: React.MouseEvent, id: number, title: string) => {
    event.stopPropagation()
    const prompt = `请结合近期债市走势，解读要闻《${title}》（新闻ID：${id}）的核心逻辑与固收关注要点。`
    navigate(`/chat?prefill=${encodeURIComponent(prompt)}`)
  }

  return (
    <section
      className={`market-must-read${collapsed ? ' is-collapsed' : ''}`}
      aria-label="今日债市必看"
    >
      <header className="market-must-read-head">
        <div className="market-must-read-title">
          <span className="market-must-read-badge">债市必看</span>
          <strong>近期高价值要闻速览</strong>
          {cgb10y && (
            <span className="market-must-read-meta">
              10Y国债 {cgb10y.value.toFixed(3)}%（{cgb10y.diff_bp > 0 ? '+' : ''}
              {cgb10y.diff_bp.toFixed(1)}bp · {cgb10y.latest_trade_date}）
            </span>
          )}
        </div>
        <div className="market-must-read-controls">
          {!isRecommendMode && onSwitchToRecommend && (
            <button
              type="button"
              className="market-must-read-toggle"
              onClick={onSwitchToRecommend}
            >
              看完整推荐榜 →
            </button>
          )}
          <button
            type="button"
            className="market-must-read-toggle"
            aria-expanded={!collapsed}
            onClick={toggleCollapsed}
          >
            {collapsed ? '展开速览' : '收起'}
          </button>
        </div>
      </header>

      {!collapsed && (
        <>
          {aiSummary?.text && (
            <div className="market-must-read-summary">
              <span>
                <strong>AI 盘面摘要</strong>（{aiSummary.date}）：{aiSummary.text}
              </span>
              <button
                type="button"
                className="news-ask-ai-btn"
                onClick={() => navigate('/forecast')}
              >
                看预测详情 ↗
              </button>
            </div>
          )}

          {topNews.length > 0 && (
            <div className="market-must-read-grid">
              {topNews.map((item, idx) => (
                <article
                  key={item.id}
                  className="market-must-read-card"
                  role="button"
                  tabIndex={0}
                  onClick={() => onNewsClick(item.id)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') {
                      event.preventDefault()
                      onNewsClick(item.id)
                    }
                  }}
                >
                  <div className="market-must-read-card-top">
                    <div className="flex items-center gap-1.5">
                      <span className="market-must-read-rank">0{idx + 1}</span>
                      {item.top_category && (
                        <span className="market-must-read-cat">
                          {CATEGORY_LABELS[item.top_category] ?? item.top_category}
                        </span>
                      )}
                    </div>
                    <DirectionBadge direction={item.direction} />
                  </div>
                  <h3>{item.title}</h3>
                  <div className="market-must-read-card-foot">
                    <span>
                      {item.source_name || '要闻'} · {item.pub_time ? fmtTime(item.pub_time) : ''}
                    </span>
                    <button
                      type="button"
                      className="news-ask-ai-btn"
                      onClick={(event) => askAboutNews(event, item.id, item.title)}
                    >
                      问 AI
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  )
}

export default MarketMustReadStrip
