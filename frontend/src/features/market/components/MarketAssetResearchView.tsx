import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import ReactECharts from '@/components/ECharts'
import {
  fetchBacktestOverview,
  fetchFactorDetail,
  fetchForecastDiagnosis,
  fetchForecastHistory,
  fetchForecastReport,
  fetchMacroIndicators,
  fetchMarketPanel,
  fetchReturnsCalendar,
} from '@/api/market'
import { fetchCreditSpreadOverview, syncCreditSpread } from '@/api/creditSpread'
import { fetchFuturesOverview, fetchFuturesTrend, syncFuturesPositions } from '@/api/futures'
import { fetchTreasurySpread, syncTreasury } from '@/api/treasury'
import { fetchResearchMarket } from '@/api/researchMarket'
import { listResearchCards } from '@/api/chat'
import { fetchFileLibrary } from '@/api/fileLibrary'
import { getWatchlistItems, listResearchAlerts } from '@/api/watchlist'
import { getPortfolio, listPortfolios } from '@/api/portfolio'
import { getStrategyConversations } from '@/api/strategy'
import { Skeleton } from '@/components/ui'
import AIMarketSummary from './AIMarketSummary'
import { ForecastGaugeCard } from './ForecastGaugeCard'
import { MacroIndicatorSubPane } from './MacroIndicatorSubPane'
import {
  AssetPerformanceDockPane,
  CreditDualCurvePane,
  FuturesRankingPane,
  UstSpreadComparePane,
} from './MarketAssetLowerExtras'
import {
  CgbCurveTickerStrip,
  ForecastReviewPane,
  MarketHorizonStrip,
  PortfolioExposureCard,
} from './MarketTerminalAddons'
import {
  InlineAiDock,
  IntelFeedPanel,
  MarketQuotesPanel,
  computeMovingAverage,
  computePercentiles,
  type IndicatorKey,
} from './MarketTerminalBatch1'
import { FactorScreenerPane, ReturnsCalendarPane } from './MarketTerminalBatch2'
import { TerminalBacktestPane, TerminalStrategyDockPane } from './MarketBacktestStrategy'
import { AssetForecastCapabilityCard, FactorActivityRankingCard, MacroCompareDockPane } from './MarketResearchAnalysis'
import {
  TerminalAlertsPopover,
  TerminalPortfolioDockPane,
  TerminalWatchlistAnalyticsPane,
  TerminalWatchlistPanel,
} from './MarketPortfolioWatchlist'
import { TerminalDocDrawer, type TerminalDrawerTarget } from './MarketTerminalDrawer'
import {
  ComparePickerPopover,
  DynamicSplitChartPane,
  alignSeriesToDates,
  buildCompareCatalog,
  useCompareSeriesLoader,
} from './MarketCompareSystem'
import {
  CHART_BRUSH_OPTION,
  ChartRangePopover,
  activateChartBrush,
  buildRangeMarkArea,
  clearChartBrush,
  parseBrushEndSelection,
} from './ChartRangeAskBar'
import { YieldCurveComparisonPanel } from './YieldCurveComparisonPanel'
import type { AssetScope } from './AssetScopeStrip'

export type SingleAssetScope = Exclude<AssetScope, 'all'>
export type SideResearchTab = 'quotes' | 'events' | 'signals' | 'research' | 'ai'
export type TimeRangeKey = '15d' | '30d' | '90d' | 'all'

const CHART_OPTS = { renderer: 'svg' as const }
const CHART_STYLE = { height: 350 }

const CGB_TERMS = ['3M', '6M', '1Y', '2Y', '3Y', '5Y', '7Y', '10Y', '30Y']
const CREDIT_TERMS = ['1Y', '2Y', '3Y', '5Y', '7Y', '10Y']
const UST_TERMS = ['2Y', '10Y', '30Y']
const FUTURES_VARIETIES = [
  { code: 'TS', label: '2年期 (TS)' },
  { code: 'TF', label: '5年期 (TF)' },
  { code: 'T', label: '10年期 (T)' },
  { code: 'TL', label: '30年期 (TL)' },
]

const BOARD_META: Record<
  SingleAssetScope,
  { boardName: string; assetLabel: string; subtitle: string; infoUrl: string }
> = {
  cgb: {
    boardName: '利率看板',
    assetLabel: '中国国债',
    subtitle: '中债国债到期收益率曲线与因子信号',
    infoUrl: '/info?asset=cgb&view=classic',
  },
  credit: {
    boardName: '信用看板',
    assetLabel: '信用债',
    subtitle: '整体信用利差与同期限国债对照（不区分评级/主体）',
    infoUrl: '/info?asset=credit&view=classic',
  },
  futures: {
    boardName: '国债期货看板',
    assetLabel: '国债期货',
    subtitle: '中金所前20会员持仓多空比（非价格K线）',
    infoUrl: '/info?asset=futures&view=classic',
  },
  ust: {
    boardName: '中美利差看板',
    assetLabel: '美债',
    subtitle: '美国财政部收益率曲线与双边共同交易日中美利差',
    infoUrl: '/info?asset=ust&view=classic',
  },
}

const ASSET_CARD_KEYS: Record<SingleAssetScope, string> = {
  cgb: 'cn_gov_bond',
  credit: 'credit_bond',
  futures: 'treasury_futures',
  ust: 'us_treasury',
}

function sliceByRange<T>(arr: T[], range: TimeRangeKey): T[] {
  if (range === 'all') return arr
  const limit = range === '15d' ? 15 : range === '30d' ? 30 : 90
  return arr.length > limit ? arr.slice(-limit) : arr
}

interface MarketAssetResearchViewProps {
  asset: SingleAssetScope
  tenor: string
  variety: string
  contract?: string
  range: TimeRangeKey
  sideTab: SideResearchTab
  onChangeTenor: (next: string) => void
  onChangeVariety: (next: string) => void
  onChangeContract?: (next: string) => void
  onChangeRange: (next: TimeRangeKey) => void
  onChangeSideTab: (next: SideResearchTab) => void
  onSelectInstrument?: (asset: SingleAssetScope, opts: { tenor?: string; variety?: string }) => void
  onOpenNews: (newsId: number) => void
  onOpenFactor: (factorId: number) => void
  onOpenResearchFactor?: (factorId: string) => void
  onOpenYield: (period: string) => void
}

export function MarketAssetResearchView({
  asset,
  tenor,
  variety,
  contract = '',
  range,
  sideTab,
  onChangeTenor,
  onChangeVariety,
  onChangeContract,
  onChangeRange,
  onChangeSideTab,
  onSelectInstrument,
  onOpenNews,
  onOpenFactor,
  onOpenResearchFactor,
}: MarketAssetResearchViewProps) {
  const queryClient = useQueryClient()
  const [rangeStart, setRangeStart] = useState('')
  const [rangeEnd, setRangeEnd] = useState('')
  const [rangeAnchorX, setRangeAnchorX] = useState<number | null>(null)
  const [lowerTab, setLowerTab] = useState<
    | 'table'
    | 'detail'
    | 'curves'
    | 'backtest'
    | 'forecast'
    | 'screener'
    | 'macro'
    | 'calendar'
    | 'portfolio'
    | 'watchlist'
    | 'strategy'
    | 'performance'
  >('table')
  const [cgbSignalFactorMode, setCgbSignalFactorMode] = useState<'today' | 'ranking'>('today')
  const [ustMetric, setUstMetric] = useState<'us' | 'spread'>('us')
  const [selectedMacroCode, setSelectedMacroCode] = useState('')
  const [selectedFactor, setSelectedFactor] = useState<{ id: number; name: string } | null>(null)
  const [showEventMarkers, setShowEventMarkers] = useState(true)
  const [openMenu, setOpenMenu] = useState<'indicators' | 'compare' | 'alerts' | null>(null)
  const [activeIndicators, setActiveIndicators] = useState<IndicatorKey[]>([])
  const [compareKeys, setCompareKeys] = useState<string[]>([])
  const [splitSymbol, setSplitSymbol] = useState<string>('')
  const [backtestHolding, setBacktestHolding] = useState<1 | 5 | 20>(5)
  const [inspectorCollapsed, setInspectorCollapsed] = useState(false)
  const [lowerCollapsed, setLowerCollapsed] = useState(false)
  const [docDrawer, setDocDrawer] = useState<TerminalDrawerTarget>(null)
  const [pendingAiPrompt, setPendingAiPrompt] = useState<{ id: number; text: string } | null>(null)
  const [localContract, setLocalContract] = useState('')
  const [syncNotice, setSyncNotice] = useState('')
  const chartInstanceRef = useRef<{
    dispatchAction?: (action: { type: string; [key: string]: unknown }) => void
  } | null>(null)
  const toolbarRightRef = useRef<HTMLDivElement | null>(null)

  const selectedContract = onChangeContract ? contract : localContract
  const setSelectedContract = (next: string) => {
    if (onChangeContract) onChangeContract(next)
    else setLocalContract(next)
  }

  // 切换资产时自动重置不兼容的底部 Tab、框选区与因子打点，避免空白
  useEffect(() => {
    setRangeStart('')
    setRangeEnd('')
    setRangeAnchorX(null)
    setSelectedFactor(null)
    setOpenMenu(null)
    setLowerTab((prev) => {
      if (asset === 'cgb' && prev === 'detail') return 'table'
      if (asset !== 'cgb' && (prev === 'curves' || prev === 'backtest' || prev === 'forecast' || prev === 'calendar')) {
        return 'table'
      }
      return prev
    })
  }, [asset])

  // 点空白处关闭顶栏弹窗 + Esc 关闭弹窗或清除框选
  useEffect(() => {
    const onMouseDown = (event: MouseEvent) => {
      if (openMenu && toolbarRightRef.current && !toolbarRightRef.current.contains(event.target as Node)) {
        setOpenMenu(null)
      }
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      if (openMenu) {
        setOpenMenu(null)
      } else if (rangeStart || rangeEnd) {
        setRangeStart('')
        setRangeEnd('')
        setRangeAnchorX(null)
        clearChartBrush(chartInstanceRef.current)
      }
    }
    document.addEventListener('mousedown', onMouseDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onMouseDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [openMenu, rangeStart, rangeEnd])

  const syncDataMutation = useMutation({
    mutationFn: async () => {
      if (asset === 'credit') return syncCreditSpread(365)
      if (asset === 'futures') return syncFuturesPositions()
      if (asset === 'ust') return syncTreasury()
      return null
    },
    onSuccess: () => {
      setSyncNotice('已同步最新数据 ✓')
      void queryClient.invalidateQueries({ queryKey: ['market-research'] })
      setTimeout(() => setSyncNotice(''), 4000)
    },
    onError: (err: Error) => {
      setSyncNotice(`同步失败：${err.message}`)
      setTimeout(() => setSyncNotice(''), 5000)
    },
  })

  const toggleIndicator = (key: IndicatorKey) => {
    setActiveIndicators((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]))
  }
  const toggleCompareKey = (key: string) => {
    setCompareKeys((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : prev.length < 4 ? [...prev, key] : prev
    )
  }

  const resetRange = () => {
    setRangeStart('')
    setRangeEnd('')
    setRangeAnchorX(null)
    clearChartBrush(chartInstanceRef.current)
  }

  const meta = BOARD_META[asset]
  const activeTenor =
    asset === 'credit'
      ? CREDIT_TERMS.includes(tenor)
        ? tenor
        : '10Y'
      : asset === 'ust'
        ? UST_TERMS.includes(tenor)
          ? tenor
          : '10Y'
        : CGB_TERMS.includes(tenor)
          ? tenor
          : '10Y'
  const activeVariety = FUTURES_VARIETIES.some((v) => v.code === variety) ? variety : 'T'

  const cgbQuery = useQuery({
    queryKey: ['market-research', 'cgb'],
    queryFn: fetchMarketPanel,
    enabled: asset === 'cgb',
    staleTime: 5 * 60 * 1000,
  })
  const cgbHistoryQuery = useQuery({
    queryKey: ['market-research', 'cgb-history', activeTenor],
    queryFn: () => fetchResearchMarket('cn_gov_bond', activeTenor, 250),
    enabled: asset === 'cgb',
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const creditQuery = useQuery({
    queryKey: ['market-research', 'credit', activeTenor],
    queryFn: () => fetchCreditSpreadOverview(activeTenor),
    enabled: asset === 'credit',
    staleTime: 5 * 60 * 1000,
  })
  const futuresOverviewQuery = useQuery({
    queryKey: ['market-research', 'futures-overview'],
    queryFn: fetchFuturesOverview,
    enabled: asset === 'futures',
    staleTime: 5 * 60 * 1000,
  })
  const futuresTrendQuery = useQuery({
    queryKey: ['market-research', 'futures-trend', activeVariety, selectedContract],
    queryFn: () => fetchFuturesTrend(activeVariety, 250, selectedContract || undefined),
    enabled: asset === 'futures',
    staleTime: 5 * 60 * 1000,
  })
  const ustQuery = useQuery({
    queryKey: ['market-research', 'ust', activeTenor],
    queryFn: () => fetchTreasurySpread(activeTenor),
    enabled: asset === 'ust',
    staleTime: 5 * 60 * 1000,
  })

  const cardsQuery = useQuery({
    queryKey: ['market-research', 'cards'],
    queryFn: () => listResearchCards(12),
    enabled: sideTab === 'research',
    staleTime: 60 * 1000,
    retry: false,
  })
  const filesQuery = useQuery({
    queryKey: ['market-research', 'files'],
    queryFn: () => fetchFileLibrary({ page: 1, page_size: 6 }),
    enabled: sideTab === 'research',
    staleTime: 2 * 60 * 1000,
    retry: false,
  })
  const watchlistQuery = useQuery({
    queryKey: ['market-research', 'watchlist'],
    queryFn: getWatchlistItems,
    enabled: sideTab === 'research',
    staleTime: 2 * 60 * 1000,
    retry: false,
  })
  const portfoliosQuery = useQuery({
    queryKey: ['market-research', 'portfolios'],
    queryFn: () => listPortfolios({ page: 1, pageSize: 4 }),
    enabled: sideTab === 'research',
    staleTime: 2 * 60 * 1000,
    retry: false,
  })
  const macroListQuery = useQuery({
    queryKey: ['market-research', 'macro-indicators'],
    queryFn: fetchMacroIndicators,
    staleTime: 15 * 60 * 1000,
    retry: false,
  })
  const forecastQuery = useQuery({
    queryKey: ['market-research', 'forecast'],
    queryFn: () => fetchForecastReport(),
    enabled: asset === 'cgb' && sideTab === 'signals',
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const forecastDiagnosisQuery = useQuery({
    queryKey: ['market-research', 'forecast-diagnosis'],
    queryFn: fetchForecastDiagnosis,
    enabled: asset === 'cgb' && (sideTab === 'signals' || lowerTab === 'forecast'),
    staleTime: 10 * 60 * 1000,
    retry: false,
  })
  const forecastHistoryQuery = useQuery({
    queryKey: ['market-research', 'forecast-history'],
    queryFn: () => fetchForecastHistory(14),
    enabled: asset === 'cgb' && lowerTab === 'forecast',
    staleTime: 10 * 60 * 1000,
    retry: false,
  })
  const factorDetailQuery = useQuery({
    queryKey: ['market-research', 'factor-detail', selectedFactor?.id ?? 0],
    queryFn: () => fetchFactorDetail(selectedFactor!.id),
    enabled: asset === 'cgb' && selectedFactor !== null,
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const firstPortfolioId = portfoliosQuery.data?.items?.[0]?.id
  const primaryPortfolioDetailQuery = useQuery({
    queryKey: ['market-research', 'portfolio-detail', String(firstPortfolioId ?? '')],
    queryFn: () => getPortfolio(firstPortfolioId!),
    enabled: sideTab === 'research' && Boolean(firstPortfolioId),
    staleTime: 2 * 60 * 1000,
    retry: false,
  })
  const backtestQuery = useQuery({
    queryKey: ['market-research', 'backtest-overview', backtestHolding],
    queryFn: () => fetchBacktestOverview(backtestHolding, 20),
    enabled: asset === 'cgb' && lowerTab === 'backtest',
    staleTime: 10 * 60 * 1000,
    retry: false,
  })
  const alertsQuery = useQuery({
    queryKey: ['market-research', 'alerts'],
    queryFn: listResearchAlerts,
    staleTime: 2 * 60 * 1000,
    retry: false,
  })
  const strategiesQuery = useQuery({
    queryKey: ['market-research', 'strategies'],
    queryFn: () => getStrategyConversations(4),
    enabled: sideTab === 'research',
    staleTime: 2 * 60 * 1000,
    retry: false,
  })

  const macroOptions = useMemo(() => (macroListQuery.data?.indicators ?? []).slice(0, 20), [macroListQuery.data])
  const selectedMacroItem = useMemo(
    () => macroOptions.find((item) => item.code === selectedMacroCode) ?? null,
    [macroOptions, selectedMacroCode]
  )

  const primaryChart = useMemo(() => {
    if (asset === 'cgb') {
      const items = cgbQuery.data?.yields.items ?? []
      const item = items.find((row) => row.period === activeTenor) ?? items[0]
      if (!item) return null
      const histInst =
        cgbHistoryQuery.data?.instruments.find((inst) => inst.selector === activeTenor) ??
        cgbHistoryQuery.data?.instruments[0]
      const histPoints = (histInst?.series ?? []).filter((pt) => pt.value !== null)
      const fullDates =
        histPoints.length >= item.sparkline.dates.length
          ? histPoints.map((pt) => pt.observed_at.slice(0, 10))
          : item.sparkline.dates
      const fullValues =
        histPoints.length >= item.sparkline.values.length
          ? histPoints.map((pt) => pt.value as number)
          : item.sparkline.values
      const dates = sliceByRange(fullDates, range)
      const values = sliceByRange(fullValues, range)
      return {
        title: `中国国债 ${item.period} 到期收益率`,
        metricLabel: '到期收益率',
        tenor: item.period,
        unit: '%',
        latestDisplay: `${item.value.toFixed(3)}%`,
        changeDisplay: `${item.diff_bp > 0 ? '+' : ''}${item.diff_bp.toFixed(1)}bp`,
        changeSign: item.diff_bp > 0 ? 'up' : item.diff_bp < 0 ? 'down' : 'flat',
        source: '中债国债收益率',
        asOf: item.latest_trade_date || cgbQuery.data?.yields.data_as_of || '—',
        dates,
        values,
        fullDates,
        fullValues,
        color: '#65c9b2',
      }
    }
    if (asset === 'credit') {
      const allSeries = creditQuery.data?.series ?? []
      const series = sliceByRange(allSeries, range)
      const latest = creditQuery.data?.latest
      const prev = series.length > 1 ? series[series.length - 2] : null
      const diff = latest && prev ? latest.spread_bp - prev.spread_bp : null
      return {
        title: `信用债 ${activeTenor} 整体信用利差`,
        metricLabel: '整体信用利差',
        tenor: activeTenor,
        unit: 'bp',
        latestDisplay: latest ? `${latest.spread_bp.toFixed(1)}bp` : '—',
        changeDisplay: diff !== null ? `${diff > 0 ? '+' : ''}${diff.toFixed(1)}bp` : '—',
        changeSign: diff && diff > 0 ? 'up' : diff && diff < 0 ? 'down' : 'flat',
        source: '整体信用曲线 vs 同期限国债',
        asOf: latest?.date || '—',
        dates: series.map((s) => s.date),
        values: series.map((s) => s.spread_bp),
        fullDates: allSeries.map((s) => s.date),
        fullValues: allSeries.map((s) => s.spread_bp),
        color: '#d6a45b',
      }
    }
    if (asset === 'futures') {
      const allSeries = futuresTrendQuery.data?.series ?? []
      const series = sliceByRange(allSeries, range)
      const vLabel = FUTURES_VARIETIES.find((v) => v.code === activeVariety)?.label ?? activeVariety
      const curRow = futuresOverviewQuery.data?.comparison.find((c) => c.variety === activeVariety)
      return {
        title: `国债期货 ${vLabel} 会员持仓多空比`,
        metricLabel: '会员持仓多空比',
        tenor: activeVariety,
        unit: '',
        latestDisplay: curRow?.ratio != null ? curRow.ratio.toFixed(3) : '—',
        changeDisplay: curRow
          ? `净持仓 ${curRow.long_total - curRow.short_total >= 0 ? '+' : ''}${(curRow.long_total - curRow.short_total).toLocaleString()}`
          : '—',
        changeSign: curRow && curRow.long_total - curRow.short_total > 0 ? 'up' : 'down',
        source: '中金所前20会员持仓（非价格走势）',
        asOf: futuresOverviewQuery.data?.trade_date || series[series.length - 1]?.date || '—',
        dates: series.map((s) => s.date),
        values: series.map((s) => s.ratio),
        fullDates: allSeries.map((s) => s.date),
        fullValues: allSeries.map((s) => s.ratio),
        color: '#c8b273',
      }
    }
    const allSeries = ustQuery.data?.series ?? []
    const series = sliceByRange(allSeries, range)
    const latest = ustQuery.data?.latest
    const prev = series.length > 1 ? series[series.length - 2] : null
    if (ustMetric === 'spread') {
      const diffBp = latest && prev ? latest.spread_bp - prev.spread_bp : null
      return {
        title: `${activeTenor} 中美利差（中债 − 美债）`,
        metricLabel: '中美利差',
        tenor: activeTenor,
        unit: 'bp',
        latestDisplay: latest ? `${latest.spread_bp.toFixed(0)}bp` : '—',
        changeDisplay: diffBp !== null ? `${diffBp > 0 ? '+' : ''}${diffBp.toFixed(1)}bp` : '—',
        changeSign: diffBp && diffBp > 0 ? 'up' : diffBp && diffBp < 0 ? 'down' : 'flat',
        source: '中债 − 美债（双边共同交易日）',
        asOf: latest?.date || '—',
        dates: series.map((s) => s.date),
        values: series.map((s) => s.spread_bp),
        fullDates: allSeries.map((s) => s.date),
        fullValues: allSeries.map((s) => s.spread_bp),
        color: '#9bb4f0',
      }
    }
    const diffBp = latest && prev ? (latest.us - prev.us) * 100 : null
    return {
      title: `美债 ${activeTenor} 收益率`,
      metricLabel: '美债收益率',
      tenor: activeTenor,
      unit: '%',
      latestDisplay: latest ? `${latest.us.toFixed(3)}%` : '—',
      changeDisplay: diffBp !== null ? `${diffBp > 0 ? '+' : ''}${diffBp.toFixed(1)}bp` : '—',
      changeSign: diffBp && diffBp > 0 ? 'up' : diffBp && diffBp < 0 ? 'down' : 'flat',
      source: '美国财政部曲线（双边共同交易日）',
      asOf: latest?.date || '—',
      dates: series.map((s) => s.date),
      values: series.map((s) => s.us),
      fullDates: allSeries.map((s) => s.date),
      fullValues: allSeries.map((s) => s.us),
      color: '#65c9b2',
    }
  }, [
    asset,
    activeTenor,
    activeVariety,
    range,
    ustMetric,
    cgbQuery.data,
    cgbHistoryQuery.data,
    creditQuery.data,
    futuresTrendQuery.data,
    futuresOverviewQuery.data,
    ustQuery.data,
  ])

  const calendarBounds = useMemo(() => {
    const dates = primaryChart?.dates ?? []
    if (!dates.length) return null
    const normalize = (d: string) => {
      if (/^\d{4}-\d{2}-\d{2}$/.test(d)) return d
      const asOfYear = primaryChart?.asOf?.slice(0, 4)
      if (/^\d{2}-\d{2}$/.test(d) && asOfYear && /^\d{4}$/.test(asOfYear)) {
        return `${asOfYear}-${d}`
      }
      return ''
    }
    const start = normalize(dates[0])
    const end = normalize(dates[dates.length - 1])
    if (!start || !end || start > end) return null
    return { start, end }
  }, [primaryChart])

  const returnsCalendarQuery = useQuery({
    queryKey: ['market-research', 'returns-calendar', calendarBounds?.start ?? '', calendarBounds?.end ?? ''],
    queryFn: () => fetchReturnsCalendar({ start: calendarBounds!.start, end: calendarBounds!.end }),
    enabled: asset === 'cgb' && showEventMarkers && Boolean(calendarBounds),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  const eventMarkers = useMemo(() => {
    if (asset !== 'cgb' || !showEventMarkers || !primaryChart || !returnsCalendarQuery.data?.news_by_date) return []
    const newsByDate = returnsCalendarQuery.data.news_by_date
    const asOfYear = primaryChart.asOf?.slice(0, 4) || ''
    const points: Array<{ name: string; coord: [string, number]; newsId: number; title: string; score: number }> = []
    primaryChart.dates.forEach((d, idx) => {
      const val = primaryChart.values[idx]
      if (val == null) return
      const fullDate = /^\d{4}-\d{2}-\d{2}$/.test(d) ? d : asOfYear && /^\d{2}-\d{2}$/.test(d) ? `${asOfYear}-${d}` : ''
      const dayNews = fullDate ? newsByDate[fullDate] : undefined
      if (dayNews && dayNews.length > 0) {
        const lead = dayNews[0]
        points.push({
          name: lead.title,
          coord: [d, val],
          newsId: lead.id,
          title: lead.title,
          score: lead.importance_score ?? 0,
        })
      }
    })
    if (points.length <= 35) return points
    const topNewsIds = new Set(
      [...points]
        .sort((a, b) => b.score - a.score)
        .slice(0, 30)
        .map((p) => p.newsId)
    )
    return points.filter((p) => topNewsIds.has(p.newsId))
  }, [asset, showEventMarkers, primaryChart, returnsCalendarQuery.data])

  const factorMarkers = useMemo(() => {
    if (asset !== 'cgb' || !selectedFactor || !primaryChart || !factorDetailQuery.data?.trend_series) return []
    const trend30 = factorDetailQuery.data.trend_series['30d'] ?? []
    const trend365 = factorDetailQuery.data.trend_series['365d'] ?? []
    const byDate = new Map<string, { total: number; positive: number; negative: number }>()
    for (const pt of [...trend365, ...trend30]) {
      if (pt.total > 0) {
        byDate.set(pt.date, { total: pt.total, positive: pt.positive, negative: pt.negative })
      }
    }
    const asOfYear = primaryChart.asOf?.slice(0, 4) || ''
    const points: Array<{
      name: string
      coord: [string, number]
      factorId: number
      symbol: string
      symbolSize: number
      itemStyle: { color: string; borderColor: string; borderWidth: number }
      label: { show: boolean; formatter: string; color: string; fontSize: number; fontWeight: number }
    }> = []
    primaryChart.dates.forEach((d, idx) => {
      const val = primaryChart.values[idx]
      if (val == null) return
      const fullDate = /^\d{4}-\d{2}-\d{2}$/.test(d) ? d : asOfYear && /^\d{2}-\d{2}$/.test(d) ? `${asOfYear}-${d}` : ''
      const hit = fullDate ? byDate.get(fullDate) : undefined
      if (hit) {
        points.push({
          name: `因子「${selectedFactor.name}」触发 ${hit.total} 次（利多${hit.positive}/利空${hit.negative}）`,
          coord: [d, val],
          factorId: selectedFactor.id,
          symbol: 'diamond',
          symbolSize: 16,
          itemStyle: { color: '#2b2418', borderColor: '#e7b66f', borderWidth: 1.4 },
          label: { show: true, formatter: 'F', color: '#e7b66f', fontSize: 9, fontWeight: 700 },
        })
      }
    })
    return points.slice(-16)
  }, [asset, selectedFactor, primaryChart, factorDetailQuery.data])

  const allMarkers = useMemo(() => [...eventMarkers, ...factorMarkers], [eventMarkers, factorMarkers])

  const compareCatalog = useMemo(() => buildCompareCatalog(macroOptions), [macroOptions])
  const loadedCompareList = useCompareSeriesLoader(compareKeys, compareCatalog)

  const alignedCompareList = useMemo(() => {
    if (!primaryChart || loadedCompareList.length === 0) return []
    const asOfYear = primaryChart.asOf?.slice(0, 4) || ''
    return loadedCompareList.map((item) => ({
      ...item,
      alignedValues: alignSeriesToDates(primaryChart.dates, item.dates, item.values, asOfYear),
    }))
  }, [primaryChart, loadedCompareList])

  const chartOption = useMemo(() => {
    if (!primaryChart || primaryChart.dates.length < 2) return null
    const validVals = primaryChart.values.filter((v): v is number => v !== null)
    const lastVal = validVals.length ? validVals[validVals.length - 1] : null
    const fmtPrimary = (v: number) =>
      primaryChart.unit === '%'
        ? `${v.toFixed(3)}%`
        : primaryChart.unit
          ? `${v.toFixed(1)}${primaryChart.unit}`
          : v.toFixed(3)

    const markLines: Array<Record<string, unknown>> = []
    if (lastVal !== null) {
      markLines.push({
        yAxis: lastVal,
        lineStyle: { color: '#494b56', type: 'dashed', width: 1 },
        label: {
          show: true,
          position: 'end',
          backgroundColor: '#2a2b32',
          color: '#f0f0f2',
          padding: [2, 5],
          borderRadius: 3,
          fontSize: 10,
          fontFamily: 'ui-monospace, Consolas, monospace',
          formatter: () => fmtPrimary(lastVal),
        },
      })
    }
    if (asset === 'futures') {
      markLines.push({
        yAxis: 1.0,
        lineStyle: { color: '#565864', type: 'dotted', width: 1 },
        label: {
          show: true,
          position: 'insideStartTop',
          color: '#7c7e88',
          fontSize: 9,
          formatter: '多空均衡 1.0',
        },
      })
    }
    if (activeIndicators.includes('percentiles')) {
      const pcts = computePercentiles(primaryChart.fullValues)
      if (pcts) {
        for (const [lbl, val, col] of [
          ['P75', pcts.p75, '#7c5c64'],
          ['P50', pcts.p50, '#6a6c78'],
          ['P25', pcts.p25, '#4c756b'],
        ] as const) {
          markLines.push({
            yAxis: val,
            lineStyle: { color: col, type: 'dotted', width: 1 },
            label: {
              show: true,
              position: 'insideStartTop',
              color: col,
              fontSize: 9,
              formatter: `${lbl} ${fmtPrimary(val)}`,
            },
          })
        }
      }
    }

    const extraSeries: Array<Record<string, unknown>> = []
    if (activeIndicators.includes('ma5')) {
      extraSeries.push({
        name: 'MA5',
        type: 'line',
        smooth: 0.12,
        showSymbol: false,
        data: computeMovingAverage(primaryChart.values, 5),
        lineStyle: { color: '#e7b66f', width: 1.2 },
        itemStyle: { color: '#e7b66f' },
      })
    }
    if (activeIndicators.includes('ma20')) {
      extraSeries.push({
        name: 'MA20',
        type: 'line',
        smooth: 0.12,
        showSymbol: false,
        data: computeMovingAverage(primaryChart.values, 20),
        lineStyle: { color: '#9bb4f0', width: 1.2 },
        itemStyle: { color: '#9bb4f0' },
      })
    }
    if (activeIndicators.includes('ma60')) {
      extraSeries.push({
        name: 'MA60',
        type: 'line',
        smooth: 0.12,
        showSymbol: false,
        data: computeMovingAverage(primaryChart.values, 60),
        lineStyle: { color: '#c792ea', width: 1.2 },
        itemStyle: { color: '#c792ea' },
      })
    }
    alignedCompareList.forEach((comp) => {
      const sameUnit = comp.unit === primaryChart.unit
      extraSeries.push({
        name: comp.label,
        type: 'line',
        yAxisIndex: sameUnit ? 0 : 1,
        smooth: 0.12,
        showSymbol: false,
        connectNulls: true,
        data: comp.alignedValues,
        lineStyle: { color: comp.color, width: 1.5, type: 'dashed' },
        itemStyle: { color: comp.color },
      })
    })

    const secondaryAxisItem = alignedCompareList.find((c) => c.unit !== primaryChart.unit)
    const yAxes: Array<Record<string, unknown>> = [
      {
        type: 'value',
        position: 'right',
        scale: true,
        splitNumber: 5,
        axisLabel: {
          color: '#7c7e88',
          fontSize: 10,
          fontFamily: 'ui-monospace, Consolas, monospace',
          formatter: (v: number) => (primaryChart.unit === '%' ? `${v.toFixed(2)}%` : `${v}${primaryChart.unit}`),
        },
        axisTick: { show: false },
        axisLine: { show: true, lineStyle: { color: '#26272e' } },
        splitLine: { lineStyle: { color: '#1b1c22' } },
      },
    ]
    if (secondaryAxisItem) {
      yAxes.push({
        type: 'value',
        position: 'left',
        scale: true,
        splitNumber: 5,
        axisLabel: {
          color: secondaryAxisItem.color,
          fontSize: 10,
          fontFamily: 'ui-monospace, Consolas, monospace',
          formatter: (v: number) =>
            secondaryAxisItem.unit === '%' ? `${v.toFixed(2)}%` : `${v}${secondaryAxisItem.unit}`,
        },
        axisTick: { show: false },
        axisLine: { show: true, lineStyle: { color: '#26272e' } },
        splitLine: { show: false },
      })
    }

    if (activeIndicators.includes('dailyBars')) {
      const barAxisIndex = yAxes.length
      const scale = primaryChart.unit === '%' ? 100 : 1
      const barUnit = primaryChart.unit === '%' ? 'bp' : primaryChart.unit
      const deltas = primaryChart.values.map((v, idx) => {
        if (idx === 0 || v == null || primaryChart.values[idx - 1] == null) return 0
        return Number(((v - (primaryChart.values[idx - 1] as number)) * scale).toFixed(2))
      })
      const maxAbs = Math.max(...deltas.map((d) => Math.abs(d)), 1)
      yAxes.push({
        type: 'value',
        show: false,
        min: -maxAbs * 4.2,
        max: maxAbs * 4.2,
      })
      extraSeries.push({
        name: `日变动${barUnit ? ` (${barUnit})` : ''}`,
        type: 'bar',
        yAxisIndex: barAxisIndex,
        barMaxWidth: 8,
        data: deltas.map((d) => ({
          value: d,
          itemStyle: {
            color:
              d > 0 ? 'rgba(247, 118, 142, 0.42)' : d < 0 ? 'rgba(101, 201, 178, 0.42)' : 'rgba(140, 142, 153, 0.25)',
          },
        })),
      })
    }

    return {
      animationDuration: 240,
      brush: CHART_BRUSH_OPTION,
      tooltip: {
        trigger: 'axis',
        confine: true,
        extraCssText: 'z-index: 15 !important;',
        backgroundColor: '#18181c',
        borderColor: '#32333b',
        textStyle: { color: '#ececef', fontSize: 11, fontFamily: 'ui-monospace, Consolas, monospace' },
        axisPointer: {
          type: 'cross',
          lineStyle: { color: '#454650', type: 'dashed' },
          crossStyle: { color: '#454650' },
        },
      },
      grid: { left: secondaryAxisItem ? 58 : 28, right: 88, top: 44, bottom: 26 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: primaryChart.dates,
        axisLabel: {
          color: '#6e707a',
          fontSize: 10,
          hideOverlap: true,
          fontFamily: 'ui-monospace, Consolas, monospace',
        },
        axisTick: { show: false },
        axisLine: { lineStyle: { color: '#26272e' } },
        splitLine: { show: true, lineStyle: { color: '#191a1f' } },
      },
      yAxis: yAxes,
      series: [
        {
          name: primaryChart.metricLabel,
          type: 'line',
          yAxisIndex: 0,
          smooth: 0.12,
          showSymbol: false,
          data: primaryChart.values,
          lineStyle: { color: primaryChart.color, width: 1.9 },
          itemStyle: { color: primaryChart.color },
          areaStyle: {
            color: {
              type: 'linear',
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: 'rgba(101, 201, 178, 0.14)' },
                { offset: 1, color: 'rgba(101, 201, 178, 0.00)' },
              ],
            },
          },
          markPoint:
            allMarkers.length > 0
              ? {
                  symbol: 'circle',
                  symbolSize: 18,
                  itemStyle: { color: '#22242c', borderColor: '#65c9b2', borderWidth: 1.2 },
                  label: { show: true, formatter: 'E', color: '#65c9b2', fontSize: 10, fontWeight: 700 },
                  data: allMarkers,
                }
              : undefined,
          markLine:
            markLines.length > 0
              ? {
                  silent: true,
                  symbol: 'none',
                  data: markLines,
                }
              : undefined,
          markArea: buildRangeMarkArea(rangeStart, rangeEnd),
        },
        ...extraSeries,
      ],
    }
  }, [primaryChart, allMarkers, activeIndicators, alignedCompareList, rangeStart, rangeEnd])

  const handleBrushEnd = (params: { areas?: Array<{ coordRange?: [number, number]; range?: [number, number] }> }) => {
    if (!primaryChart) return
    const next = parseBrushEndSelection(params, primaryChart.dates)
    if (next) {
      setRangeStart(next.start)
      setRangeEnd(next.end)
      setRangeAnchorX(next.anchorX)
      clearChartBrush(chartInstanceRef.current)
      chartInstanceRef.current?.dispatchAction?.({ type: 'hideTip' })
    } else {
      setRangeStart('')
      setRangeEnd('')
      setRangeAnchorX(null)
    }
  }

  const handleChartReady = (instance: {
    dispatchAction?: (action: { type: string; [key: string]: unknown }) => void
  }) => {
    chartInstanceRef.current = instance
    activateChartBrush(instance)
  }

  useEffect(() => {
    if (chartInstanceRef.current && chartOption) {
      activateChartBrush(chartInstanceRef.current)
    }
  }, [chartOption])

  const isPrimaryLoading =
    (asset === 'cgb' && cgbQuery.isLoading) ||
    (asset === 'credit' && creditQuery.isLoading) ||
    (asset === 'futures' && (futuresOverviewQuery.isLoading || futuresTrendQuery.isLoading)) ||
    (asset === 'ust' && ustQuery.isLoading)

  const isPrimaryError =
    (asset === 'cgb' && cgbQuery.isError) ||
    (asset === 'credit' && creditQuery.isError) ||
    (asset === 'futures' && futuresOverviewQuery.isError) ||
    (asset === 'ust' && ustQuery.isError)

  const retryPrimary = () => {
    if (asset === 'cgb') void cgbQuery.refetch()
    else if (asset === 'credit') void creditQuery.refetch()
    else if (asset === 'futures') {
      void futuresOverviewQuery.refetch()
      void futuresTrendQuery.refetch()
    } else void ustQuery.refetch()
  }

  const relevantCards = useMemo(() => {
    const all = cardsQuery.data?.items ?? []
    const targetKey = ASSET_CARD_KEYS[asset]
    return [...all].sort((a, b) => (a.asset_key === targetKey ? 0 : 1) - (b.asset_key === targetKey ? 0 : 1))
  }, [cardsQuery.data, asset])

  const quickSelectors =
    asset === 'cgb'
      ? CGB_TERMS
      : asset === 'credit'
        ? CREDIT_TERMS
        : asset === 'ust'
          ? UST_TERMS
          : FUTURES_VARIETIES.map((v) => v.code)

  return (
    <section className="tv-terminal" aria-label={meta.boardName}>
      {/* Slim TradingView-style top toolbar */}
      <header className="tv-toolbar">
        <div className="tv-toolbar-left">
          <strong className="tv-symbol">{meta.assetLabel}</strong>
          <span className="tv-divider" aria-hidden="true" />
          <div className="tv-tenor-strip" role="group" aria-label="期限或品种切换">
            {quickSelectors.map((code) => {
              const active = asset === 'futures' ? activeVariety === code : activeTenor === code
              return (
                <button
                  key={code}
                  type="button"
                  className={active ? 'active' : ''}
                  onClick={() => {
                    if (asset === 'futures') {
                      onChangeVariety(code)
                      setSelectedContract('')
                    } else onChangeTenor(code)
                    setRangeStart('')
                    setRangeEnd('')
                  }}
                >
                  {code}
                </button>
              )
            })}
          </div>
          {asset === 'futures' &&
            (futuresOverviewQuery.data?.contracts ?? []).filter((c) => c.variety === activeVariety).length > 1 && (
              <select
                className="tv-tool-select"
                style={{ maxWidth: 112 }}
                aria-label="选择期货合约"
                value={selectedContract}
                onChange={(e) => {
                  setSelectedContract(e.target.value)
                  resetRange()
                }}
              >
                <option value="">主力合约</option>
                {(futuresOverviewQuery.data?.contracts ?? [])
                  .filter((c) => c.variety === activeVariety)
                  .map((c) => (
                    <option key={c.contract} value={c.contract}>
                      {c.contract}
                    </option>
                  ))}
              </select>
            )}
          {asset === 'ust' && (
            <div className="tv-mini-tabs" role="group" aria-label="美债主图指标切换">
              <button
                type="button"
                className={ustMetric === 'us' ? 'active' : ''}
                onClick={() => {
                  setUstMetric('us')
                  resetRange()
                }}
              >
                美债收益率
              </button>
              <button
                type="button"
                className={ustMetric === 'spread' ? 'active' : ''}
                onClick={() => {
                  setUstMetric('spread')
                  resetRange()
                }}
              >
                中美利差
              </button>
            </div>
          )}
        </div>
        <div className="tv-toolbar-right" ref={toolbarRightRef}>
          <div className="tv-alert-wrap">
            <button
              type="button"
              className={'tv-tool-btn' + (activeIndicators.length > 0 || openMenu === 'indicators' ? ' active' : '')}
              onClick={() => setOpenMenu((v) => (v === 'indicators' ? null : 'indicators'))}
              title="在主图叠加均线、分位线、日变动柱图或事件打点"
            >
              指标{activeIndicators.length > 0 ? ` (${activeIndicators.length})` : ''}
            </button>
            {openMenu === 'indicators' && (
              <div className="tv-indicator-popover" role="menu" aria-label="主图叠加指标">
                {(
                  [
                    ['ma5', 'MA5 均线'],
                    ['ma20', 'MA20 均线'],
                    ['ma60', 'MA60 均线'],
                    ['percentiles', '历史分位 (P25/50/75)'],
                    ['dailyBars', '日变动柱图 (类似成交量)'],
                  ] as const
                ).map(([key, label]) => (
                  <label key={key} className="tv-indicator-item">
                    <input
                      type="checkbox"
                      checked={activeIndicators.includes(key)}
                      onChange={() => toggleIndicator(key)}
                    />
                    <span>{label}</span>
                  </label>
                ))}
                {asset === 'cgb' && (
                  <label
                    className="tv-indicator-item"
                    style={{ borderTop: '1px solid #262730', paddingTop: 6, marginTop: 2 }}
                  >
                    <input type="checkbox" checked={showEventMarkers} onChange={() => setShowEventMarkers((v) => !v)} />
                    <span>重要新闻事件打点 (E)</span>
                  </label>
                )}
              </div>
            )}
          </div>
          <div className="tv-alert-wrap">
            <button
              type="button"
              className={'tv-tool-btn' + (compareKeys.length > 0 || openMenu === 'compare' ? ' active' : '')}
              onClick={() => setOpenMenu((v) => (v === 'compare' ? null : 'compare'))}
              title="叠加对比任意债市品种或宏观指标（支持多条）"
            >
              + 对比{compareKeys.length > 0 ? ` (${compareKeys.length})` : ''}
            </button>
            {openMenu === 'compare' && (
              <ComparePickerPopover
                catalog={compareCatalog}
                selectedKeys={compareKeys}
                onToggleKey={toggleCompareKey}
                onClearAll={() => setCompareKeys([])}
                onClose={() => setOpenMenu(null)}
              />
            )}
          </div>
          <button
            type="button"
            className={'tv-tool-btn' + (splitSymbol ? ' active' : '')}
            onClick={() => setSplitSymbol((prev) => (prev ? '' : asset === 'ust' ? 'cgb:10Y' : 'ust:10Y'))}
            title="开启/关闭双图并排分屏"
          >
            {splitSymbol ? '双图 ✓' : '双图'}
          </button>
          <label className="tv-macro-select-wrap" title="在主图下方叠加宏观指标副图">
            <select
              aria-label="叠加宏观指标副图"
              className="tv-tool-select"
              value={selectedMacroCode}
              onChange={(e) => setSelectedMacroCode(e.target.value)}
            >
              <option value="">+ 宏观副图</option>
              {macroOptions.map((item) => (
                <option key={item.code} value={item.code}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <div className="tv-alert-wrap">
            <button
              type="button"
              className={'tv-tool-btn' + (openMenu === 'alerts' ? ' active' : '')}
              onClick={() => setOpenMenu((v) => (v === 'alerts' ? null : 'alerts'))}
              aria-label="监控预警"
            >
              预警
              {(alertsQuery.data?.items?.filter((a) => a.status === 'triggered' || a.status === 'unread').length ?? 0) >
                0 && (
                <span className="tv-alert-dot">
                  {alertsQuery.data?.items?.filter((a) => a.status === 'triggered' || a.status === 'unread').length}
                </span>
              )}
            </button>
            {openMenu === 'alerts' && (
              <TerminalAlertsPopover
                asset={asset}
                assetLabel={meta.assetLabel}
                instrumentId={asset === 'futures' ? activeVariety : activeTenor}
                latestDisplay={primaryChart?.latestDisplay}
                unit={primaryChart?.unit}
                dataSource={primaryChart?.source}
                alerts={alertsQuery.data?.items ?? []}
                onRefreshAlerts={() => void alertsQuery.refetch()}
                onClose={() => setOpenMenu(null)}
              />
            )}
          </div>
          {asset !== 'cgb' && (
            <button
              type="button"
              className="tv-tool-btn"
              disabled={syncDataMutation.isPending}
              onClick={() => syncDataMutation.mutate()}
              title={`从官方数据源同步最新${meta.assetLabel}数据`}
            >
              {syncDataMutation.isPending ? '同步中…' : '↻ 同步'}
            </button>
          )}
          <Link to={meta.infoUrl} className="tv-tool-btn">
            完整数据 ↗
          </Link>
          <button
            type="button"
            className={'tv-tool-btn' + (inspectorCollapsed ? ' active' : '')}
            onClick={() => setInspectorCollapsed((v) => !v)}
            title={inspectorCollapsed ? '展开右侧研究栏' : '收起右侧研究栏，大图全屏查看'}
          >
            {inspectorCollapsed ? '展开侧栏 ◧' : '收起侧栏 ◨'}
          </button>
        </div>
      </header>

      {/* Edge-to-edge 2-column TradingView layout */}
      <div className={'tv-workspace' + (inspectorCollapsed ? ' is-collapsed' : '')}>
        <div className="tv-chart-column">
          {asset === 'cgb' && (
            <CgbCurveTickerStrip
              yields={cgbQuery.data?.yields}
              activeTenor={activeTenor}
              onSelectTenor={(next) => {
                onChangeTenor(next)
                resetRange()
              }}
            />
          )}

          {/* Primary Chart Pane with inline TradingView-style OHLC legend */}
          <div className="tv-chart-pane">
            {primaryChart && (
              <div className="tv-chart-legend">
                <span className="tv-legend-title">{primaryChart.title}</span>
                <strong className="tv-legend-value">{primaryChart.latestDisplay}</strong>
                <em className={`tv-legend-chg is-${primaryChart.changeSign}`}>{primaryChart.changeDisplay}</em>
                <small>
                  {primaryChart.source} · 截至 {primaryChart.asOf}
                  {/^\d{4}-\d{2}-\d{2}$/.test(primaryChart.asOf) &&
                    Date.now() - Date.parse(primaryChart.asOf) > 5 * 86400 * 1000 && (
                      <span className="tv-stale-pill" title="距当前已超过 5 天，可点击右上角同步按钮刷新">
                        偏旧
                      </span>
                    )}
                </small>
                {syncNotice && <span className="tv-sync-pill">{syncNotice}</span>}
                {asset === 'cgb' && selectedFactor && (
                  <span className="tv-factor-pin-pill">
                    <span>因子打点：{selectedFactor.name}</span>
                    <button type="button" onClick={() => onOpenFactor(selectedFactor.id)} title="查看因子详情">
                      详情
                    </button>
                    <button type="button" onClick={() => setSelectedFactor(null)} aria-label="清除因子打点">
                      ×
                    </button>
                  </span>
                )}
                {alignedCompareList.map((comp) => (
                  <span key={comp.key} className="tv-compare-chip">
                    <i style={{ background: comp.color }} />
                    <span>{comp.label}</span>
                    <button type="button" onClick={() => toggleCompareKey(comp.key)} aria-label={`移除 ${comp.label}`}>
                      ×
                    </button>
                  </span>
                ))}
              </div>
            )}

            {isPrimaryLoading ? (
              <div className="tv-chart-skeleton">
                <Skeleton height="340px" variant="rectangular" />
              </div>
            ) : isPrimaryError ? (
              <div className="tv-empty-state">
                {meta.assetLabel}数据加载失败
                <button type="button" onClick={retryPrimary}>
                  重试
                </button>
              </div>
            ) : chartOption ? (
              <div className={splitSymbol ? 'tv-chart-split-grid' : ''}>
                <div className="tv-chart-canvas-wrap">
                  <ReactECharts
                    opts={CHART_OPTS}
                    option={chartOption}
                    notMerge={true}
                    style={lowerCollapsed ? { height: 470 } : CHART_STYLE}
                    onChartReady={handleChartReady}
                    onEvents={{
                      brushEnd: handleBrushEnd,
                      click: (params: { componentType?: string; data?: { newsId?: number; factorId?: number } }) => {
                        if (params?.componentType === 'markPoint' && params?.data?.newsId) {
                          onOpenNews(params.data.newsId)
                        } else if (params?.componentType === 'markPoint' && params?.data?.factorId) {
                          onOpenFactor(params.data.factorId)
                        }
                      },
                    }}
                  />
                  {primaryChart && (
                    <ChartRangePopover
                      assetLabel={meta.assetLabel}
                      metricLabel={primaryChart.metricLabel}
                      tenor={primaryChart.tenor}
                      unit={primaryChart.unit}
                      dates={primaryChart.dates}
                      values={primaryChart.values}
                      rangeStart={rangeStart}
                      rangeEnd={rangeEnd}
                      anchorX={rangeAnchorX}
                      onClose={resetRange}
                      onAskInline={(prompt) => {
                        setInspectorCollapsed(false)
                        onChangeSideTab('ai')
                        setPendingAiPrompt({ id: Date.now(), text: prompt })
                      }}
                    />
                  )}
                </div>
                {splitSymbol && (
                  <DynamicSplitChartPane
                    symbolKey={splitSymbol}
                    catalog={compareCatalog}
                    range={range}
                    onChangeSymbol={(next) => setSplitSymbol(next)}
                    onClose={() => setSplitSymbol('')}
                  />
                )}
              </div>
            ) : (
              <div className="tv-empty-state">当前时间窗口样本不足（需至少 2 个有效交易日）</div>
            )}

            {/* TradingView-style bottom range bar */}
            <div className="tv-chart-footer">
              <div className="tv-range-strip" role="group" aria-label="时间窗口">
                {(
                  [
                    ['15d', '15D'],
                    ['30d', '1M'],
                    ['90d', '3M'],
                    ['all', 'All'],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    className={range === key ? 'active' : ''}
                    onClick={() => {
                      onChangeRange(key)
                      resetRange()
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <span className="tv-footer-meta">在图上按住左键横向框选区间，即可弹出 AI 追问菜单</span>
            </div>

            {primaryChart && (
              <MarketHorizonStrip
                dates={primaryChart.fullDates}
                values={primaryChart.fullValues}
                unit={primaryChart.unit}
                label={primaryChart.title}
              />
            )}
          </div>

          {selectedMacroItem && (
            <MacroIndicatorSubPane
              code={selectedMacroItem.code}
              name={selectedMacroItem.name}
              onClose={() => setSelectedMacroCode('')}
              onAskInline={(prompt) => {
                setInspectorCollapsed(false)
                onChangeSideTab('ai')
                setPendingAiPrompt({ id: Date.now(), text: prompt })
              }}
            />
          )}

          {/* Docked Lower Pane: TradingView-style tabbed table / curve / backtest */}
          <div className="tv-lower-pane" aria-label={`${meta.boardName}关键指标表`}>
            <header className="tv-pane-head">
              {asset === 'cgb' ? (
                <div className="tv-lower-tabs" role="tablist" aria-label="底部研究面板">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'table'}
                    className={lowerTab === 'table' ? 'active' : ''}
                    onClick={() => setLowerTab('table')}
                  >
                    各期限收益率
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'curves'}
                    className={lowerTab === 'curves' ? 'active' : ''}
                    onClick={() => setLowerTab('curves')}
                  >
                    多日期曲线叠加
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'performance'}
                    className={lowerTab === 'performance' ? 'active' : ''}
                    onClick={() => setLowerTab('performance')}
                  >
                    近期表现
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'backtest'}
                    className={lowerTab === 'backtest' ? 'active' : ''}
                    onClick={() => setLowerTab('backtest')}
                  >
                    因子回测速览
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'forecast'}
                    className={lowerTab === 'forecast' ? 'active' : ''}
                    onClick={() => setLowerTab('forecast')}
                  >
                    预测复盘
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'screener'}
                    className={lowerTab === 'screener' ? 'active' : ''}
                    onClick={() => setLowerTab('screener')}
                  >
                    因子筛选
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'macro'}
                    className={lowerTab === 'macro' ? 'active' : ''}
                    onClick={() => setLowerTab('macro')}
                  >
                    宏观对比
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'calendar'}
                    className={lowerTab === 'calendar' ? 'active' : ''}
                    onClick={() => setLowerTab('calendar')}
                  >
                    收益日历
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'portfolio'}
                    className={lowerTab === 'portfolio' ? 'active' : ''}
                    onClick={() => setLowerTab('portfolio')}
                  >
                    组合持仓
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'watchlist'}
                    className={lowerTab === 'watchlist' ? 'active' : ''}
                    onClick={() => setLowerTab('watchlist')}
                  >
                    关注透视
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'strategy'}
                    className={lowerTab === 'strategy' ? 'active' : ''}
                    onClick={() => setLowerTab('strategy')}
                  >
                    策略库
                  </button>
                </div>
              ) : (
                <div className="tv-lower-tabs" role="tablist" aria-label="底部研究面板">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={
                      lowerTab !== 'detail' &&
                      lowerTab !== 'performance' &&
                      lowerTab !== 'screener' &&
                      lowerTab !== 'macro' &&
                      lowerTab !== 'portfolio' &&
                      lowerTab !== 'watchlist' &&
                      lowerTab !== 'strategy'
                    }
                    className={
                      lowerTab !== 'detail' &&
                      lowerTab !== 'performance' &&
                      lowerTab !== 'screener' &&
                      lowerTab !== 'macro' &&
                      lowerTab !== 'portfolio' &&
                      lowerTab !== 'watchlist' &&
                      lowerTab !== 'strategy'
                        ? 'active'
                        : ''
                    }
                    onClick={() => setLowerTab('table')}
                  >
                    {asset === 'credit'
                      ? '信用债整体利差期限表'
                      : asset === 'futures'
                        ? '国债期货会员持仓对比'
                        : '美债与中美利差期限表'}
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'detail'}
                    className={lowerTab === 'detail' ? 'active' : ''}
                    onClick={() => setLowerTab('detail')}
                  >
                    {asset === 'credit'
                      ? '分位与曲线对照'
                      : asset === 'futures'
                        ? '前20席位与多空对比'
                        : '分位与曲线形态'}
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'performance'}
                    className={lowerTab === 'performance' ? 'active' : ''}
                    onClick={() => setLowerTab('performance')}
                  >
                    近期表现
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'screener'}
                    className={lowerTab === 'screener' ? 'active' : ''}
                    onClick={() => setLowerTab('screener')}
                  >
                    因子筛选
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'macro'}
                    className={lowerTab === 'macro' ? 'active' : ''}
                    onClick={() => setLowerTab('macro')}
                  >
                    宏观对比
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'portfolio'}
                    className={lowerTab === 'portfolio' ? 'active' : ''}
                    onClick={() => setLowerTab('portfolio')}
                  >
                    组合持仓
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'watchlist'}
                    className={lowerTab === 'watchlist' ? 'active' : ''}
                    onClick={() => setLowerTab('watchlist')}
                  >
                    关注透视
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={lowerTab === 'strategy'}
                    className={lowerTab === 'strategy' ? 'active' : ''}
                    onClick={() => setLowerTab('strategy')}
                  >
                    策略库
                  </button>
                </div>
              )}
              <span className="tv-pane-head-right">
                {asset === 'cgb' && lowerTab === 'backtest' && !lowerCollapsed ? (
                  <Link to="/backtest" className="tv-pane-link">
                    完整因子回测 ↗
                  </Link>
                ) : null}
                <button
                  type="button"
                  className="tv-pane-collapse-btn"
                  onClick={() => setLowerCollapsed((v) => !v)}
                  title={lowerCollapsed ? '展开底部研究面板' : '收起底部面板，放大主图高度'}
                >
                  {lowerCollapsed ? '▸ 展开面板' : '▾ 收起'}
                </button>
              </span>
            </header>

            {!lowerCollapsed && (
              <>
                {asset === 'cgb' && lowerTab === 'curves' && (
                  <div className="tv-curve-pane">
                    <YieldCurveComparisonPanel
                      latestTradeDate={cgbQuery.data?.yields.data_as_of ?? undefined}
                      selectedTerm={activeTenor}
                      onSelectTerm={(next) => {
                        onChangeTenor(next)
                        resetRange()
                      }}
                    />
                  </div>
                )}

                {asset === 'cgb' && lowerTab === 'forecast' && (
                  <ForecastReviewPane
                    diagnosis={forecastDiagnosisQuery.data}
                    history={forecastHistoryQuery.data?.history}
                    isLoading={forecastDiagnosisQuery.isLoading || forecastHistoryQuery.isLoading}
                    onOpenForecastDate={(date) =>
                      setDocDrawer({
                        type: 'forecast',
                        reports: forecastQuery.data?.reports,
                        initialDate: date,
                      })
                    }
                    onOpenForecastCalendar={() =>
                      setDocDrawer({
                        type: 'forecast',
                        reports: forecastQuery.data?.reports,
                        openCalendar: true,
                      })
                    }
                  />
                )}

                {lowerTab === 'screener' && (
                  <FactorScreenerPane
                    asset={asset}
                    pinnedFactorId={selectedFactor?.id ?? null}
                    onPinFactor={(id, name) => setSelectedFactor((prev) => (prev?.id === id ? null : { id, name }))}
                    onOpenFactor={onOpenFactor}
                    onOpenResearchFactor={onOpenResearchFactor}
                  />
                )}

                {lowerTab === 'macro' && (
                  <MacroCompareDockPane onPinMacroSubPane={(code) => setSelectedMacroCode(code)} />
                )}

                {lowerTab === 'portfolio' && <TerminalPortfolioDockPane asset={asset} />}

                {lowerTab === 'watchlist' && (
                  <TerminalWatchlistAnalyticsPane
                    onOpenNews={onOpenNews}
                    onOpenFactor={onOpenFactor}
                    onOpenResearchFactor={onOpenResearchFactor}
                    onPinMacroSubPane={(code) => setSelectedMacroCode(code)}
                  />
                )}

                {lowerTab === 'strategy' && (
                  <TerminalStrategyDockPane
                    asset={asset}
                    onOpenStrategy={(id) => setDocDrawer({ type: 'strategy', id })}
                  />
                )}

                {asset === 'cgb' && lowerTab === 'calendar' && (
                  <ReturnsCalendarPane onOpenNews={onOpenNews} onOpenFactor={onOpenFactor} />
                )}

                {lowerTab === 'performance' && primaryChart && (
                  <AssetPerformanceDockPane
                    assetScope={
                      asset === 'cgb'
                        ? 'cn_gov_bond'
                        : asset === 'credit'
                          ? 'credit_bond'
                          : asset === 'futures'
                            ? 'cn_treasury_futures'
                            : 'us_treasury'
                    }
                    selector={asset === 'futures' ? activeVariety : activeTenor}
                    dates={primaryChart.fullDates}
                    values={primaryChart.fullValues}
                    valueUnit={primaryChart.unit}
                    changeUnit={primaryChart.unit === '%' ? 'bp' : primaryChart.unit}
                    scale={primaryChart.unit === '%' ? 100 : 1}
                    digits={primaryChart.unit === 'bp' ? 1 : 3}
                  />
                )}

                {asset === 'cgb' && lowerTab === 'backtest' && (
                  <TerminalBacktestPane
                    data={backtestQuery.data}
                    holding={backtestHolding}
                    onChangeHolding={setBacktestHolding}
                    isLoading={backtestQuery.isLoading}
                    isError={backtestQuery.isError}
                    onRetry={() => void backtestQuery.refetch()}
                    onOpenFactor={onOpenFactor}
                  />
                )}

                {asset === 'cgb' && lowerTab === 'table' && (
                  <div className="tv-table-wrap">
                    <table className="tv-table">
                      <thead>
                        <tr>
                          <th>期限</th>
                          <th>收益率 (%)</th>
                          <th>变动 (bp)</th>
                          <th>交易日</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(cgbQuery.data?.yields.items ?? []).map((row) => (
                          <tr
                            key={row.period}
                            className={row.period === activeTenor ? 'is-active' : ''}
                            onClick={() => {
                              onChangeTenor(row.period)
                              setRangeStart('')
                              setRangeEnd('')
                            }}
                          >
                            <td>
                              <b>{row.period}</b> <small>{row.label}</small>
                            </td>
                            <td>{row.value.toFixed(3)}%</td>
                            <td className={row.diff_bp > 0 ? 'is-up' : row.diff_bp < 0 ? 'is-down' : ''}>
                              {row.diff_bp > 0 ? '+' : ''}
                              {row.diff_bp.toFixed(1)}bp
                            </td>
                            <td>{row.latest_trade_date}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {asset === 'credit' && lowerTab === 'detail' && <CreditDualCurvePane data={creditQuery.data} />}
                {asset === 'credit' &&
                  lowerTab !== 'detail' &&
                  lowerTab !== 'performance' &&
                  lowerTab !== 'screener' &&
                  lowerTab !== 'macro' &&
                  lowerTab !== 'portfolio' &&
                  lowerTab !== 'watchlist' &&
                  lowerTab !== 'strategy' && (
                    <div className="tv-table-wrap">
                      <table className="tv-table">
                        <thead>
                          <tr>
                            <th>期限</th>
                            <th>状态</th>
                            <th>信用利差 / 信用 / 国债</th>
                            <th>有效日期</th>
                          </tr>
                        </thead>
                        <tbody>
                          {CREDIT_TERMS.map((term) => {
                            const isCurrent = term === activeTenor
                            const latest = isCurrent ? creditQuery.data?.latest : null
                            return (
                              <tr
                                key={term}
                                className={isCurrent ? 'is-active' : ''}
                                onClick={() => {
                                  onChangeTenor(term)
                                  setRangeStart('')
                                  setRangeEnd('')
                                }}
                              >
                                <td>
                                  <b>{term}</b> <small>整体信用曲线</small>
                                </td>
                                <td>{isCurrent ? '当前主图' : '点击切换'}</td>
                                <td>
                                  {latest
                                    ? `${latest.spread_bp.toFixed(1)}bp (${latest.credit.toFixed(2)}% / ${latest.gov.toFixed(2)}%)`
                                    : '—'}
                                </td>
                                <td>{latest?.date ?? '整体口径'}</td>
                              </tr>
                            )
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}

                {asset === 'futures' && lowerTab === 'detail' && (
                  <FuturesRankingPane
                    overview={futuresOverviewQuery.data}
                    variety={activeVariety}
                    selectedContract={selectedContract}
                  />
                )}
                {asset === 'futures' &&
                  lowerTab !== 'detail' &&
                  lowerTab !== 'performance' &&
                  lowerTab !== 'screener' &&
                  lowerTab !== 'macro' &&
                  lowerTab !== 'portfolio' &&
                  lowerTab !== 'watchlist' &&
                  lowerTab !== 'strategy' && (
                    <div className="tv-table-wrap">
                      <table className="tv-table">
                        <thead>
                          <tr>
                            <th>品种</th>
                            <th>多空比</th>
                            <th>多头 / 空头持仓</th>
                            <th>净持仓</th>
                          </tr>
                        </thead>
                        <tbody>
                          {(futuresOverviewQuery.data?.comparison ?? []).map((row) => {
                            const net = row.long_total - row.short_total
                            return (
                              <tr
                                key={row.variety}
                                className={row.variety === activeVariety ? 'is-active' : ''}
                                onClick={() => {
                                  onChangeVariety(row.variety)
                                  setRangeStart('')
                                  setRangeEnd('')
                                }}
                              >
                                <td>
                                  <b>{row.variety}</b> <small>{row.label}</small>
                                </td>
                                <td>{row.ratio !== null ? row.ratio.toFixed(3) : '—'}</td>
                                <td>
                                  {row.long_total.toLocaleString()} / {row.short_total.toLocaleString()}
                                </td>
                                <td className={net > 0 ? 'is-up' : net < 0 ? 'is-down' : ''}>
                                  {net > 0 ? '+' : ''}
                                  {net.toLocaleString()}
                                </td>
                              </tr>
                            )
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}

                {asset === 'ust' && lowerTab === 'detail' && <UstSpreadComparePane data={ustQuery.data} />}
                {asset === 'ust' &&
                  lowerTab !== 'detail' &&
                  lowerTab !== 'performance' &&
                  lowerTab !== 'screener' &&
                  lowerTab !== 'macro' &&
                  lowerTab !== 'portfolio' &&
                  lowerTab !== 'watchlist' &&
                  lowerTab !== 'strategy' && (
                    <div className="tv-table-wrap">
                      <table className="tv-table">
                        <thead>
                          <tr>
                            <th>期限</th>
                            <th>状态</th>
                            <th>美债 / 中债 / 中美利差</th>
                            <th>共同交易日</th>
                          </tr>
                        </thead>
                        <tbody>
                          {UST_TERMS.map((term) => {
                            const isCurrent = term === activeTenor
                            const latest = isCurrent ? ustQuery.data?.latest : null
                            return (
                              <tr
                                key={term}
                                className={isCurrent ? 'is-active' : ''}
                                onClick={() => {
                                  onChangeTenor(term)
                                  setRangeStart('')
                                  setRangeEnd('')
                                }}
                              >
                                <td>
                                  <b>{term}</b> <small>中美期限对照</small>
                                </td>
                                <td>{isCurrent ? '当前主图' : '点击切换'}</td>
                                <td>
                                  {latest
                                    ? `${latest.us.toFixed(3)}% / ${latest.cn.toFixed(3)}% / ${latest.spread_bp.toFixed(0)}bp`
                                    : '—'}
                                </td>
                                <td>{latest?.date ?? '双边共同交易日'}</td>
                              </tr>
                            )
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}
              </>
            )}
          </div>
        </div>

        {/* Right TradingView-style Inspector Column */}
        {!inspectorCollapsed && (
          <aside className="tv-inspector" aria-label="右侧研究资料区">
            <nav className="tv-inspector-tabs" role="tablist" aria-label="右侧研究分区">
              {(
                [
                  ['quotes', '行情'],
                  ['events', '相关动态'],
                  ['signals', '关键信号'],
                  ['research', '我的研究'],
                  ['ai', 'AI 追问'],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={sideTab === key}
                  className={sideTab === key ? 'active' : ''}
                  onClick={() => onChangeSideTab(key)}
                >
                  {label}
                </button>
              ))}
            </nav>

            <div className="tv-inspector-body">
              {sideTab === 'quotes' && (
                <MarketQuotesPanel
                  activeAsset={asset}
                  activeTenor={activeTenor}
                  activeVariety={activeVariety}
                  onSelectInstrument={(nextAsset, opts) => {
                    if (onSelectInstrument) {
                      onSelectInstrument(nextAsset, opts)
                    } else if (nextAsset === 'futures' && opts.variety) {
                      onChangeVariety(opts.variety)
                    } else if (opts.tenor) {
                      onChangeTenor(opts.tenor)
                    }
                    resetRange()
                  }}
                />
              )}

              {sideTab === 'events' && (
                <IntelFeedPanel
                  asset={asset}
                  onOpenNews={onOpenNews}
                  onOpenFactor={onOpenFactor}
                  onOpenPolicy={(id) => setDocDrawer({ type: 'policy', id })}
                  onOpenSummary={(id) => setDocDrawer({ type: 'summary', id })}
                  onAskAi={(prompt) => {
                    setInspectorCollapsed(false)
                    onChangeSideTab('ai')
                    setPendingAiPrompt({ id: Date.now(), text: prompt })
                  }}
                />
              )}

              {sideTab === 'signals' && (
                <div className="tv-inspector-section tv-signals">
                  <button
                    type="button"
                    className="tv-signal-ask-btn"
                    onClick={() => {
                      setInspectorCollapsed(false)
                      onChangeSideTab('ai')
                      setPendingAiPrompt({
                        id: Date.now(),
                        text: `[研究上下文 | 资产：${meta.assetLabel}${primaryChart?.tenor ? ` · ${primaryChart.tenor}` : ''} | 指标：${primaryChart?.metricLabel || meta.boardName} | 数据截至：${primaryChart?.asOf || '最新'}]\n请结合当前关键信号、历史分位和近期驱动，按「判断、依据、反向证据、后续关注」给出精炼研判。`,
                      })
                    }}
                  >
                    <span>✦ AI 解读当前{meta.assetLabel}信号</span>
                    <small>带入上下文 ↗</small>
                  </button>
                  {asset === 'cgb' && cgbQuery.data && (
                    <>
                      <ForecastGaugeCard
                        reports={forecastQuery.data?.reports}
                        diagnosis={forecastDiagnosisQuery.data}
                        onOpenFullReport={
                          forecastQuery.data?.reports?.length
                            ? () => setDocDrawer({ type: 'forecast', reports: forecastQuery.data!.reports })
                            : undefined
                        }
                      />
                      <div className="tv-metric-row">
                        <span>10Y-2Y 期限利差</span>
                        <strong>
                          {cgbQuery.data.yields.spread_10y2y
                            ? `${cgbQuery.data.yields.spread_10y2y.value.toFixed(2)}%`
                            : '—'}
                        </strong>
                      </div>
                      <div className="tv-mini-tabs" style={{ marginBottom: 4 }}>
                        <button
                          type="button"
                          className={cgbSignalFactorMode === 'today' ? 'active' : ''}
                          onClick={() => setCgbSignalFactorMode('today')}
                        >
                          今日打点 Top 5
                        </button>
                        <button
                          type="button"
                          className={cgbSignalFactorMode === 'ranking' ? 'active' : ''}
                          onClick={() => setCgbSignalFactorMode('ranking')}
                        >
                          活跃榜 Top 10
                        </button>
                      </div>

                      {cgbSignalFactorMode === 'today' ? (
                        <div className="tv-factor-pin-list">
                          <div className="tv-subhead">
                            <span>今日活跃因子（点击打点主图）</span>
                            {selectedFactor && (
                              <button type="button" className="tv-clear-link" onClick={() => setSelectedFactor(null)}>
                                清除打点
                              </button>
                            )}
                          </div>
                          {cgbQuery.data.factors.length === 0 ? (
                            <p className="tv-method-copy">暂无活跃因子数据</p>
                          ) : (
                            <ul className="tv-factor-rows">
                              {cgbQuery.data.factors.map((f, idx) => {
                                const pinned = selectedFactor?.id === f.id
                                return (
                                  <li key={f.id} className={pinned ? 'is-pinned' : ''}>
                                    <button
                                      type="button"
                                      className="tv-factor-pin-btn"
                                      onClick={() =>
                                        setSelectedFactor((prev) =>
                                          prev?.id === f.id ? null : { id: f.id, name: f.name }
                                        )
                                      }
                                      title={pinned ? '点击取消主图打点' : '点击在主图叠加该因子历史触发点'}
                                    >
                                      <span className="tv-factor-rank">{idx + 1}</span>
                                      <span className="tv-factor-name">{f.name}</span>
                                      <span className="tv-factor-bar">
                                        <i style={{ width: `${Math.min(100, Math.round(f.activity_score * 100))}%` }} />
                                      </span>
                                      <span className="tv-factor-score">{f.activity_score.toFixed(2)}</span>
                                    </button>
                                    <button
                                      type="button"
                                      className="tv-factor-detail-btn"
                                      onClick={() => onOpenFactor(f.id)}
                                      title="查看因子详情"
                                    >
                                      ↗
                                    </button>
                                  </li>
                                )
                              })}
                            </ul>
                          )}
                        </div>
                      ) : (
                        <FactorActivityRankingCard
                          asset="cgb"
                          pinnedFactorId={selectedFactor?.id ?? null}
                          onPinFactor={(id, name) =>
                            setSelectedFactor((prev) => (prev?.id === id ? null : { id, name }))
                          }
                          onOpenFactor={onOpenFactor}
                          onOpenResearchFactor={(id) => onOpenResearchFactor?.(id)}
                        />
                      )}
                      {cgbQuery.data.ai_summary ? (
                        <AIMarketSummary
                          data={cgbQuery.data.ai_summary}
                          onClick={() => setDocDrawer({ type: 'forecast', reports: forecastQuery.data?.reports })}
                        />
                      ) : (
                        <div className="tv-empty-state">AI 市场摘要暂无数据</div>
                      )}
                    </>
                  )}

                  {asset === 'credit' && (
                    <>
                      <div className="tv-metric-row">
                        <span>{activeTenor} 整体信用利差</span>
                        <strong>
                          {creditQuery.data?.latest ? `${creditQuery.data.latest.spread_bp.toFixed(1)}bp` : '—'}
                        </strong>
                      </div>
                      <div className="tv-metric-row">
                        <span>历史分位 / 均值</span>
                        <strong>
                          {creditQuery.data?.percentile != null ? `${creditQuery.data.percentile.toFixed(1)}%` : '—'}
                          {creditQuery.data?.avg_bp != null ? ` · ${creditQuery.data.avg_bp.toFixed(1)}bp` : ''}
                        </strong>
                      </div>
                      <div className="tv-metric-row">
                        <span>区间极值 / 样本</span>
                        <strong>
                          {creditQuery.data?.min_bp != null && creditQuery.data?.max_bp != null
                            ? `${creditQuery.data.min_bp.toFixed(0)}~${creditQuery.data.max_bp.toFixed(0)}bp`
                            : '—'}{' '}
                          ({creditQuery.data?.sample_size ?? 0}日)
                        </strong>
                      </div>
                      <div className="tv-metric-row">
                        <span>数据日期</span>
                        <strong>{creditQuery.data?.latest?.date ?? '—'}</strong>
                      </div>
                      <p className="tv-method-copy">
                        仅展示整体信用曲线相对同期限国债利差；暂无评级、行业或主体细分数据，不虚构细分排名。
                      </p>
                      <AssetForecastCapabilityCard asset="credit" selector={activeTenor} />
                      <FactorActivityRankingCard
                        asset="credit"
                        onOpenFactor={onOpenFactor}
                        onOpenResearchFactor={(id) => onOpenResearchFactor?.(id)}
                      />
                    </>
                  )}

                  {asset === 'futures' &&
                    (() => {
                      const activeRow = futuresOverviewQuery.data?.comparison.find((c) => c.variety === activeVariety)
                      const netPos = activeRow ? activeRow.long_total - activeRow.short_total : null
                      return (
                        <>
                          <div className="tv-metric-row">
                            <span>{activeVariety} 会员多空比</span>
                            <strong>{activeRow?.ratio != null ? activeRow.ratio.toFixed(3) : '—'}</strong>
                          </div>
                          <div className="tv-metric-row">
                            <span>前20多头 / 空头</span>
                            <strong>
                              {activeRow
                                ? `${activeRow.long_total.toLocaleString()} / ${activeRow.short_total.toLocaleString()}`
                                : '—'}
                            </strong>
                          </div>
                          <div className="tv-metric-row">
                            <span>净持仓</span>
                            <strong className={netPos != null && netPos > 0 ? 'tone-up' : 'tone-down'}>
                              {netPos != null ? `${netPos >= 0 ? '+' : ''}${netPos.toLocaleString()} 手` : '—'}
                            </strong>
                          </div>
                          <div className="tv-metric-row">
                            <span>持仓日期</span>
                            <strong>{futuresOverviewQuery.data?.trade_date ?? '—'}</strong>
                          </div>
                          <p className="tv-method-copy">
                            当前基于中金所前20会员持仓跟踪机构情绪；缺少连续合约 OHLC 与换月口径前不绘制价格 K 线。
                          </p>
                          <AssetForecastCapabilityCard asset="futures" selector={activeVariety} />
                          <FactorActivityRankingCard
                            asset="futures"
                            onOpenFactor={onOpenFactor}
                            onOpenResearchFactor={(id) => onOpenResearchFactor?.(id)}
                          />
                        </>
                      )
                    })()}

                  {asset === 'ust' && (
                    <>
                      <div className="tv-metric-row">
                        <span>{activeTenor} 美债收益率</span>
                        <strong>{ustQuery.data?.latest ? `${ustQuery.data.latest.us.toFixed(3)}%` : '—'}</strong>
                      </div>
                      <div className="tv-metric-row">
                        <span>{activeTenor} 中美利差</span>
                        <strong>
                          {ustQuery.data?.latest ? `${ustQuery.data.latest.spread_bp.toFixed(0)}bp` : '—'}
                        </strong>
                      </div>
                      <div className="tv-metric-row">
                        <span>利差历史分位 / 均值</span>
                        <strong>
                          {ustQuery.data?.percentile != null ? `${ustQuery.data.percentile.toFixed(1)}%` : '—'}
                          {ustQuery.data?.avg_bp != null ? ` · ${ustQuery.data.avg_bp.toFixed(0)}bp` : ''}
                        </strong>
                      </div>
                      <div className="tv-metric-row">
                        <span>数据日期</span>
                        <strong>{ustQuery.data?.latest?.date ?? '—'}</strong>
                      </div>
                      <p className="tv-method-copy">中美利差严格按双边共同有效交易日对齐，不按自然日硬拼。</p>
                      <AssetForecastCapabilityCard asset="ust" selector={activeTenor} />
                      <FactorActivityRankingCard
                        asset="ust"
                        onOpenFactor={onOpenFactor}
                        onOpenResearchFactor={(id) => onOpenResearchFactor?.(id)}
                      />
                    </>
                  )}
                </div>
              )}

              {sideTab === 'research' && (
                <div className="tv-inspector-section tv-research-list">
                  <div className="tv-subhead">
                    <span>我的关注</span>
                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                      <button
                        type="button"
                        className="tv-clear-link"
                        onClick={() => {
                          setLowerTab('watchlist')
                          setLowerCollapsed(false)
                        }}
                      >
                        透视图表
                      </button>
                      <Link to="/watchlist">管理 ↗</Link>
                    </div>
                  </div>
                  <TerminalWatchlistPanel
                    items={watchlistQuery.data?.items ?? []}
                    isLoading={watchlistQuery.isLoading}
                    onOpenNews={onOpenNews}
                    onOpenFactor={onOpenFactor}
                    onOpenResearchFactor={onOpenResearchFactor}
                    onPinMacroSubPane={(code) => setSelectedMacroCode(code)}
                    onSelectInstrument={(nextAsset, opts) => {
                      if (onSelectInstrument) {
                        onSelectInstrument(nextAsset, opts)
                      } else if (nextAsset === 'futures' && opts.variety) {
                        onChangeVariety(opts.variety)
                      } else if (opts.tenor) {
                        onChangeTenor(opts.tenor)
                      }
                      resetRange()
                    }}
                  />

                  <div className="tv-subhead">
                    <span>研究组合与持仓敞口</span>
                    <Link to="/portfolio">组合管理 ↗</Link>
                  </div>
                  <PortfolioExposureCard
                    asset={asset}
                    assetLabel={meta.assetLabel}
                    portfolios={portfoliosQuery.data?.items ?? []}
                    primaryDetail={primaryPortfolioDetailQuery.data}
                    isLoading={portfoliosQuery.isLoading}
                  />

                  <div className="tv-subhead">
                    <span>最新 AI 策略</span>
                    <Link to="/strategy">策略生成 ↗</Link>
                  </div>
                  {strategiesQuery.isLoading ? (
                    <Skeleton height="64px" variant="rectangular" />
                  ) : (strategiesQuery.data?.items ?? []).length === 0 ? (
                    <p className="tv-method-copy">暂无策略记录；前往策略生成页可基于当前债市观点生成量化策略。</p>
                  ) : (
                    <ul className="tv-event-list">
                      {(strategiesQuery.data?.items ?? []).slice(0, 3).map((st) => (
                        <li key={st.id}>
                          <button type="button" onClick={() => setDocDrawer({ type: 'strategy', id: st.id })}>
                            <div className="tv-event-row-top">
                              <span className="tv-event-tag">
                                {st.summary?.instrument || st.instrument || '债市策略'}
                              </span>
                              <time>
                                {st.summary?.annual_return ? `年化 ${st.summary.annual_return}` : ''}
                                {st.summary?.verdict_passed ? ' · 通过' : ''}
                              </time>
                            </div>
                            <strong>{st.title}</strong>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}

                  <div className="tv-subhead">
                    <span>已保存的研究卡</span>
                    <Link to="/file-library">文件库 ↗</Link>
                  </div>
                  {cardsQuery.isLoading ? (
                    <Skeleton height="80px" variant="rectangular" />
                  ) : relevantCards.length === 0 ? (
                    <p className="tv-method-copy">暂无研究卡；在对话中点击「保存为研究卡」即可归档至此。</p>
                  ) : (
                    <ul className="tv-event-list">
                      {relevantCards.slice(0, 5).map((card) => (
                        <li key={card.id}>
                          <button type="button" onClick={() => setDocDrawer({ type: 'card', id: card.id })}>
                            <div className="tv-event-row-top">
                              <span className="tv-event-tag">{card.asset_label || '债市综合'}</span>
                              <time>{card.date_range || (card.created_at || '').slice(0, 10)}</time>
                            </div>
                            <strong>{card.title}</strong>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}

                  <div className="tv-subhead">
                    <span>最近文件库资料</span>
                    <Link to="/file-library">全部 ↗</Link>
                  </div>
                  {filesQuery.isLoading ? (
                    <Skeleton height="80px" variant="rectangular" />
                  ) : (filesQuery.data?.items ?? []).length === 0 ? (
                    <p className="tv-method-copy">文件库暂无资料。</p>
                  ) : (
                    <ul className="tv-link-list">
                      {(filesQuery.data?.items ?? []).slice(0, 5).map((file) => (
                        <li key={file.id}>
                          <Link to={file.open_url || '/file-library'}>
                            <strong>{file.name}</strong>
                            <span>
                              {file.source} · {file.format}
                            </span>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              <div style={{ display: sideTab === 'ai' ? 'flex' : 'none', flexDirection: 'column', height: '100%' }}>
                <InlineAiDock
                  assetKey={asset}
                  assetLabel={meta.assetLabel}
                  tenor={primaryChart?.tenor}
                  metricLabel={primaryChart?.metricLabel || meta.boardName}
                  asOf={primaryChart?.asOf || '最新'}
                  externalPrompt={pendingAiPrompt}
                  onExternalPromptConsumed={() => setPendingAiPrompt(null)}
                  onOpenNews={onOpenNews}
                  onSelectInstrument={(nextAsset, opts) => {
                    if (onSelectInstrument) {
                      onSelectInstrument(nextAsset, opts)
                    } else if (nextAsset === 'futures' && opts.variety) {
                      onChangeVariety(opts.variety)
                    } else if (opts.tenor) {
                      onChangeTenor(opts.tenor)
                    }
                    resetRange()
                  }}
                />
              </div>
            </div>
          </aside>
        )}
      </div>

      <TerminalDocDrawer target={docDrawer} onClose={() => setDocDrawer(null)} onOpenNews={onOpenNews} />
    </section>
  )
}
