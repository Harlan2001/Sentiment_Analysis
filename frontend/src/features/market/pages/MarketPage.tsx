/**
 * 市场研究工作台 — 四资产同屏研究视图 + 今日债市必看 + 预设研究看板
 * 默认“全部资产”保留公共新闻流与跨资产快照；点选任一资产后原位切换为该资产同屏研究视图。
 */
import React, { FormEvent, useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import DiscoverNewsPanel from '../components/DiscoverNewsPanel'
import MarketSidePanel from '../components/MarketSidePanel'
import NewsDetailPanel from '../components/NewsDetailPanel'
import YieldDetailPanel from '../components/YieldDetailPanel'
import FactorDetailPanel from '../components/FactorDetailPanel'
import ResearchFactorDetailPanel from '../components/ResearchFactorDetailPanel'
import { AssetScopeStrip, type AssetScope } from '../components/AssetScopeStrip'
import { useQuery } from '@tanstack/react-query'
import { fetchPlatformReadiness } from '@/api/market'
import { ResearchContextBar } from '../components/ResearchContextBar'
import { buildResearchUrl } from '../utils/researchContext'
import {
  MarketAssetResearchView,
  type SideResearchTab,
  type SingleAssetScope,
  type TimeRangeKey,
} from '../components/MarketAssetResearchView'
import '../components/market-research-view.css'

type DetailView =
  | { type: 'news'; newsId: number }
  | { type: 'yield'; period: string }
  | { type: 'factor'; factorId: number }
  | { type: 'researchFactor'; factorId: string }
  | null

const PRESET_BOARDS: Array<{ asset: SingleAssetScope; label: string }> = [
  { asset: 'cgb', label: '利率看板' },
  { asset: 'credit', label: '信用看板' },
  { asset: 'futures', label: '国债期货看板' },
  { asset: 'ust', label: '中美利差看板' },
]

const MarketPage: React.FC = () => {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const [detailView, setDetailView] = useState<DetailView>(null)
  const platform = useQuery({
    queryKey: ['research-platform-readiness'],
    queryFn: fetchPlatformReadiness,
    staleTime: 60 * 1000,
    retry: false,
  })
  const [allAssetQuestion, setAllAssetQuestion] = useState('')
  const workspaceRef = useRef<HTMLDivElement | null>(null)
  const savedScrollTopRef = useRef<number>(0)
  const wasDetailOpenRef = useRef<boolean>(false)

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

  const rawAsset = searchParams.get('asset')
  const asset: AssetScope =
    rawAsset === 'cgb' || rawAsset === 'credit' || rawAsset === 'futures' || rawAsset === 'ust' ? rawAsset : 'all'
  const tenor = searchParams.get('tenor') || '10Y'
  const variety = searchParams.get('variety') || 'T'
  const contract = searchParams.get('contract') || ''
  const rawRange = searchParams.get('range')
  const range: TimeRangeKey =
    rawRange === '15d' || rawRange === '30d' || rawRange === '90d' || rawRange === 'all' ? rawRange : '30d'
  const rawSideTab = searchParams.get('sideTab')
  const sideTab: SideResearchTab =
    rawSideTab === 'quotes' ||
    rawSideTab === 'events' ||
    rawSideTab === 'signals' ||
    rawSideTab === 'research' ||
    rawSideTab === 'ai'
      ? rawSideTab
      : 'events'

  const updateParams = useCallback(
    (patch: Record<string, string | null>) => {
      const params = new URLSearchParams(searchParams)
      for (const [k, v] of Object.entries(patch)) {
        if (v === null || v === '') params.delete(k)
        else params.set(k, v)
      }
      setSearchParams(params)
    },
    [searchParams, setSearchParams]
  )

  const changeAsset = useCallback(
    (next: AssetScope, options?: { tenor?: string; variety?: string }) => {
      if (next === 'all') {
        updateParams({ asset: null, tenor: null, variety: null, contract: null, sideTab: null })
      } else {
        updateParams({
          asset: next,
          tenor: options?.tenor ?? (next === 'futures' ? null : '10Y'),
          variety: options?.variety ?? (next === 'futures' ? 'T' : null),
          contract: null,
        })
      }
    },
    [updateParams]
  )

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

  const submitAllAssetAsk = (event: FormEvent) => {
    event.preventDefault()
    const trimmed = allAssetQuestion.trim()
    if (!trimmed) return
    const params = new URLSearchParams({ draft: trimmed })
    navigate(`/chat?${params.toString()}`)
  }

  return (
    <div ref={workspaceRef} className={`market-workspace${detailView ? ' is-detail-open' : ''}`}>
      {asset === 'all' ? (
        <div className="market-asset-scope">
          <AssetScopeStrip value={asset} onChange={(next) => changeAsset(next)} />
          <ResearchContextBar />
          {platform.data && <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-gray-500" aria-label="平台能力边界">
            <span className="rounded border border-[#30343a] px-2 py-1 text-gray-300">确定性研究可用</span>
            <span className="rounded border border-[#30343a] px-2 py-1">LLM {platform.data.external_llm.allowed ? '已批准' : '待审批'}</span>
            <span className="rounded border border-[#30343a] px-2 py-1">正式回测标的 {platform.data.formal_backtest_instruments}</span>
            <span>P8 工程条件准入，不代表生产发布</span>
          </div>}
          <div className="market-preset-bar" aria-label="预设研究看板与快捷提问">
            <div className="market-preset-links">
              <span>预设看板</span>
              {PRESET_BOARDS.map((board) => (
                <button key={board.asset} type="button" onClick={() => changeAsset(board.asset)}>
                  {board.label}
                </button>
              ))}
            </div>
            <form className="market-topbar-ask" onSubmit={submitAllAssetAsk}>
              <input
                type="text"
                value={allAssetQuestion}
                onChange={(e) => setAllAssetQuestion(e.target.value)}
                placeholder="询问今日债券市场的任何问题（不遮挡图表）…"
                aria-label="询问今日债券市场"
              />
              <button type="submit" disabled={!allAssetQuestion.trim()}>
                问 AI
              </button>
            </form>
          </div>
        </div>
      ) : (
        <div className="tv-compact-asset-bar" aria-label="预设研究看板切换">
          <button type="button" className="tv-back-overview-btn" onClick={() => changeAsset('all')}>
            ← 全部资产
          </button>
          <div className="tv-compact-board-tabs">
            {PRESET_BOARDS.map((board) => (
              <button
                key={board.asset}
                type="button"
                className={asset === board.asset ? 'active' : ''}
                onClick={() => changeAsset(board.asset)}
              >
                {board.label}
              </button>
            ))}
          </div>
        </div>
      )}

      {asset === 'all' ? (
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
      ) : (
        <MarketAssetResearchView
          asset={asset}
          tenor={tenor}
          variety={variety}
          contract={contract}
          range={range}
          sideTab={sideTab}
          onChangeTenor={(next) => updateParams({ tenor: next })}
          onChangeVariety={(next) => updateParams({ variety: next, contract: null })}
          onChangeContract={(next) => updateParams({ contract: next || null })}
          onChangeRange={(next) => updateParams({ range: next })}
          onChangeSideTab={(next) => updateParams({ sideTab: next })}
          onSelectInstrument={(nextAsset, opts) => changeAsset(nextAsset, opts)}
          onOpenNews={(newsId) => openDetail({ type: 'news', newsId })}
          onOpenFactor={(factorId) => openDetail({ type: 'factor', factorId })}
          onOpenResearchFactor={(factorId) => openDetail({ type: 'researchFactor', factorId })}
          onOpenYield={(period) => openDetail({ type: 'yield', period })}
        />
      )}

      {detailView && (
        <div className="tv-detail-layer">
          {detailView.type === 'news' && (
            <NewsDetailPanel
              key={detailView.newsId}
              newsId={detailView.newsId}
              closeLabel={asset === 'all' ? '返回发现页' : '返回看板'}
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
          {detailView.type === 'researchFactor' && (
            <ResearchFactorDetailPanel
              key={detailView.factorId}
              factorId={detailView.factorId}
              onClose={handleCloseDetail}
              onNavigateContext={(pathname, nextContext) => navigate(buildResearchUrl(pathname, nextContext, '/market'))}
            />
          )}
        </div>
      )}
    </div>
  )
}

export default MarketPage
