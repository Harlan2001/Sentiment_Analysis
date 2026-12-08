/**
 * 市场资讯工作台 — 公共新闻发现流 + 右侧跨资产快照与市场信号。
 * 单资产同屏投研看板入口已迁移至 /info（市场）四资产卡片；旧 /market?asset=... 深链自动重定向至 /info。
 */
import React, { useCallback, useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { fetchPlatformReadiness } from '@/api/market'
import DiscoverNewsPanel from '../components/DiscoverNewsPanel'
import MarketSidePanel from '../components/MarketSidePanel'
import NewsDetailPanel from '../components/NewsDetailPanel'
import YieldDetailPanel from '../components/YieldDetailPanel'
import FactorDetailPanel from '../components/FactorDetailPanel'
import '../components/market-research-view.css'

type DetailView =
  { type: 'news'; newsId: number } | { type: 'yield'; period: string } | { type: 'factor'; factorId: number } | null

const REDIRECT_ASSETS = new Set(['cgb', 'credit', 'futures', 'ust'])

const MarketPage: React.FC = () => {
  const navigate = useNavigate()
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const [detailView, setDetailView] = useState<DetailView>(null)
  const platform = useQuery({
    queryKey: ['research-platform-readiness'],
    queryFn: fetchPlatformReadiness,
    staleTime: 60 * 1000,
    retry: false,
  })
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
      {platform.data && (
        <div className="mb-2 flex flex-wrap items-center gap-2 text-[11px] text-gray-500" aria-label="平台能力边界">
          <span className="rounded border border-[#30343a] px-2 py-1 text-gray-300">确定性研究可用</span>
          <span className="rounded border border-[#30343a] px-2 py-1">LLM {platform.data.external_llm.allowed ? '已批准' : '待审批'}</span>
          <span className="rounded border border-[#30343a] px-2 py-1">正式回测标的 {platform.data.formal_backtest_instruments}</span>
          <span>P8 工程条件准入，不代表生产发布</span>
        </div>
      )}
      <div className="market-workspace-body">
        <div className="market-discover-panel">
          <DiscoverNewsPanel
            onNewsClick={(newsId) => openDetail({ type: 'news', newsId })}
            onFactorClick={(factorId) => openDetail({ type: 'factor', factorId })}
          />
        </div>
        <div className="market-side-panel">
          <MarketSidePanel
            onYieldClick={(period) => openDetail({ type: 'yield', period })}
            onFactorClick={(factorId) => openDetail({ type: 'factor', factorId })}
            onSummaryClick={() => navigate('/forecast')}
          />
        </div>
      </div>

      {detailView && (
        <div className="tv-detail-layer">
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
