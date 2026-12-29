/**
 * 市场资讯工作台 — 公共新闻发现流 + 右侧跨资产快照与市场信号。
 * 单资产同屏投研看板入口已迁移至 /info（市场）四资产卡片；旧 /market?asset=... 深链自动重定向至 /info。
 */
import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import DiscoverNewsPanel from '../components/DiscoverNewsPanel'
import MarketSidePanel from '../components/MarketSidePanel'
import NewsDetailPanel from '../components/NewsDetailPanel'
import YieldDetailPanel from '../components/YieldDetailPanel'
import FactorDetailPanel from '../components/FactorDetailPanel'
import ResearchFactorDetailPanel from '../components/ResearchFactorDetailPanel'
import { buildResearchUrl } from '../utils/researchContext'
import '../components/market-research-view.css'

type DetailView =
  { type: 'news'; newsId: number } | { type: 'yield'; period: string } | { type: 'factor'; factorId: number } | { type: 'researchFactor'; factorId: string } | null

const REDIRECT_ASSETS = new Set(['cgb', 'credit', 'futures', 'ust'])

const MarketPage: React.FC = () => {
  const navigate = useNavigate()
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const [detailView, setDetailView] = useState<DetailView>(null)
  const workspaceRef = useRef<HTMLDivElement | null>(null)
  const savedScrollTopRef = useRef<number>(0)
  const wasDetailOpenRef = useRef<boolean>(false)

  const rawAsset = searchParams.get('asset')

  useEffect(() => {
    const scroller = workspaceRef.current?.closest('.workspace-content') as HTMLElement | null
    const isOpen = detailView !== null
    if (isOpen && !wasDetailOpenRef.current) {
      if (scroller) {
        savedScrollTopRef.current = scroller.scrollTop
        scroller.scrollTop = 0
      }
    } else if (!isOpen && wasDetailOpenRef.current) {
      if (scroller) {
        const targetTop = savedScrollTopRef.current
        window.requestAnimationFrame(() => {
          scroller.scrollTop = targetTop
        })
      }
    }
    wasDetailOpenRef.current = isOpen
  }, [detailView])

  useEffect(() => {
    const onPop = (event: PopStateEvent) => {
      const state = (event.state as { detailView?: DetailView } | null) || window.history.state
      setDetailView(state?.detailView || null)
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const openDetail = useCallback((view: NonNullable<DetailView>) => {
    try {
      window.history.pushState({ ...window.history.state, detailView: view }, '')
    } catch {
      // 兼容异常兜底
    }
    setDetailView(view)
  }, [])

  const handleCloseDetail = useCallback(() => {
    if (window.history.state?.detailView) {
      window.history.back()
      return
    }
    setDetailView(null)
  }, [])

  if (rawAsset && REDIRECT_ASSETS.has(rawAsset)) {
    return <Navigate to={`/info${location.search}`} replace />
  }

  return (
    <div ref={workspaceRef} className={`market-workspace${detailView ? ' is-detail-open' : ''}`}>
      <div className="market-workspace-body">
        <div className="market-discover-panel">
          <DiscoverNewsPanel
            onResearchFactorClick={(factorId) => openDetail({ type: 'researchFactor', factorId })}
            onNewsClick={(newsId) => openDetail({ type: 'news', newsId })}
            onFactorClick={(factorId) => openDetail({ type: 'factor', factorId })}
          />
        </div>
        <div className="market-side-panel">
          <MarketSidePanel
            onResearchFactorClick={(factorId) => openDetail({ type: 'researchFactor', factorId })}
            onYieldClick={(period) => openDetail({ type: 'yield', period })}
            onFactorClick={(factorId) => openDetail({ type: 'factor', factorId })}
            onSummaryClick={() => navigate('/forecast')}
          />
        </div>
      </div>

      {detailView && (
        <div className="tv-detail-layer">
          {detailView.type === 'researchFactor' && <ResearchFactorDetailPanel
            factorId={detailView.factorId} onClose={handleCloseDetail}
            onNavigateContext={(path, context) => navigate(buildResearchUrl(path, context))}
          />}
          {detailView.type === 'news' && (
            <NewsDetailPanel
              key={detailView.newsId}
              newsId={detailView.newsId}
              closeLabel="返回资讯页"
              onClose={handleCloseDetail}
              onNewsClick={(newsId) => openDetail({ type: 'news', newsId })}
            />
          )}
          {detailView.type === 'yield' && (
            <YieldDetailPanel
              key={detailView.period}
              period={detailView.period}
              onClose={handleCloseDetail}
              onNewsClick={(newsId) => openDetail({ type: 'news', newsId })}
            />
          )}
          {detailView.type === 'factor' && (
            <FactorDetailPanel
              key={detailView.factorId}
              factorId={detailView.factorId}
              onClose={handleCloseDetail}
              onNewsClick={(newsId) => openDetail({ type: 'news', newsId })}
              onFactorClick={(factorId) => openDetail({ type: 'factor', factorId })}
            />
          )}
        </div>
      )}
    </div>
  )
}

export default MarketPage
