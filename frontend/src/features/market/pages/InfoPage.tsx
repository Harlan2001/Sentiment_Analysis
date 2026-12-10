import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { MarketDataOverview, type MarketDataAsset } from '@/features/market/components/MarketDataOverview'
import { SymbolQuickSwitcher } from '@/features/market/components/SymbolQuickSwitcher'
import ChinaGovernmentDataPage from '@/features/market/pages/ChinaGovernmentDataPage'
import FuturesPage from '@/features/market/pages/FuturesPage'
import CreditSpreadPage from '@/features/market/pages/CreditSpreadPage'
import TreasurySpreadPage from '@/features/market/pages/TreasurySpreadPage'
import NewsDetailPanel from '@/features/market/components/NewsDetailPanel'
import YieldDetailPanel from '@/features/market/components/YieldDetailPanel'
import FactorDetailPanel from '@/features/market/components/FactorDetailPanel'
import ResearchFactorDetailPanel from '@/features/market/components/ResearchFactorDetailPanel'
import {
  MarketAssetResearchView,
  type SideResearchTab,
  type SingleAssetScope,
  type TimeRangeKey,
} from '@/features/market/components/MarketAssetResearchView'
import { ResearchContextBar } from '../components/ResearchContextBar'
import { buildResearchUrl, type ResearchContext } from '../utils/researchContext'
import './market-data.css'
import '../components/market-research-view.css'

const ASSETS: { key: MarketDataAsset; label: string; hint: string }[] = [
  { key: 'cgb', label: '中国国债', hint: '收益率与期限曲线' },
  { key: 'credit', label: '信用债', hint: '整体信用利差' },
  { key: 'futures', label: '国债期货', hint: '会员持仓结构' },
  { key: 'ust', label: '美债', hint: '美债收益率与中美比较' },
]

const LEGACY_TAB_ASSET: Record<string, MarketDataAsset> = {
  credit: 'credit',
  futures: 'futures',
  treasury: 'ust',
}

const ASSET_SCOPE_ALIAS: Record<string, MarketDataAsset> = {
  cn_gov_bond: 'cgb',
  credit_bond: 'credit',
  cn_treasury_futures: 'futures',
  us_treasury: 'ust',
}

type DetailView =
  | { type: 'news'; newsId: number }
  | { type: 'yield'; period: string }
  | { type: 'factor'; factorId: number }
  | { type: 'researchFactor'; factorId: string }
  | null

function normalizeAsset(value: string | null): MarketDataAsset | null {
  return ASSETS.some((item) => item.key === value) ? (value as MarketDataAsset) : null
}

/**
 * 市场统一入口（原市场数据）。
 * /info 默认展示四资产真实数据总览；点击任一资产卡片进入同屏投研看板；
 * 携带 view=classic 或 P8 instrument 深链时保留原有完整数据详情页兼容。
 */
export default function InfoPage() {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const [detailView, setDetailView] = useState<DetailView>(null)
  const [quickSwitchOpen, setQuickSwitchOpen] = useState(false)

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setQuickSwitchOpen((prev) => !prev)
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [])
  const workspaceRef = useRef<HTMLDivElement | null>(null)
  const savedScrollTopRef = useRef<number>(0)
  const wasDetailOpenRef = useRef<boolean>(false)

  const asset = useMemo(() => {
    const current = normalizeAsset(searchParams.get('asset'))
    if (current) return current
    const explicitScope = searchParams.get('asset_scope')
    if (explicitScope && ASSET_SCOPE_ALIAS[explicitScope]) return ASSET_SCOPE_ALIAS[explicitScope]
    return LEGACY_TAB_ASSET[searchParams.get('tab') ?? ''] ?? null
  }, [searchParams])

  const isClassicView = searchParams.get('view') === 'classic' || Boolean(searchParams.get('instrument'))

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

  useEffect(() => {
    const instrument = searchParams.get('instrument')
    if (!asset || !instrument) return
    const next = new URLSearchParams(searchParams)
    let changed = false
    if (asset === 'futures' && !next.get('variety') && instrument.startsWith('FUT_')) {
      next.set('variety', instrument.slice(4).split('_')[0])
      changed = true
    }
    if (asset !== 'futures' && !next.get('term')) {
      const match = instrument.match(/(3M|6M|1Y|2Y|3Y|5Y|7Y|10Y|30Y)$/)
      if (match) {
        next.set('term', match[1])
        changed = true
      }
    }
    if (changed) setSearchParams(next, { replace: true })
  }, [asset, searchParams, setSearchParams])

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

  const openAsset = useCallback(
    (
      next: MarketDataAsset,
      context?: { term?: string; tenor?: string; variety?: string; contract?: string; classic?: boolean }
    ) => {
      const params = new URLSearchParams(searchParams)
      params.delete('tab')
      params.delete('asset_scope')
      for (const key of ['term', 'tenor', 'variety', 'contract', 'instrument_id', 'instrument', 'view']) {
        params.delete(key)
      }
      params.set('asset', next)
      if (context?.classic) params.set('view', 'classic')
      const resolvedTenor = context?.tenor ?? context?.term
      if (next === 'futures') {
        params.set('variety', context?.variety || 'T')
        if (context?.contract) params.set('contract', context.contract)
      } else if (resolvedTenor) {
        params.set(context?.classic ? 'term' : 'tenor', resolvedTenor)
      }
      setSearchParams(params)
    },
    [searchParams, setSearchParams]
  )

  const showOverview = useCallback(() => {
    const params = new URLSearchParams(searchParams)
    for (const key of [
      'asset',
      'asset_scope',
      'tab',
      'term',
      'tenor',
      'variety',
      'contract',
      'instrument_id',
      'instrument',
      'range',
      'sideTab',
      'view',
    ]) {
      params.delete(key)
    }
    setSearchParams(params)
  }, [searchParams, setSearchParams])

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

  if (!asset) {
    return (
      <>
        <ResearchContextBar />
        <MarketDataOverview onOpen={openAsset} onOpenQuickSwitcher={() => setQuickSwitchOpen(true)} />
        <SymbolQuickSwitcher
          open={quickSwitchOpen}
          onClose={() => setQuickSwitchOpen(false)}
          onSelect={(nextAsset, opts) => openAsset(nextAsset, opts)}
        />
      </>
    )
  }

  const current = ASSETS.find((item) => item.key === asset)!

  if (isClassicView) {
    return (
      <section className="market-data-detail-shell">
        <ResearchContextBar />
        <header className="market-data-detail-nav">
          <button type="button" className="market-data-back" onClick={showOverview}>
            ← 返回四资产总览
          </button>
          <div className="market-data-breadcrumb">
            <span>市场</span>
            <i>/</i>
            <strong>{current.label}</strong>
            <small>{current.hint}</small>
          </div>
          <label className="market-data-asset-switch">
            <span>切换资产</span>
            <select
              value={asset}
              onChange={(event) => openAsset(event.target.value as MarketDataAsset, { classic: true })}
            >
              {ASSETS.map((item) => (
                <option key={item.key} value={item.key}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
        </header>
        <div className="market-data-detail-body" key={asset}>
          {asset === 'cgb' && <ChinaGovernmentDataPage />}
          {asset === 'credit' && <CreditSpreadPage />}
          {asset === 'futures' && <FuturesPage />}
          {asset === 'ust' && <TreasurySpreadPage />}
        </div>
      </section>
    )
  }

  const tenor = searchParams.get('tenor') || searchParams.get('term') || '10Y'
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
    rawSideTab === 'portfolio' ||
    rawSideTab === 'research' ||
    rawSideTab === 'ai'
      ? rawSideTab
      : 'quotes'

  return (
    <div ref={workspaceRef} className={`market-workspace tv-terminal-host${detailView ? ' is-detail-open' : ''}`}>
      <MarketAssetResearchView
        asset={asset as SingleAssetScope}
        tenor={tenor}
        variety={variety}
        contract={contract}
        range={range}
        sideTab={sideTab}
        onBackToOverview={showOverview}
        onChangeAsset={(next) => openAsset(next)}
        onChangeTenor={(next) => updateParams({ tenor: next, term: null })}
        onChangeVariety={(next) => updateParams({ variety: next, contract: null })}
        onChangeContract={(next) => updateParams({ contract: next || null })}
        onChangeRange={(next) => updateParams({ range: next })}
        onChangeSideTab={(next) => updateParams({ sideTab: next })}
        onSelectInstrument={(nextAsset, opts) => openAsset(nextAsset, { tenor: opts.tenor, variety: opts.variety })}
        onOpenNews={(newsId) => openDetail({ type: 'news', newsId })}
        onOpenFactor={(factorId) => openDetail({ type: 'factor', factorId })}
        onOpenResearchFactor={(factorId) => openDetail({ type: 'researchFactor', factorId })}
        onOpenYield={(period) => openDetail({ type: 'yield', period })}
      />

      {detailView && (
        <div className="tv-detail-layer">
          {detailView.type === 'news' && (
            <NewsDetailPanel
              key={detailView.newsId}
              newsId={detailView.newsId}
              closeLabel="返回看板"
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
              onNavigateContext={(pathname: string, context: ResearchContext) => {
                setDetailView(null)
                navigate(buildResearchUrl(pathname, context))
              }}
            />
          )}
        </div>
      )}
      <SymbolQuickSwitcher
        open={quickSwitchOpen}
        onClose={() => setQuickSwitchOpen(false)}
        onSelect={(nextAsset, opts) => openAsset(nextAsset, opts)}
      />
    </div>
  )
}
