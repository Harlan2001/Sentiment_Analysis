import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import type { ResearchHorizon } from '@/api/researchMarket'
import { MarketDataOverview, type MarketDataAsset } from '@/features/market/components/MarketDataOverview'
import { SymbolQuickSwitcher } from '@/features/market/components/SymbolQuickSwitcher'
import NewsDetailPanel from '@/features/market/components/NewsDetailPanel'
import YieldDetailPanel from '@/features/market/components/YieldDetailPanel'
import FactorDetailPanel from '@/features/market/components/FactorDetailPanel'
import ResearchFactorDetailPanel from '@/features/market/components/ResearchFactorDetailPanel'
import {
  MarketAssetResearchView,
  type LowerDockTab,
  type SideResearchTab,
  type SingleAssetScope,
  type TimeRangeKey,
} from '@/features/market/components/MarketAssetResearchView'
import { ResearchContextBar } from '../components/ResearchContextBar'
import { buildResearchUrl, type ResearchContext } from '../utils/researchContext'
import { isValidDateKey } from '../utils/returnsCalendar'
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

const VALID_LOWER_TABS = new Set<LowerDockTab>([
  'table',
  'detail',
  'curves',
  'backtest',
  'screener',
  'macro',
  'calendar',
  'performance',
])

type DetailView =
  | { type: 'news'; newsId: number }
  | { type: 'yield'; period: string }
  | { type: 'factor'; factorId: number }
  | { type: 'researchFactor'; factorId: string }
  | null

function normalizeAsset(value: string | null): MarketDataAsset | null {
  return ASSETS.some((item) => item.key === value) ? (value as MarketDataAsset) : null
}

function parseTenorFromInstrument(instrument: string | null): string | null {
  if (!instrument) return null
  const match = instrument.match(/(3M|6M|1Y|2Y|3Y|5Y|7Y|10Y|30Y)$/)
  return match ? match[1] : null
}

function parseVarietyFromInstrument(instrument: string | null): string | null {
  if (!instrument) return null
  const match = /^(?:FUT_)?(TS|TF|TL|T)(?:_|\d|$)/.exec(instrument)
  return match ? match[1] : null
}

/**
 * 多资产看板统一入口。
 * /info 默认展示四资产真实数据总览；点击任一资产卡片进入同屏投研看板；
 * 兼容旧 view=classic、/returns 与 P8 instrument 深链，统一收敛在多资产看板内。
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

  // 清理旧 view=classic 参数，并将 instrument 深链映射到 tenor / variety
  useEffect(() => {
    const hasClassic = searchParams.has('view')
    const instrument = searchParams.get('instrument')
    if (!hasClassic && (!asset || !instrument)) return
    setSearchParams(
      (current) => {
        const next = new URLSearchParams(current)
        let changed = false
        if (next.has('view')) {
          next.delete('view')
          changed = true
        }
        if (asset && instrument) {
          if (asset === 'futures' && !next.get('variety')) {
            const parsedVariety = parseVarietyFromInstrument(instrument)
            if (parsedVariety) {
              next.set('variety', parsedVariety)
              changed = true
            }
          }
          if (asset !== 'futures' && !next.get('tenor') && !next.get('term')) {
            const parsedTenor = parseTenorFromInstrument(instrument)
            if (parsedTenor) {
              next.set('tenor', parsedTenor)
              changed = true
            }
          }
        }
        return changed ? next : current
      },
      { replace: true }
    )
  }, [asset, searchParams, setSearchParams])

  const updateParams = useCallback(
    (patch: Record<string, string | null>) => {
      setSearchParams((current) => {
        const params = new URLSearchParams(current)
        for (const [k, v] of Object.entries(patch)) {
          if (v === null || v === '') params.delete(k)
          else params.set(k, v)
        }
        return params
      })
    },
    [setSearchParams]
  )

  const openAsset = useCallback(
    (
      next: MarketDataAsset,
      context?: { term?: string; tenor?: string; variety?: string; contract?: string }
    ) => {
      setSearchParams((current) => {
        const params = new URLSearchParams(current)
        params.delete('tab')
        params.delete('asset_scope')
        for (const key of ['term', 'tenor', 'variety', 'contract', 'instrument_id', 'instrument', 'view']) {
          params.delete(key)
        }
        params.set('asset', next)
        const resolvedTenor = context?.tenor ?? context?.term
        if (next === 'futures') {
          params.set('variety', context?.variety || 'T')
          if (context?.contract) params.set('contract', context.contract)
        } else if (resolvedTenor) {
          params.set('tenor', resolvedTenor)
        }
        return params
      })
    },
    [setSearchParams]
  )

  const showOverview = useCallback(() => {
    setSearchParams((current) => {
      const params = new URLSearchParams(current)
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
        'lowerTab',
        'date',
        'view',
      ]) {
        params.delete(key)
      }
      return params
    })
  }, [setSearchParams])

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

  const instrument = searchParams.get('instrument')
  const tenor =
    searchParams.get('tenor') ||
    searchParams.get('term') ||
    (asset !== 'futures' ? parseTenorFromInstrument(instrument) : null) ||
    '10Y'
  const variety =
    searchParams.get('variety') ||
    (asset === 'futures' ? parseVarietyFromInstrument(instrument) : null) ||
    'T'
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
  const rawLowerTab = searchParams.get('lowerTab')
  const initialLowerTab =
    rawLowerTab && VALID_LOWER_TABS.has(rawLowerTab as LowerDockTab) ? (rawLowerTab as LowerDockTab) : undefined
  const rawDate = searchParams.get('date')
  const calendarDate = isValidDateKey(rawDate) ? rawDate : undefined
  const rawHorizon = searchParams.get('horizon')
  const horizon: ResearchHorizon = rawHorizon === '5D' || rawHorizon === '20D' ? rawHorizon : '1D'
  const hasDeepResearchContext = Boolean(
    instrument ||
      searchParams.get('target_metric') ||
      searchParams.get('return_to') ||
      searchParams.get('version') ||
      searchParams.get('snapshot')
  )

  return (
    <div ref={workspaceRef} className={`market-workspace tv-terminal-host${detailView ? ' is-detail-open' : ''}`}>
      {hasDeepResearchContext && (
        <div className="tv-terminal-context-wrap">
          <ResearchContextBar />
        </div>
      )}
      <MarketAssetResearchView
        asset={asset as SingleAssetScope}
        tenor={tenor}
        variety={variety}
        contract={contract}
        range={range}
        sideTab={sideTab}
        initialLowerTab={initialLowerTab}
        calendarDate={calendarDate}
        horizon={horizon}
        onChangeHorizon={(next) => updateParams({ horizon: next })}
        onChangeCalendarDate={(next) => updateParams({ date: next })}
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
