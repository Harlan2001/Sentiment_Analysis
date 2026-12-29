import { computeMovingAverage, computePercentiles, selectVisibleEventMarkers, type IndicatorKey } from '../utils/chartAnalysis'
import { formatNewsSummaryText } from '../utils/newsDisplay'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import ReactECharts from '@/components/ECharts'
import { useChartTheme } from '@/contexts/AppearanceContext'
import { fetchReturnsCalendar } from '@/api/market'
import { syncCreditSpread } from '@/api/creditSpread'
import { syncFuturesPositions } from '@/api/futures'
import { syncTreasury } from '@/api/treasury'
import { useAssetResearchQueries } from '../hooks/useAssetResearchQueries'
import { Skeleton } from '@/components/ui'
import { STRATEGY_GENERATION_ENABLED } from '@/config/routes'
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
import { InlineAiDock } from './panels/InlineAiDock'
import { IntelFeedPanel } from './panels/IntelFeedPanel'
import { MarketQuotesPanel } from './panels/MarketQuotesPanel'
import { FactorScreenerPane } from './panels/FactorScreenerPane'
import { ReturnsCalendarPane } from './panels/ReturnsCalendarPane'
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
  alignSeriesToDates,
  buildCompareCatalog,
  useCompareSeriesLoader,
} from './MarketCompareSystem'
import {
  ChartRangePopover,
  activateChartBrush,
  buildChartBrushOption,
  buildRangeMarkArea,
  clearChartBrush,
  deactivateChartBrush,
  parseBrushEndSelection,
} from './ChartRangeAskBar'
import { MarketSymbolDetailsCard, TvRailIcon, type RailTabKey } from './MarketSymbolDetailsCard'
import { YieldCurveComparisonPanel } from './YieldCurveComparisonPanel'
import type { ResearchHorizon } from '@/api/researchMarket'
import type { CalendarNewsItem } from '@/types'

export type AssetScope = 'all' | 'cgb' | 'credit' | 'futures' | 'ust'
export type SingleAssetScope = Exclude<AssetScope, 'all'>
export type SideResearchTab = RailTabKey
export type TimeRangeKey = '15d' | '30d' | '90d' | 'all'
export type LowerDockTab = 'table' | 'detail' | 'curves' | 'backtest' | 'screener' | 'macro' | 'calendar' | 'performance'

const CHART_OPTS = { renderer: 'canvas' as const }
const CHART_FULL_STYLE = { height: '100%', width: '100%' }
interface EventMarkerTheme {
  fill: string
  border: string
  text: string
  hoverFill: string
  hoverBorder: string
  areaTop: string
  areaBottom: string
}
const ASSET_SWITCH_ITEMS: Array<{ key: SingleAssetScope; label: string }> = [
  { key: 'cgb', label: '中国国债' },
  { key: 'credit', label: '信用债' },
  { key: 'futures', label: '国债期货' },
  { key: 'ust', label: '美债' },
]
const RAIL_ITEMS: Array<{ key: RailTabKey; label: string; shortLabel: string }> = [
  { key: 'quotes', label: '行情与标的详情', shortLabel: '行情' },
  { key: 'events', label: '相关动态', shortLabel: '动态' },
  { key: 'signals', label: '关键信号与预测复盘', shortLabel: '信号' },
  { key: 'portfolio', label: '组合持仓与关注', shortLabel: '组合' },
  { key: 'research', label: '策略与我的研究', shortLabel: '策略' },
  { key: 'ai', label: 'AI 追问', shortLabel: 'AI' },
]

const CGB_TERMS = ['3M', '6M', '1Y', '2Y', '3Y', '5Y', '7Y', '10Y', '30Y']
const CREDIT_TERMS = ['1Y', '2Y', '3Y', '5Y', '7Y', '10Y']
const UST_TERMS = ['2Y', '5Y', '10Y', '30Y']
const FUTURES_VARIETIES = [
  { code: 'TS', label: '2年期 (TS)' },
  { code: 'TF', label: '5年期 (TF)' },
  { code: 'T', label: '10年期 (T)' },
  { code: 'TL', label: '30年期 (TL)' },
]

const BOARD_META: Record<
  SingleAssetScope,
  { boardName: string; assetLabel: string; subtitle: string }
> = {
  cgb: {
    boardName: '利率看板',
    assetLabel: '中国国债',
    subtitle: '中债国债到期收益率曲线与因子信号',
  },
  credit: {
    boardName: '信用看板',
    assetLabel: '信用债',
    subtitle: '整体信用利差与同期限国债对照',
  },
  futures: {
    boardName: '国债期货看板',
    assetLabel: '国债期货',
    subtitle: '中金所前20会员持仓多空比',
  },
  ust: {
    boardName: '中美利差看板',
    assetLabel: '美债',
    subtitle: '美国财政部收益率曲线与双边共同交易日中美利差',
  },
}

const ASSET_CARD_KEYS: Record<SingleAssetScope, string> = {
  cgb: 'cn_gov_bond',
  credit: 'credit_bond',
  futures: 'treasury_futures',
  ust: 'us_treasury',
}

function computeZoomWindow(total: number, range: TimeRangeKey): [number, number] {
  if (range === 'all' || total <= 2) return [0, 100]
  const limit = range === '15d' ? 15 : range === '30d' ? 30 : 90
  if (total <= limit) return [0, 100]
  const startPct = Math.max(0, Math.round(((total - limit) / total) * 1000) / 10)
  return [startPct, 100]
}

interface MarketAssetResearchViewProps {
  asset: SingleAssetScope
  tenor: string
  variety: string
  contract?: string
  range: TimeRangeKey
  sideTab: SideResearchTab
  initialLowerTab?: LowerDockTab
  calendarDate?: string
  horizon?: ResearchHorizon
  onChangeHorizon?: (next: ResearchHorizon) => void
  onChangeCalendarDate?: (date: string) => void
  onBackToOverview?: () => void
  onChangeAsset?: (next: SingleAssetScope) => void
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

function isLowerTabCompatible(asset: SingleAssetScope, tab: LowerDockTab): boolean {
  if (asset === 'cgb' && tab === 'detail') return false
  if (asset !== 'cgb' && (tab === 'curves' || tab === 'backtest' || tab === 'calendar')) return false
  return true
}

export function MarketAssetResearchView({
  asset,
  tenor,
  variety,
  contract = '',
  range,
  sideTab,
  initialLowerTab,
  calendarDate,
  horizon,
  onChangeHorizon,
  onChangeCalendarDate,
  onBackToOverview,
  onChangeAsset,
  onChangeTenor,
  onChangeVariety,
  onChangeContract,
  onChangeRange,
  onChangeSideTab,
  onSelectInstrument,
  onOpenNews,
  onOpenFactor,
  onOpenResearchFactor,
  onOpenYield,
}: MarketAssetResearchViewProps) {
  const queryClient = useQueryClient()
  const chartTheme = useChartTheme()
  const isLightTheme = chartTheme.mode === 'light'
  const [rangeStart, setRangeStart] = useState('')
  const [rangeEnd, setRangeEnd] = useState('')
  const [rangeAnchorX, setRangeAnchorX] = useState<number | null>(null)
  const [brushMode, setBrushMode] = useState(false)
  const [lowerTab, setLowerTab] = useState<LowerDockTab>(() =>
    initialLowerTab && isLowerTabCompatible(asset, initialLowerTab) ? initialLowerTab : 'table'
  )
  const [cgbSignalFactorMode, setCgbSignalFactorMode] = useState<'today' | 'ranking'>('today')
  const [signalSubTab, setSignalSubTab] = useState<'signals' | 'review'>('signals')
  const [portfolioSubTab, setPortfolioSubTab] = useState<'portfolio' | 'watchlist' | 'analytics'>('portfolio')
  const [researchSubTab, setResearchSubTab] = useState<'strategy' | 'cards'>('strategy')
  const [ustMetric, setUstMetric] = useState<'us' | 'spread'>('us')
  const [selectedMacroCode, setSelectedMacroCode] = useState('')
  const [selectedFactor, setSelectedFactor] = useState<{ id: number; name: string } | null>(null)
  const [showEventMarkers, setShowEventMarkers] = useState(true)
  const [openMenu, setOpenMenu] = useState<'indicators' | 'compare' | 'alerts' | null>(null)
  const [activeIndicators, setActiveIndicators] = useState<IndicatorKey[]>([])
  const [compareKeys, setCompareKeys] = useState<string[]>([])
  const [backtestHolding, setBacktestHolding] = useState<1 | 5 | 20>(5)
  const [inspectorCollapsed, setInspectorCollapsed] = useState(false)
  const [inspectorWidth, setInspectorWidth] = useState(348)
  const [lowerCollapsed, setLowerCollapsed] = useState(() => !initialLowerTab)
  const [lowerHeight, setLowerHeight] = useState(300)
  const [docDrawer, setDocDrawer] = useState<TerminalDrawerTarget>(null)
  const [pendingAiPrompt, setPendingAiPrompt] = useState<{ id: number; text: string } | null>(null)
  const [localContract, setLocalContract] = useState('')
  const [syncNotice, setSyncNotice] = useState('')
  const [hoveredEvent, setHoveredEvent] = useState<{
    date: string
    items: CalendarNewsItem[]
    x: number
    y: number
    pinned: boolean
  } | null>(null)
  const eventCloseTimerRef = useRef<number | null>(null)
  const markerSyncTimerRef = useRef<number | null>(null)
  const hoveredEventRef = useRef(hoveredEvent)
  hoveredEventRef.current = hoveredEvent
  const zoomWindowRef = useRef<[number, number]>([0, 100])
  const yZoomWindowRef = useRef<[number, number]>([28, 72])
  const lastZoomResetKeyRef = useRef<string>('')
  const lastMarkerLodKeyRef = useRef<string>('')
  type ChartInstanceLike = {
    dispatchAction?: (action: { type: string; [key: string]: unknown }) => void
    setOption?: (option: Record<string, unknown>, opts?: { notMerge?: boolean; lazyUpdate?: boolean }) => void
    getOption?: () => Record<string, unknown>
    resize?: () => void
  }
  const chartInstanceRef = useRef<ChartInstanceLike | null>(null)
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
    setBrushMode(false)
    setSelectedFactor(null)
    setOpenMenu(null)
    setHoveredEvent(null)
    setSignalSubTab('signals')
    setLowerTab((prev) => (isLowerTabCompatible(asset, prev) ? prev : 'table'))
  }, [asset])

  // 外部深链指定底部面板（如 /returns 重定向至收益日历或近期表现）时自动展开对应标签
  useEffect(() => {
    if (!initialLowerTab || !isLowerTabCompatible(asset, initialLowerTab)) return
    setLowerTab(initialLowerTab)
    setLowerCollapsed(false)
  }, [asset, initialLowerTab])

  // 组件卸载时清理悬停与缩放防抖定时器
  useEffect(() => {
    return () => {
      if (eventCloseTimerRef.current !== null) window.clearTimeout(eventCloseTimerRef.current)
      if (markerSyncTimerRef.current !== null) window.clearTimeout(markerSyncTimerRef.current)
    }
  }, [])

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
      } else if (hoveredEvent) {
        setHoveredEvent(null)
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
  }, [openMenu, hoveredEvent, rangeStart, rangeEnd])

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

  const {
    cgbQuery,
    cgbHistoryQuery,
    creditQuery,
    futuresOverviewQuery,
    futuresTrendQuery,
    ustQuery,
    cardsQuery,
    filesQuery,
    watchlistQuery,
    portfoliosQuery,
    macroListQuery,
    forecastQuery,
    forecastDiagnosisQuery,
    forecastHistoryQuery,
    factorDetailQuery,
    primaryPortfolioDetailQuery,
    backtestQuery,
    alertsQuery
  } = useAssetResearchQueries({
    asset, activeTenor, activeVariety, selectedContract, sideTab, signalSubTab,
    selectedFactor, backtestHolding, lowerCollapsed, lowerTab,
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
        dates: fullDates,
        values: fullValues,
        fullDates,
        fullValues,
        color: chartTheme.accent,
      }
    }
    if (asset === 'credit') {
      const allSeries = creditQuery.data?.series ?? []
      const latest = creditQuery.data?.latest
      const prev = allSeries.length > 1 ? allSeries[allSeries.length - 2] : null
      const diff = latest && prev ? latest.spread_bp - prev.spread_bp : null
      const fullDates = allSeries.map((s) => s.date)
      const fullValues = allSeries.map((s) => s.spread_bp)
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
        dates: fullDates,
        values: fullValues,
        fullDates,
        fullValues,
        color: chartTheme.secondary,
      }
    }
    if (asset === 'futures') {
      const allSeries = futuresTrendQuery.data?.series ?? []
      const vLabel = FUTURES_VARIETIES.find((v) => v.code === activeVariety)?.label ?? activeVariety
      const curRow = futuresOverviewQuery.data?.comparison.find((c) => c.variety === activeVariety)
      const fullDates = allSeries.map((s) => s.date)
      const fullValues = allSeries.map((s) => s.ratio)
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
        source: '中金所前20会员持仓',
        asOf: futuresOverviewQuery.data?.trade_date || fullDates[fullDates.length - 1] || '—',
        dates: fullDates,
        values: fullValues,
        fullDates,
        fullValues,
        color: chartTheme.series[2],
      }
    }
    const allSeries = ustQuery.data?.series ?? []
    const latest = ustQuery.data?.latest
    const prev = allSeries.length > 1 ? allSeries[allSeries.length - 2] : null
    if (ustMetric === 'spread') {
      const diffBp = latest && prev ? latest.spread_bp - prev.spread_bp : null
      const fullDates = allSeries.map((s) => s.date)
      const fullValues = allSeries.map((s) => s.spread_bp)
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
        dates: fullDates,
        values: fullValues,
        fullDates,
        fullValues,
        color: chartTheme.accent,
      }
    }
    const diffBp = latest && prev ? (latest.us - prev.us) * 100 : null
    const fullDates = allSeries.map((s) => s.date)
    const fullValues = allSeries.map((s) => s.us)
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
      dates: fullDates,
      values: fullValues,
      fullDates,
      fullValues,
      color: chartTheme.series[1],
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
    chartTheme.accent,
    chartTheme.secondary,
    chartTheme.series,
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
    const rawStart = normalize(dates[0])
    const end = normalize(dates[dates.length - 1])
    if (!rawStart || !end || rawStart > end) return null
    // 防止超长历史序列单次拉取过多新闻：最多向前覆盖 400 个自然日
    const endMs = Date.parse(`${end}T00:00:00Z`)
    const rawStartMs = Date.parse(`${rawStart}T00:00:00Z`)
    const maxSpanMs = 400 * 86400 * 1000
    const start =
      Number.isFinite(endMs) && Number.isFinite(rawStartMs) && endMs - rawStartMs > maxSpanMs
        ? new Date(endMs - maxSpanMs).toISOString().slice(0, 10)
        : rawStart
    return { start, end }
  }, [primaryChart])

  const returnsCalendarQuery = useQuery({
    queryKey: ['market-research', 'returns-calendar', calendarBounds?.start ?? '', calendarBounds?.end ?? ''],
    queryFn: () => fetchReturnsCalendar({ start: calendarBounds!.start, end: calendarBounds!.end }),
    enabled: showEventMarkers && Boolean(calendarBounds),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  const allEventMarkers = useMemo(() => {
    if (!showEventMarkers || !primaryChart || !returnsCalendarQuery.data?.news_by_date) return []
    const newsByDate = returnsCalendarQuery.data.news_by_date
    const asOfYear = primaryChart.asOf?.slice(0, 4) || ''
    const points: Array<{
      dayIndex: number
      name: string
      coord: [string, number]
      eventDate: string
      newsId: number
      newsCount: number
      title: string
      score: number
    }> = []
    primaryChart.dates.forEach((d, idx) => {
      const val = primaryChart.values[idx]
      if (val == null) return
      const fullDate = /^\d{4}-\d{2}-\d{2}$/.test(d) ? d : asOfYear && /^\d{2}-\d{2}$/.test(d) ? `${asOfYear}-${d}` : ''
      const dayNews = fullDate ? newsByDate[fullDate] : undefined
      if (dayNews && dayNews.length > 0) {
        const sorted = [...dayNews].sort((a, b) => (b.importance_score ?? 0) - (a.importance_score ?? 0))
        const lead = sorted[0]
        const count = sorted.length
        points.push({
          dayIndex: idx,
          name: count > 1 ? `${fullDate} 共 ${count} 条新闻` : lead.title,
          coord: [d, val],
          eventDate: fullDate,
          newsId: lead.id,
          newsCount: count,
          title: lead.title,
          score: lead.importance_score ?? 0,
        })
      }
    })
    return points
  }, [showEventMarkers, primaryChart, returnsCalendarQuery.data])

  const eventNewsByDate = useMemo(() => {
    const map = new Map<string, CalendarNewsItem[]>()
    const raw = returnsCalendarQuery.data?.news_by_date
    if (!raw) return map
    for (const [dt, items] of Object.entries(raw)) {
      if (items?.length) {
        map.set(
          dt,
          [...items].sort((a, b) => (b.importance_score ?? 0) - (a.importance_score ?? 0))
        )
      }
    }
    return map
  }, [returnsCalendarQuery.data])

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
      value: [string, number, number]
      factorId: number
    }> = []
    primaryChart.dates.forEach((d, idx) => {
      const val = primaryChart.values[idx]
      if (val == null) return
      const fullDate = /^\d{4}-\d{2}-\d{2}$/.test(d) ? d : asOfYear && /^\d{2}-\d{2}$/.test(d) ? `${asOfYear}-${d}` : ''
      const hit = fullDate ? byDate.get(fullDate) : undefined
      if (hit) {
        points.push({
          name: `因子「${selectedFactor.name}」触发 ${hit.total} 次（利多${hit.positive}/利空${hit.negative}）`,
          value: [d, val, hit.total],
          factorId: selectedFactor.id,
        })
      }
    })
    return points.slice(-16)
  }, [asset, selectedFactor, primaryChart, factorDetailQuery.data])

  const eventTheme = useMemo<EventMarkerTheme>(() => {
    const primaryHex = primaryChart?.color || chartTheme.accent
    return {
      fill: isLightTheme ? chartTheme.surfaceBg : chartTheme.tooltipBg,
      border: primaryHex,
      text: chartTheme.text,
      hoverFill: `${primaryHex}${isLightTheme ? '18' : '2e'}`,
      hoverBorder: primaryHex,
      areaTop: `${primaryHex}24`,
      areaBottom: `${primaryHex}00`,
    }
  }, [primaryChart?.color, chartTheme.accent, chartTheme.surfaceBg, chartTheme.text, chartTheme.tooltipBg, isLightTheme])

  const formatEventScatterData = (
    items: typeof allEventMarkers,
    compact: boolean,
    theme: EventMarkerTheme
  ) =>
    items.map((pt) => ({
      name: pt.name,
      value: [pt.coord[0], pt.coord[1], pt.newsCount] as [string, number, number],
      eventDate: pt.eventDate,
      newsId: pt.newsId,
      newsCount: pt.newsCount,
      title: pt.title,
      score: pt.score,
      symbolSize: compact ? (pt.newsCount > 1 ? 16 : 15) : pt.newsCount > 1 ? 18 : 16,
      label: {
        show: true,
        formatter: pt.newsCount > 1 ? String(pt.newsCount) : 'E',
        color: theme.text,
        /* font-micro-badge */ fontSize: compact ? (pt.newsCount > 9 ? 8.5 : 9) : pt.newsCount > 9 ? 9 : 9.5,
        fontWeight: 600,
      },
    }))

  const markerContextRef = useRef({
    allEventMarkers,
    totalDates: primaryChart?.dates.length ?? 0,
    theme: eventTheme,
  })
  markerContextRef.current = {
    allEventMarkers,
    totalDates: primaryChart?.dates.length ?? 0,
    theme: eventTheme,
  }

  // 仅当标的/期限/时间档位或序列长度变化时重置缩放视窗；异步加载事件或切换指标时保留当前缩放与平移状态
  const zoomResetKey = `${asset}|${activeTenor}|${activeVariety}|${selectedContract ?? ''}|${ustMetric}|${range}|${primaryChart?.dates.length ?? 0}`
  const hasDailyBarsSelected = activeIndicators.includes('dailyBars')
  if (lastZoomResetKeyRef.current !== zoomResetKey) {
    lastZoomResetKeyRef.current = zoomResetKey
    zoomWindowRef.current = computeZoomWindow(primaryChart?.dates.length ?? 0, range)
    yZoomWindowRef.current = [hasDailyBarsSelected ? 22 : 28, 72]
  }

  const initialVisibleEvents = useMemo(() => {
    const totalDates = primaryChart?.dates.length ?? 0
    const [zStart, zEnd] = zoomWindowRef.current
    const { markers, compact, lodKey } = selectVisibleEventMarkers(allEventMarkers, totalDates, zStart, zEnd)
    return {
      data: formatEventScatterData(markers, compact, eventTheme),
      lodKey: `${asset}:${lodKey}:${allEventMarkers.length}`,
    }
  }, [allEventMarkers, primaryChart, zoomResetKey, asset, eventTheme])

  useEffect(() => {
    lastMarkerLodKeyRef.current = initialVisibleEvents.lodKey
  }, [initialVisibleEvents.lodKey])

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
        lineStyle: { color: chartTheme.axisLine, type: 'dashed', width: 1 },
        label: {
          show: true,
          position: 'end',
          backgroundColor: chartTheme.accent,
          color: chartTheme.onAccent,
          padding: [3, 6],
          borderRadius: 4,
          fontSize: chartTheme.axisFontSize,
          fontFamily: 'ui-monospace, Consolas, monospace',
          formatter: () => fmtPrimary(lastVal),
        },
      })
    }
    if (asset === 'futures') {
      markLines.push({
        yAxis: 1.0,
        lineStyle: { color: chartTheme.axisLine, type: 'dotted', width: 1 },
        label: {
          show: true,
          position: 'insideStartTop',
          color: chartTheme.muted,
          fontSize: chartTheme.axisFontSize,
          formatter: '多空均衡 1.0',
        },
      })
    }
    if (activeIndicators.includes('percentiles')) {
      const pcts = computePercentiles(primaryChart.fullValues)
      if (pcts) {
        for (const [lbl, val, col] of [
          ['P75', pcts.p75, chartTheme.up],
          ['P50', pcts.p50, chartTheme.muted],
          ['P25', pcts.p25, chartTheme.down],
        ] as const) {
          markLines.push({
            yAxis: val,
            lineStyle: { color: col, type: 'dotted', width: 1 },
            label: {
              show: true,
              position: 'insideStartTop',
              color: col,
              fontSize: 12,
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
        lineStyle: { color: chartTheme.series[2], width: 1.2 },
        itemStyle: { color: chartTheme.series[2] },
      })
    }
    if (activeIndicators.includes('ma20')) {
      extraSeries.push({
        name: 'MA20',
        type: 'line',
        smooth: 0.12,
        showSymbol: false,
        data: computeMovingAverage(primaryChart.values, 20),
        lineStyle: { color: chartTheme.series[5], width: 1.2 },
        itemStyle: { color: chartTheme.series[5] },
      })
    }
    if (activeIndicators.includes('ma60')) {
      extraSeries.push({
        name: 'MA60',
        type: 'line',
        smooth: 0.12,
        showSymbol: false,
        data: computeMovingAverage(primaryChart.values, 60),
        lineStyle: { color: chartTheme.series[3], width: 1.2 },
        itemStyle: { color: chartTheme.series[3] },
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
    const hasDailyBars = activeIndicators.includes('dailyBars')
    const minVal = validVals.length ? Math.min(...validVals) : 0
    const maxVal = validVals.length ? Math.max(...validVals) : 1
    const rawSpan = Math.max(maxVal - minVal, Math.abs(maxVal) * 0.02, primaryChart.unit === 'bp' ? 2 : 0.05)
    const yDomainMin = Number((minVal - rawSpan * (hasDailyBars ? 1.15 : 0.85)).toFixed(4))
    const yDomainMax = Number((maxVal + rawSpan * 0.85).toFixed(4))
    const yInitStart = hasDailyBars ? 22 : 28
    const yInitEnd = 72

    const yAxes: Array<Record<string, unknown>> = [
      {
        type: 'value',
        position: 'right',
        min: yDomainMin,
        max: yDomainMax,
        splitNumber: 5,
        axisLabel: {
          color: chartTheme.axisLabel,
          fontSize: chartTheme.axisFontSize,
          fontFamily: 'ui-monospace, Consolas, monospace',
          formatter: (v: number) =>
            primaryChart.unit === '%'
              ? `${v.toFixed(2)}%`
              : primaryChart.unit === 'bp'
                ? `${v.toFixed(1)}bp`
                : v.toFixed(3),
        },
        axisTick: { show: false },
        axisLine: { show: true, lineStyle: { color: chartTheme.axisLine } },
        splitLine: { lineStyle: { color: chartTheme.splitLine } },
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
          fontSize: chartTheme.axisFontSize,
          fontFamily: 'ui-monospace, Consolas, monospace',
          formatter: (v: number) =>
            secondaryAxisItem.unit === '%' ? `${v.toFixed(2)}%` : `${v}${secondaryAxisItem.unit}`,
        },
        axisTick: { show: false },
        axisLine: { show: true, lineStyle: { color: chartTheme.axisLine } },
        splitLine: { show: false },
      })
    }

    if (hasDailyBars) {
      const barAxisIndex = yAxes.length
      const scale = primaryChart.unit === '%' ? 100 : 1
      const barUnit = primaryChart.unit === '%' ? 'bp' : primaryChart.unit
      const signedDeltas = primaryChart.values.map((v, idx) => {
        if (idx === 0 || v == null || primaryChart.values[idx - 1] == null) return 0
        return Number(((v - (primaryChart.values[idx - 1] as number)) * scale).toFixed(2))
      })
      const maxAbs = Math.max(...signedDeltas.map((d) => Math.abs(d)), 0.5)
      yAxes.push({
        type: 'value',
        show: false,
        min: 0,
        max: maxAbs * 4.4,
      })
      extraSeries.push({
        name: `日变动${barUnit ? ` (${barUnit})` : ''}`,
        type: 'bar',
        yAxisIndex: barAxisIndex,
        barMaxWidth: 8,
        tooltip: {
          valueFormatter: (_val: unknown, dataIndex?: number) => {
            const d = typeof dataIndex === 'number' ? signedDeltas[dataIndex] : 0
            if (d == null) return '—'
            const sign = d > 0 ? '+' : ''
            return `${sign}${d.toFixed(2)}${barUnit ? ` ${barUnit}` : ''}`
          },
        },
        data: signedDeltas.map((d) => ({
          value: Math.abs(d),
          itemStyle: {
            borderRadius: [2, 2, 0, 0],
            color:
              d > 0 ? `${chartTheme.up}80` : d < 0 ? `${chartTheme.down}80` : `${chartTheme.muted}38`,
          },
        })),
      })
    }

    const [zoomStart, zoomEnd] = zoomWindowRef.current
    const [curYStart, curYEnd] = yZoomWindowRef.current

    const overlayMarkerSeries: Array<Record<string, unknown>> = [
      {
        id: 'event-markers-series',
        name: '市场事件',
        type: 'scatter',
        xAxisIndex: 0,
        yAxisIndex: 0,
        z: 6,
        clip: true,
        animation: false,
        animationDuration: 0,
        animationDurationUpdate: 0,
        symbol: 'circle',
        itemStyle: { color: eventTheme.fill, borderColor: eventTheme.border, borderWidth: 1.15 },
        emphasis: {
          scale: 1.24,
          itemStyle: { color: eventTheme.hoverFill, borderColor: eventTheme.hoverBorder, borderWidth: 1.5 },
        },
        encode: { x: 0, y: 1, tooltip: [2] },
        tooltip: {
          valueFormatter: (val: unknown) => `${val ?? 0} 条新闻`,
        },
        data: initialVisibleEvents.data,
      },
    ]
    if (factorMarkers.length > 0) {
      overlayMarkerSeries.push({
        id: 'factor-markers-series',
        name: '因子打点',
        type: 'scatter',
        xAxisIndex: 0,
        yAxisIndex: 0,
        z: 7,
        clip: true,
        animation: false,
        animationDuration: 0,
        animationDurationUpdate: 0,
        symbol: 'diamond',
        symbolSize: 18,
        itemStyle: {
          color: isLightTheme ? chartTheme.surfaceBg : chartTheme.tooltipBg,
          borderColor: chartTheme.secondary,
          borderWidth: 1.4,
        },
        label: { show: true, formatter: 'F', color: chartTheme.secondary, fontSize: 12, fontWeight: 700 },
        emphasis: { scale: 1.2 },
        encode: { x: 0, y: 1, tooltip: [2] },
        tooltip: {
          valueFormatter: (val: unknown) => `触发 ${val ?? 0} 次`,
        },
        data: factorMarkers,
      })
    }

    return {
      animation: false,
      animationDuration: 0,
      animationDurationUpdate: 0,
      toolbox: { show: false },
      brush: buildChartBrushOption(chartTheme.accent),
      dataZoom: [
        {
          id: 'dz-x-inside',
          type: 'inside',
          xAxisIndex: 0,
          start: zoomStart,
          end: zoomEnd,
          throttle: 0,
          zoomOnMouseWheel: true,
          moveOnMouseMove: !brushMode,
          moveOnMouseWheel: false,
          preventDefaultMouseMove: !brushMode,
          minValueSpan: 5,
        },
        {
          id: 'dz-x-slider',
          type: 'slider',
          xAxisIndex: 0,
          start: zoomStart,
          end: zoomEnd,
          throttle: 0,
          height: 16,
          bottom: 4,
          borderColor: isLightTheme ? chartTheme.splitLine : 'transparent',
          backgroundColor: isLightTheme ? chartTheme.recessedBg : chartTheme.tooltipBg,
          fillerColor: isLightTheme ? `${chartTheme.accent}1f` : `${chartTheme.accent}24`,
          handleSize: '76%',
          handleStyle: { color: isLightTheme ? chartTheme.surfaceBg : chartTheme.muted, borderColor: chartTheme.axisLine },
          moveHandleSize: 3,
          dataBackground: {
            lineStyle: { color: chartTheme.axisLine, width: 1 },
            areaStyle: { color: `${chartTheme.muted}14` },
          },
          selectedDataBackground: {
            lineStyle: { color: chartTheme.accent, width: 1 },
            areaStyle: { color: `${chartTheme.accent}22` },
          },
          textStyle: { color: chartTheme.muted, fontSize: chartTheme.axisFontSize },
          brushSelect: false,
        },
        {
          id: 'dz-y-inside',
          type: 'inside',
          yAxisIndex: 0,
          start: curYStart ?? yInitStart,
          end: curYEnd ?? yInitEnd,
          throttle: 0,
          zoomOnMouseWheel: 'shift',
          moveOnMouseMove: !brushMode,
          moveOnMouseWheel: false,
          preventDefaultMouseMove: !brushMode,
          filterMode: 'none',
        },
      ],
      tooltip: {
        trigger: 'axis',
        confine: true,
        extraCssText: 'z-index: 15 !important;',
        backgroundColor: chartTheme.tooltipBg,
        borderColor: chartTheme.tooltipBorder,
        textStyle: {
          color: chartTheme.tooltipText,
          fontSize: chartTheme.tooltipFontSize,
          fontFamily: 'ui-monospace, Consolas, monospace',
        },
        axisPointer: {
          type: 'cross',
          lineStyle: { color: chartTheme.axisLine, type: 'dashed' },
          crossStyle: { color: chartTheme.axisLine },
        },
      },
      grid: { left: secondaryAxisItem ? 62 : 18, right: 86, top: 44, bottom: 46 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: primaryChart.dates,
        axisLabel: {
          color: chartTheme.axisLabel,
          fontSize: chartTheme.axisFontSize,
          hideOverlap: true,
          fontFamily: 'ui-monospace, Consolas, monospace',
        },
        axisTick: { show: false },
        axisLine: { lineStyle: { color: chartTheme.axisLine } },
        splitLine: { show: true, lineStyle: { color: chartTheme.splitLine } },
      },
      yAxis: yAxes,
      series: [
        {
          id: 'primary-series',
          name: primaryChart.metricLabel,
          type: 'line',
          yAxisIndex: 0,
          clip: true,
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
                { offset: 0, color: eventTheme.areaTop },
                { offset: 1, color: eventTheme.areaBottom },
              ],
            },
          },
          markLine:
            markLines.length > 0
              ? {
                  silent: true,
                  symbol: 'none',
                  data: markLines,
                }
              : undefined,
          markArea: buildRangeMarkArea(rangeStart, rangeEnd, chartTheme.accent),
        },
        ...extraSeries,
        ...overlayMarkerSeries,
      ],
    }
  }, [
    primaryChart,
    initialVisibleEvents,
    factorMarkers,
    eventTheme,
    activeIndicators,
    alignedCompareList,
    rangeStart,
    rangeEnd,
    range,
    brushMode,
    chartTheme,
    isLightTheme,
  ])

  const syncEventMarkerLod = (startPct: number, endPct: number, instanceOverride?: ChartInstanceLike | null) => {
    const inst = instanceOverride ?? chartInstanceRef.current
    const { allEventMarkers: events, totalDates, theme } = markerContextRef.current
    if (!inst?.setOption || totalDates <= 0) return
    const { markers, compact, lodKey } = selectVisibleEventMarkers(events, totalDates, startPct, endPct)
    const nextLodKey = `${asset}:${lodKey}:${events.length}`
    // 平移或同档位缩放时 lodKey 不变：零 setOption，由 ECharts Canvas 原生 60fps 裁剪与跟随
    if (nextLodKey === lastMarkerLodKeyRef.current) return
    lastMarkerLodKeyRef.current = nextLodKey
    inst.setOption(
      {
        series: [
          {
            id: 'event-markers-series',
            data: formatEventScatterData(markers, compact, theme),
          },
        ],
      },
      { notMerge: false }
    )
  }

  const scheduleEventMarkerLodSync = (
    startPct: number,
    endPct: number,
    instanceOverride?: ChartInstanceLike | null
  ) => {
    if (markerSyncTimerRef.current !== null) {
      window.clearTimeout(markerSyncTimerRef.current)
    }
    markerSyncTimerRef.current = window.setTimeout(() => {
      markerSyncTimerRef.current = null
      syncEventMarkerLod(startPct, endPct, instanceOverride)
    }, 45)
  }

  const applyZoomWindow = (start: number, end: number) => {
    if (markerSyncTimerRef.current !== null) {
      window.clearTimeout(markerSyncTimerRef.current)
      markerSyncTimerRef.current = null
    }
    const clampedStart = Math.max(0, Math.min(95, start))
    const clampedEnd = Math.max(clampedStart + 3, Math.min(100, end))
    zoomWindowRef.current = [clampedStart, clampedEnd]
    setHoveredEvent(null)
    chartInstanceRef.current?.dispatchAction?.({
      type: 'dataZoom',
      dataZoomIndex: 0,
      start: clampedStart,
      end: clampedEnd,
    })
    syncEventMarkerLod(clampedStart, clampedEnd)
  }

  const handleZoomStep = (direction: 'in' | 'out') => {
    const [curStart, curEnd] = zoomWindowRef.current
    const span = Math.max(4, curEnd - curStart)
    const nextSpan = direction === 'in' ? Math.max(4, span * 0.72) : Math.min(100, span * 1.38)
    const nextStart = Math.max(0, curEnd - nextSpan)
    const nextEnd = Math.min(100, nextStart + nextSpan)
    applyZoomWindow(nextStart, nextEnd)
  }

  const handleResetZoom = () => {
    const [start, end] = computeZoomWindow(primaryChart?.dates.length ?? 0, range)
    applyZoomWindow(start, end)
    const yStart = activeIndicators.includes('dailyBars') ? 22 : 28
    yZoomWindowRef.current = [yStart, 72]
    chartInstanceRef.current?.dispatchAction?.({
      type: 'dataZoom',
      dataZoomIndex: 2,
      start: yStart,
      end: 72,
    })
  }

  const cancelEventClose = () => {
    if (eventCloseTimerRef.current !== null) {
      window.clearTimeout(eventCloseTimerRef.current)
      eventCloseTimerRef.current = null
    }
  }

  const scheduleEventClose = () => {
    cancelEventClose()
    eventCloseTimerRef.current = window.setTimeout(() => {
      setHoveredEvent((prev) => (prev && !prev.pinned ? null : prev))
    }, 220)
  }

  const openEventPopover = (
    params: {
      componentType?: string
      seriesId?: string
      data?: { eventDate?: string; factorId?: number; newsId?: number }
      event?: { offsetX?: number; offsetY?: number }
    },
    pin: boolean
  ) => {
    const eventDate = params?.data?.eventDate
    if (!eventDate) return
    const items = eventNewsByDate.get(eventDate)
    if (!items || items.length === 0) return
    cancelEventClose()
    chartInstanceRef.current?.dispatchAction?.({ type: 'hideTip' })
    const x = params.event?.offsetX ?? 160
    const y = params.event?.offsetY ?? 120
    setHoveredEvent((prev) => ({
      date: eventDate,
      items,
      x,
      y,
      pinned: pin ? true : prev?.date === eventDate ? prev.pinned : false,
    }))
  }

  const handleDataZoomEvent = (
    params: {
      dataZoomId?: string
      start?: number
      end?: number
      batch?: Array<{ dataZoomId?: string; start?: number; end?: number }>
    },
    instance?: ChartInstanceLike
  ) => {
    // 仅在浮窗已打开时收起，避免平移缩放过程中触发多余 React 重渲染
    if (hoveredEventRef.current) {
      cancelEventClose()
      setHoveredEvent(null)
    }

    const inst = instance ?? chartInstanceRef.current
    if (instance && chartInstanceRef.current !== instance) {
      chartInstanceRef.current = instance
    }

    let nextX: [number, number] | null = null
    // 优先直接读取 ECharts 实例中权威的 dataZoom 百分比，兼容滚轮、拖拽、滑块与任意事件形态
    const optDz = inst?.getOption?.()?.dataZoom as Array<{ id?: string; start?: number; end?: number }> | undefined
    if (Array.isArray(optDz) && optDz.length > 0) {
      const xDz = optDz.find((d) => String(d?.id ?? '').includes('dz-x-')) ?? optDz[0]
      const yDz = optDz.find((d) => String(d?.id ?? '').includes('dz-y-'))
      if (typeof yDz?.start === 'number' && typeof yDz?.end === 'number') {
        yZoomWindowRef.current = [yDz.start, yDz.end]
      }
      if (typeof xDz?.start === 'number' && typeof xDz?.end === 'number') {
        nextX = [xDz.start, xDz.end]
      }
    } else {
      const items = params?.batch?.length ? params.batch : [params]
      for (const item of items) {
        if (typeof item?.start !== 'number' || typeof item?.end !== 'number') continue
        const id = String(item.dataZoomId ?? '')
        if (id.includes('dz-y-')) {
          yZoomWindowRef.current = [item.start, item.end]
        } else {
          nextX = [item.start, item.end]
        }
      }
    }

    if (nextX) {
      zoomWindowRef.current = nextX
      scheduleEventMarkerLodSync(nextX[0], nextX[1], inst)
    }
  }

  const handleBrushEnd = (params: { areas?: Array<{ coordRange?: [number, number]; range?: [number, number] }> }) => {
    if (!primaryChart) return
    const next = parseBrushEndSelection(params, primaryChart.dates)
    if (next) {
      setRangeStart(next.start)
      setRangeEnd(next.end)
      setRangeAnchorX(next.anchorX)
      setBrushMode(false)
      deactivateChartBrush(chartInstanceRef.current)
      chartInstanceRef.current?.dispatchAction?.({ type: 'hideTip' })
    } else {
      setRangeStart('')
      setRangeEnd('')
      setRangeAnchorX(null)
    }
  }

  const handleChartReady = (instance: ChartInstanceLike) => {
    chartInstanceRef.current = instance
    if (brushMode) activateChartBrush(instance)
    else deactivateChartBrush(instance)
    const [zStart, zEnd] = zoomWindowRef.current
    syncEventMarkerLod(zStart, zEnd, instance)
  }

  // 稳定化 ECharts onEvents 引用，防止 echarts-for-react 在每次 React 渲染时反复 unbind/rebind 事件
  const chartHandlersRef = useRef({
    brushEnd: handleBrushEnd,
    datazoom: handleDataZoomEvent,
    openEventPopover,
    scheduleEventClose,
    onOpenFactor,
  })
  chartHandlersRef.current = {
    brushEnd: handleBrushEnd,
    datazoom: handleDataZoomEvent,
    openEventPopover,
    scheduleEventClose,
    onOpenFactor,
  }

  const stableChartEvents = useMemo(
    () => ({
      brushEnd: (params: { areas?: Array<{ coordRange?: [number, number]; range?: [number, number] }> }) =>
        chartHandlersRef.current.brushEnd(params),
      datazoom: (
        params: {
          dataZoomId?: string
          start?: number
          end?: number
          batch?: Array<{ dataZoomId?: string; start?: number; end?: number }>
        },
        instance?: ChartInstanceLike
      ) => chartHandlersRef.current.datazoom(params, instance),
      mouseover: (params: {
        componentType?: string
        seriesId?: string
        data?: { eventDate?: string; factorId?: number; newsId?: number }
        event?: { offsetX?: number; offsetY?: number }
      }) => {
        if (params?.data?.eventDate) {
          chartHandlersRef.current.openEventPopover(params, false)
        }
      },
      mouseout: (params: { componentType?: string; seriesId?: string; data?: { eventDate?: string } }) => {
        if (params?.data?.eventDate) {
          chartHandlersRef.current.scheduleEventClose()
        }
      },
      click: (params: {
        componentType?: string
        seriesId?: string
        data?: { eventDate?: string; newsId?: number; factorId?: number }
        event?: { offsetX?: number; offsetY?: number }
      }) => {
        if (params?.data?.eventDate) {
          chartHandlersRef.current.openEventPopover(params, true)
        } else if (params?.data?.factorId) {
          chartHandlersRef.current.onOpenFactor(params.data.factorId)
        }
      },
    }),
    []
  )

  useEffect(() => {
    if (!chartInstanceRef.current || !chartOption) return
    if (brushMode) activateChartBrush(chartInstanceRef.current)
    else deactivateChartBrush(chartInstanceRef.current)
  }, [chartOption, brushMode])

  useEffect(() => {
    const raf = window.requestAnimationFrame(() => {
      chartInstanceRef.current?.resize?.()
    })
    return () => window.cancelAnimationFrame(raf)
  }, [lowerCollapsed, lowerHeight, inspectorCollapsed, inspectorWidth, selectedMacroCode])

  const startInspectorResize = (event: React.MouseEvent) => {
    event.preventDefault()
    const startX = event.clientX
    const initialWidth = inspectorWidth
    const onMove = (e: MouseEvent) => {
      const delta = startX - e.clientX
      setInspectorWidth(Math.max(280, Math.min(540, initialWidth + delta)))
    }
    const onUp = () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }

  const startLowerResize = (event: React.MouseEvent) => {
    event.preventDefault()
    const startY = event.clientY
    const initialHeight = lowerHeight
    const onMove = (e: MouseEvent) => {
      const delta = startY - e.clientY
      setLowerHeight(Math.max(180, Math.min(Math.round(window.innerHeight * 0.62), initialHeight + delta)))
    }
    const onUp = () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }

  const handleSelectLowerTab = (
    next: 'table' | 'detail' | 'curves' | 'backtest' | 'screener' | 'macro' | 'calendar' | 'performance'
  ) => {
    if (!lowerCollapsed && lowerTab === next) {
      setLowerCollapsed(true)
      return
    }
    setLowerTab(next)
    setLowerCollapsed(false)
  }

  const handleRailClick = (tab: RailTabKey) => {
    if (!inspectorCollapsed && sideTab === tab) {
      setInspectorCollapsed(true)
      return
    }
    setInspectorCollapsed(false)
    onChangeSideTab(tab)
  }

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
      {/* Slim single-row TradingView-style top toolbar */}
      <header className="tv-toolbar">
        <div className="tv-toolbar-left">
          {onBackToOverview && (
            <button type="button" className="tv-back-btn" onClick={onBackToOverview} title="返回四资产市场总览">
              ← 市场
            </button>
          )}
          {onChangeAsset ? (
            <div className="tv-asset-pills" role="group" aria-label="四资产切换">
              {ASSET_SWITCH_ITEMS.map((item) => (
                <button
                  key={item.key}
                  type="button"
                  className={asset === item.key ? 'active' : ''}
                  onClick={() => onChangeAsset(item.key)}
                >
                  {item.label}
                </button>
              ))}
            </div>
          ) : (
            <strong className="tv-symbol">{meta.assetLabel}</strong>
          )}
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
                      if (!onChangeContract) setLocalContract('')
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
          <button
            type="button"
            className={'tv-tool-btn tv-tool-btn--ai' + (brushMode ? ' active' : '')}
            onClick={() => setBrushMode((v) => !v)}
            title="开启后在主图按住左键横向框选区间即可追问 AI；关闭则默认左键拖拽平移"
          >
            {brushMode ? '✦ 框选中' : '✦ 框选问AI'}
          </button>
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
                <label
                  className="tv-indicator-item"
                  style={{ borderTop: '1px solid var(--border-default)', paddingTop: 6, marginTop: 2 }}
                >
                  <input type="checkbox" checked={showEventMarkers} onChange={() => setShowEventMarkers((v) => !v)} />
                  <span>市场新闻事件打点 (E)</span>
                </label>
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
        </div>
      </header>

      {/* Edge-to-edge TradingView workspace: Chart Column + Resizable Right Panel + 44px Icon Rail */}
      <div className="tv-workspace">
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
              <div className="tv-chart-stage">
                <div className="tv-chart-canvas-wrap" onDoubleClick={handleResetZoom}>
                  <ReactECharts
                    opts={CHART_OPTS}
                    option={chartOption}
                    notMerge={true}
                    style={CHART_FULL_STYLE}
                    onChartReady={handleChartReady}
                    onEvents={stableChartEvents}
                  />
                  {hoveredEvent && (
                    <div
                      className="tv-event-popover"
                      role="dialog"
                      aria-label={`${hoveredEvent.date} 当日新闻事件`}
                      style={{
                        left: `min(max(${Math.round(hoveredEvent.x + 14)}px, 12px), calc(100% - 332px))`,
                        top: `min(max(${Math.round(hoveredEvent.y - 24)}px, 44px), calc(100% - 260px))`,
                      }}
                      onMouseEnter={cancelEventClose}
                      onMouseLeave={() => {
                        if (!hoveredEvent.pinned) scheduleEventClose()
                      }}
                    >
                      <header className="tv-event-popover-head">
                        <span>
                          <strong>{hoveredEvent.date}</strong> · 当日 {hoveredEvent.items.length} 条新闻
                        </span>
                        <div className="tv-event-popover-head-actions">
                          <button
                            type="button"
                            className="tv-event-popover-ai"
                            onClick={() => {
                              const titles = hoveredEvent.items
                                .slice(0, 5)
                                .map((n, i) => `${i + 1}. ${n.title}（新闻ID：${n.id}）`)
                                .join('；')
                              setHoveredEvent(null)
                              setInspectorCollapsed(false)
                              onChangeSideTab('ai')
                              setPendingAiPrompt({
                                id: Date.now(),
                                text: `[研究上下文 | 资产：${meta.assetLabel}${primaryChart?.tenor ? ` · ${primaryChart.tenor}` : ''} | 日期：${hoveredEvent.date}]\n请复盘 ${hoveredEvent.date} 当日重点新闻对债市的影响与传导：${titles}`,
                              })
                            }}
                          >
                            ✦ AI 复盘当日
                          </button>
                          <button
                            type="button"
                            className="tv-event-popover-close"
                            aria-label="关闭当日新闻窗口"
                            onClick={() => setHoveredEvent(null)}
                          >
                            ×
                          </button>
                        </div>
                      </header>
                      <ul className="tv-event-popover-list">
                        {hoveredEvent.items.map((item) => (
                          <li key={item.id}>
                            <button
                              type="button"
                              onClick={() => {
                                setHoveredEvent(null)
                                onOpenNews(item.id)
                              }}
                            >
                              <div className="tv-event-popover-meta">
                                <span
                                  className={
                                    'tv-ep-dir ' +
                                    (item.direction === 'positive' || item.direction === '利多'
                                      ? 'is-pos'
                                      : item.direction === 'negative' || item.direction === '利空'
                                        ? 'is-neg'
                                        : 'is-neu')
                                  }
                                >
                                  {item.direction === 'positive' || item.direction === '利多'
                                    ? '利多'
                                    : item.direction === 'negative' || item.direction === '利空'
                                      ? '利空'
                                      : '中性'}
                                </span>
                                <span>{item.source || '公开资讯'}</span>
                                <time>{(item.pub_time || '').slice(11, 16) || (item.pub_time || '').slice(5, 16)}</time>
                              </div>
                              <strong>{item.title}</strong>
                              {formatNewsSummaryText(item.reason) && <p>{formatNewsSummaryText(item.reason)}</p>}
                            </button>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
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
              </div>
            ) : (
              <div className="tv-empty-state">当前时间窗口样本不足（需至少 2 个有效交易日）</div>
            )}

            {/* TradingView-style bottom range & zoom bar */}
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
                      const [s, e] = computeZoomWindow(primaryChart?.dates.length ?? 0, key)
                      applyZoomWindow(s, e)
                      resetRange()
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
              {brushMode && <span className="tv-footer-meta">框选模式：在图上按住左键横向拖选区间问 AI</span>}
              <div className="tv-zoom-controls" role="group" aria-label="图表缩放控制">
                <button type="button" onClick={() => handleZoomStep('out')} title="缩小时间视野" aria-label="缩小图表">
                  −
                </button>
                <button type="button" onClick={() => handleZoomStep('in')} title="放大时间视野" aria-label="放大图表">
                  +
                </button>
                <button type="button" onClick={handleResetZoom} title="重置缩放视图" aria-label="重置缩放">
                  Auto
                </button>
              </div>
            </div>

            {primaryChart && !lowerCollapsed && (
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

          {/* Horizontal splitter when bottom drawer is expanded */}
          {!lowerCollapsed && (
            <div
              className="tv-h-splitter"
              role="separator"
              aria-orientation="horizontal"
              aria-label="上下拖拽调整底部面板高度"
              onMouseDown={startLowerResize}
            />
          )}

          {/* Slim Collapsible Lower Drawer: wide tables & curves only */}
          <div
            className={'tv-lower-pane' + (lowerCollapsed ? ' is-collapsed' : '')}
            style={!lowerCollapsed ? { height: lowerHeight } : undefined}
            aria-label={`${meta.boardName}关键指标表`}
          >
            <header className="tv-pane-head">
              {asset === 'cgb' ? (
                <div className="tv-lower-tabs" role="tablist" aria-label="底部研究面板">
                  {(
                    [
                      ['table', '各期限收益率'],
                      ['curves', '多日期曲线叠加'],
                      ['performance', '近期表现'],
                      ['backtest', '因子回测速览'],
                      ['screener', '因子筛选'],
                      ['macro', '宏观对比'],
                      ['calendar', '收益日历'],
                    ] as const
                  ).map(([key, label]) => (
                    <button
                      key={key}
                      type="button"
                      role="tab"
                      aria-selected={!lowerCollapsed && lowerTab === key}
                      className={!lowerCollapsed && lowerTab === key ? 'active' : ''}
                      onClick={() => handleSelectLowerTab(key)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              ) : (
                <div className="tv-lower-tabs" role="tablist" aria-label="底部研究面板">
                  {(
                    [
                      [
                        'table',
                        asset === 'credit'
                          ? '信用债整体利差期限表'
                          : asset === 'futures'
                            ? '国债期货会员持仓对比'
                            : '美债与中美利差期限表',
                      ],
                      [
                        'detail',
                        asset === 'credit'
                          ? '分位与曲线对照'
                          : asset === 'futures'
                            ? '前20席位与多空对比'
                            : '分位与曲线形态',
                      ],
                      ['performance', '近期表现'],
                      ['screener', '因子筛选'],
                      ['macro', '宏观对比'],
                    ] as const
                  ).map(([key, label]) => (
                    <button
                      key={key}
                      type="button"
                      role="tab"
                      aria-selected={!lowerCollapsed && lowerTab === key}
                      className={!lowerCollapsed && lowerTab === key ? 'active' : ''}
                      onClick={() => handleSelectLowerTab(key)}
                    >
                      {label}
                    </button>
                  ))}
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
                  title={lowerCollapsed ? '展开底部研究面板' : '收起底部面板，主图满高查看'}
                >
                  {lowerCollapsed ? '▴ 展开' : '▾ 收起'}
                </button>
              </span>
            </header>

            {!lowerCollapsed && (
              <div className="tv-lower-body">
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

                {asset === 'cgb' && lowerTab === 'calendar' && (
                  <ReturnsCalendarPane
                    initialDate={calendarDate}
                    onDateChange={onChangeCalendarDate}
                    onOpenNews={onOpenNews}
                    onOpenFactor={onOpenFactor}
                    onOpenResearchFactor={onOpenResearchFactor}
                  />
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
                    horizon={horizon}
                    onChangeHorizon={onChangeHorizon}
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
                          <th>历史详情</th>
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
                            <td>
                              <button
                                type="button"
                                className="tv-table-action-btn"
                                onClick={(event) => {
                                  event.stopPropagation()
                                  onOpenYield(row.period)
                                }}
                              >
                                详情 ↗
                              </button>
                            </td>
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
                  lowerTab !== 'macro' && (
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
                            const termRow = (creditQuery.data?.term_structure ?? []).find((item) => item.term === term)
                            const latest = isCurrent ? creditQuery.data?.latest : null
                            const spread = termRow?.spread_bp ?? latest?.spread_bp ?? null
                            const creditVal = termRow?.credit ?? latest?.credit ?? null
                            const govVal = termRow?.gov ?? latest?.gov ?? null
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
                                  {spread !== null && creditVal !== null && govVal !== null
                                    ? `${spread.toFixed(1)}bp (${creditVal.toFixed(2)}% / ${govVal.toFixed(2)}%)`
                                    : '—'}
                                </td>
                                <td>{creditQuery.data?.latest?.date ?? '整体口径'}</td>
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
                    onSelectContract={(next) => {
                      setSelectedContract(next)
                      resetRange()
                    }}
                  />
                )}
                {asset === 'futures' &&
                  lowerTab !== 'detail' &&
                  lowerTab !== 'performance' &&
                  lowerTab !== 'screener' &&
                  lowerTab !== 'macro' && (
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
                  lowerTab !== 'macro' && (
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
                            const curvePoint = (ustQuery.data?.curve ?? []).find((item) => item.term === term)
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
                                    : curvePoint
                                      ? `美债 ${curvePoint.value.toFixed(3)}%`
                                      : '—'}
                                </td>
                                <td>{ustQuery.data?.latest?.date ?? '双边共同交易日'}</td>
                              </tr>
                            )
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}
              </div>
            )}
          </div>
        </div>

        {/* Vertical Resizable Splitter + TradingView Right Panel + 44px Icon Rail */}
        {!inspectorCollapsed && (
          <div
            className="tv-v-splitter"
            role="separator"
            aria-orientation="vertical"
            aria-label="左右拖拽调整右侧栏宽度"
            onMouseDown={startInspectorResize}
          />
        )}

        {!inspectorCollapsed && (
          <aside className="tv-inspector" style={{ width: inspectorWidth }} aria-label="右侧研究资料区">
            <header className="tv-inspector-head">
              <strong>{RAIL_ITEMS.find((r) => r.key === sideTab)?.label || '研究资料'}</strong>
              <button
                type="button"
                className="tv-inspector-close"
                onClick={() => setInspectorCollapsed(true)}
                title="收起右侧研究栏"
                aria-label="收起右侧研究栏"
              >
                ×
              </button>
            </header>

            <div className={'tv-inspector-body' + (sideTab === 'quotes' ? ' is-split-quotes' : '')}>
              {sideTab === 'quotes' && (
                <div className="tv-quotes-split">
                  <div className="tv-quotes-upper">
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
                  </div>
                  <div className="tv-quotes-lower">
                    <MarketSymbolDetailsCard
                      asset={asset}
                      assetLabel={meta.assetLabel}
                      symbolCode={
                        asset === 'cgb'
                          ? `CGB ${activeTenor}`
                          : asset === 'credit'
                            ? `CREDIT ${activeTenor}`
                            : asset === 'futures'
                              ? `${activeVariety} 期货`
                              : `UST ${activeTenor}`
                      }
                      subtitle={meta.subtitle}
                      latestDisplay={primaryChart?.latestDisplay ?? '—'}
                      changeDisplay={primaryChart?.changeDisplay ?? '—'}
                      changeSign={primaryChart?.changeSign ?? 'flat'}
                      asOf={primaryChart?.asOf ?? '—'}
                      cgbData={cgbQuery.data}
                      creditData={creditQuery.data}
                      futuresData={futuresOverviewQuery.data}
                      ustData={ustQuery.data}
                      activeVariety={activeVariety}
                      onOpenForecast={
                        forecastQuery.data?.reports?.length
                          ? () => setDocDrawer({ type: 'forecast', reports: forecastQuery.data!.reports })
                          : undefined
                      }
                      onAskAi={() => {
                        onChangeSideTab('ai')
                        setPendingAiPrompt({
                          id: Date.now(),
                          text: `[研究上下文 | 资产：${meta.assetLabel}${primaryChart?.tenor ? ` · ${primaryChart.tenor}` : ''} | 指标：${primaryChart?.metricLabel || meta.boardName} | 数据截至：${primaryChart?.asOf || '最新'}]\n请概括当前核心走势、关键驱动因素与需要警惕的反向风险。`,
                        })
                      }}
                    />
                  </div>
                </div>
              )}

              {sideTab === 'events' && (
                <IntelFeedPanel
                  asset={asset}
                  onOpenNews={onOpenNews}
                  onOpenFactor={onOpenFactor}
                  onOpenResearchFactor={onOpenResearchFactor}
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
                  {asset === 'cgb' && (
                    <div className="tv-intel-subtabs" role="tablist" aria-label="信号与预测复盘切换">
                      <button
                        type="button"
                        role="tab"
                        aria-selected={signalSubTab === 'signals'}
                        className={signalSubTab === 'signals' ? 'active' : ''}
                        onClick={() => setSignalSubTab('signals')}
                      >
                        关键信号
                      </button>
                      <button
                        type="button"
                        role="tab"
                        aria-selected={signalSubTab === 'review'}
                        className={signalSubTab === 'review' ? 'active' : ''}
                        onClick={() => setSignalSubTab('review')}
                      >
                        预测复盘
                      </button>
                    </div>
                  )}

                  {asset === 'cgb' && signalSubTab === 'review' ? (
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
                  ) : (
                    <>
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
                                  <button
                                    type="button"
                                    className="tv-clear-link"
                                    onClick={() => setSelectedFactor(null)}
                                  >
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
                                            <i
                                              style={{ width: `${Math.min(100, Math.round(f.activity_score * 100))}%` }}
                                            />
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
                              {creditQuery.data?.percentile != null
                                ? `${creditQuery.data.percentile.toFixed(1)}%`
                                : '—'}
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
                          const activeRow = futuresOverviewQuery.data?.comparison.find(
                            (c) => c.variety === activeVariety
                          )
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
                          <AssetForecastCapabilityCard asset="ust" selector={activeTenor} />
                          <FactorActivityRankingCard
                            asset="ust"
                            onOpenFactor={onOpenFactor}
                            onOpenResearchFactor={(id) => onOpenResearchFactor?.(id)}
                          />
                        </>
                      )}
                    </>
                  )}
                </div>
              )}

              {sideTab === 'portfolio' && (
                <div className="tv-inspector-section tv-research-list">
                  <div className="tv-intel-subtabs" role="tablist" aria-label="组合与关注切换">
                    {(
                      [
                        ['portfolio', '组合持仓'],
                        ['watchlist', '我的关注'],
                        ['analytics', '关注透视'],
                      ] as const
                    ).map(([key, label]) => (
                      <button
                        key={key}
                        type="button"
                        role="tab"
                        aria-selected={portfolioSubTab === key}
                        className={portfolioSubTab === key ? 'active' : ''}
                        onClick={() => setPortfolioSubTab(key)}
                      >
                        {label}
                      </button>
                    ))}
                  </div>

                  {portfolioSubTab === 'portfolio' && (
                    <>
                      <div className="tv-subhead">
                        <span>研究组合与持仓敞口</span>
                        <Link to="/portfolio">完整组合 ↗</Link>
                      </div>
                      <PortfolioExposureCard
                        asset={asset}
                        assetLabel={meta.assetLabel}
                        portfolios={portfoliosQuery.data?.items ?? []}
                        primaryDetail={primaryPortfolioDetailQuery.data}
                        isLoading={portfoliosQuery.isLoading}
                      />
                      <TerminalPortfolioDockPane asset={asset} />
                    </>
                  )}

                  {portfolioSubTab === 'watchlist' && (
                    <>
                      <div className="tv-subhead">
                        <span>我的关注列表</span>
                        <Link to="/watchlist">管理 ↗</Link>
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
                    </>
                  )}

                  {portfolioSubTab === 'analytics' && (
                    <TerminalWatchlistAnalyticsPane
                      onOpenNews={onOpenNews}
                      onOpenFactor={onOpenFactor}
                      onOpenResearchFactor={onOpenResearchFactor}
                      onPinMacroSubPane={(code) => setSelectedMacroCode(code)}
                    />
                  )}
                </div>
              )}

              {sideTab === 'research' && (
                <div className="tv-inspector-section tv-research-list">
                  <div className="tv-intel-subtabs" role="tablist" aria-label="策略与研究档案切换">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={researchSubTab === 'strategy'}
                      className={researchSubTab === 'strategy' ? 'active' : ''}
                      onClick={() => setResearchSubTab('strategy')}
                    >
                      策略库
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={researchSubTab === 'cards'}
                      className={researchSubTab === 'cards' ? 'active' : ''}
                      onClick={() => setResearchSubTab('cards')}
                    >
                      研究卡与文件
                    </button>
                  </div>

                  {researchSubTab === 'strategy' ? (
                    <>
                      <div className="tv-subhead">
                        <span>AI 策略生成与库</span>
                        {STRATEGY_GENERATION_ENABLED && <Link to="/strategy">策略生成 ↗</Link>}
                      </div>
                      <TerminalStrategyDockPane
                        asset={asset}
                        onOpenStrategy={(id) => setDocDrawer({ type: 'strategy', id })}
                      />
                    </>
                  ) : (
                    <>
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
                          {relevantCards.slice(0, 6).map((card) => (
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
                          {(filesQuery.data?.items ?? []).slice(0, 6).map((file) => (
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
                    </>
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

        {/* Rightmost 44px TradingView-style Vertical Icon Rail */}
        <nav className="tv-icon-rail" role="tablist" aria-label="右侧研究功能条" aria-orientation="vertical">
          {RAIL_ITEMS.map((item) => {
            const active = !inspectorCollapsed && sideTab === item.key
            return (
              <button
                key={item.key}
                type="button"
                role="tab"
                aria-selected={active}
                aria-label={item.label}
                title={active ? `${item.label}（点击收起）` : item.label}
                className={'tv-rail-btn' + (active ? ' active' : '')}
                onClick={() => handleRailClick(item.key)}
              >
                <TvRailIcon kind={item.key} />
                <span>{item.shortLabel}</span>
              </button>
            )
          })}
        </nav>
      </div>

      <TerminalDocDrawer target={docDrawer} onClose={() => setDocDrawer(null)} onOpenNews={onOpenNews} />
    </section>
  )
}
