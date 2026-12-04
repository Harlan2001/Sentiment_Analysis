/**
 * 发现页 — 新闻（flex-1）+ 市场数据（w-80）
 * 点击新闻/收益率/因子/摘要/策略后显示对应的详情覆盖层
 */
import React, { useState, useCallback } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { HomeChatDock } from '../components/HomeChatDock'
import DiscoverNewsPanel from '../components/DiscoverNewsPanel'
import MarketSidePanel from '../components/MarketSidePanel'
import NewsDetailPanel from '../components/NewsDetailPanel'
import YieldDetailPanel from '../components/YieldDetailPanel'
import FactorDetailPanel from '../components/FactorDetailPanel'
import { AssetScopeStrip, type AssetScope } from '../components/AssetScopeStrip'
import { useQuery } from '@tanstack/react-query'
import { fetchPlatformReadiness } from '@/api/market'
import { ResearchContextBar } from '../components/ResearchContextBar'

type DetailView =
  | { type: 'news'; newsId: number }
  | { type: 'yield'; period: string }
  | { type: 'factor'; factorId: number }
  | null

const MarketPage: React.FC = () => {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const [detailView, setDetailView] = useState<DetailView>(null)
  const rawAsset = searchParams.get('asset')
  const asset: AssetScope = rawAsset === 'cgb' || rawAsset === 'credit' || rawAsset === 'futures' || rawAsset === 'ust' ? rawAsset : 'all'
  const platform = useQuery({
    queryKey: ['research-platform-readiness'],
    queryFn: fetchPlatformReadiness,
    staleTime: 60 * 1000,
    retry: false,
  })

  const changeAsset = (next: AssetScope) => {
    const params = new URLSearchParams(searchParams)
    if (next === 'all') params.delete('asset')
    else params.set('asset', next)
    setSearchParams(params)
  }

  React.useEffect(() => {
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
    } catch(e) {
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

  return (
    <div className="market-workspace">
      <div className="market-asset-scope">
        <AssetScopeStrip value={asset} onChange={changeAsset} />
        <ResearchContextBar />
        {platform.data && <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-gray-500" aria-label="平台能力边界">
          <span className="rounded border border-[#30343a] px-2 py-1 text-gray-300">确定性研究可用</span>
          <span className="rounded border border-[#30343a] px-2 py-1">LLM {platform.data.external_llm.allowed ? '已批准' : '待审批'}</span>
          <span className="rounded border border-[#30343a] px-2 py-1">正式回测标的 {platform.data.formal_backtest_instruments}</span>
          <span>P8 工程条件准入，不代表生产发布</span>
        </div>}
        {asset !== 'all' && asset !== 'cgb' && (
          <p className="market-asset-scope-note">
            当前新闻流仍按公共事件统一展示；现有新闻方向字段仅具备中国国债语义，未将其直接转译为所选资产方向。
            <button type="button" onClick={() => navigate(`/info?asset=${asset}`)}>查看该资产市场数据 →</button>
          </p>
        )}
      </div>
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

      <HomeChatDock placeholder={'\u8be2\u95ee\u5173\u4e8e\u4eca\u65e5\u503a\u5238\u5e02\u573a\u7684\u4efb\u4f55\u95ee\u9898\u2026'} />

      {detailView?.type === 'news' && <NewsDetailPanel newsId={detailView.newsId} onClose={handleCloseDetail} onNewsClick={(newsId) => openDetail({ type: 'news', newsId })} />}
      {detailView?.type === 'yield' && <YieldDetailPanel period={detailView.period} onClose={handleCloseDetail} onNewsClick={(newsId) => openDetail({ type: 'news', newsId })} />}
      {detailView?.type === 'factor' && <FactorDetailPanel factorId={detailView.factorId} onClose={handleCloseDetail} onNewsClick={(newsId) => openDetail({ type: 'news', newsId })} onFactorClick={(factorId) => openDetail({ type: 'factor', factorId })} />}
    </div>
  )
}

export default MarketPage
