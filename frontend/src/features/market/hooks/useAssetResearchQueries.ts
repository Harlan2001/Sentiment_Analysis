import { useQuery } from '@tanstack/react-query'
import {
  fetchBacktestOverview,
  fetchFactorDetail,
  fetchForecastDiagnosis,
  fetchForecastHistory,
  fetchForecastReport,
  fetchMacroIndicators,
  fetchMarketPanel,
} from '@/api/market'
import { fetchCreditSpreadOverview } from '@/api/creditSpread'
import { fetchFuturesOverview, fetchFuturesTrend } from '@/api/futures'
import { fetchTreasurySpread } from '@/api/treasury'
import { fetchResearchMarket } from '@/api/researchMarket'
import { listResearchCards } from '@/api/chat'
import { fetchFileLibrary } from '@/api/fileLibrary'
import { getWatchlistItems, listResearchAlerts } from '@/api/watchlist'
import { getPortfolio, listPortfolios } from '@/api/portfolio'
import type { SingleAssetScope, SideResearchTab } from '../components/MarketAssetResearchView'

interface AssetResearchQueryOptions {
  asset: SingleAssetScope
  activeTenor: string
  activeVariety: string
  selectedContract: string
  sideTab: SideResearchTab
  signalSubTab: 'signals' | 'review'
  selectedFactor: { id: number; name: string } | null
  backtestHolding: 1 | 5 | 20
  lowerCollapsed: boolean
  lowerTab: string
}

/** Read-only queries; preserves activation rules and cache keys of the asset view. */
export function useAssetResearchQueries({
  asset,
  activeTenor,
  activeVariety,
  selectedContract,
  sideTab,
  signalSubTab,
  selectedFactor,
  backtestHolding,
  lowerCollapsed,
  lowerTab,
}: AssetResearchQueryOptions) {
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
    enabled: sideTab === 'portfolio' || sideTab === 'research',
    staleTime: 2 * 60 * 1000,
    retry: false,
  })
  const portfoliosQuery = useQuery({
    queryKey: ['market-research', 'portfolios'],
    queryFn: () => listPortfolios({ page: 1, pageSize: 4 }),
    enabled: sideTab === 'portfolio' || sideTab === 'research',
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
    enabled: asset === 'cgb' && (sideTab === 'signals' || sideTab === 'quotes'),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const forecastDiagnosisQuery = useQuery({
    queryKey: ['market-research', 'forecast-diagnosis'],
    queryFn: fetchForecastDiagnosis,
    enabled: asset === 'cgb' && sideTab === 'signals',
    staleTime: 10 * 60 * 1000,
    retry: false,
  })
  const forecastHistoryQuery = useQuery({
    queryKey: ['market-research', 'forecast-history'],
    queryFn: () => fetchForecastHistory(14),
    enabled: asset === 'cgb' && sideTab === 'signals' && signalSubTab === 'review',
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
    enabled: (sideTab === 'portfolio' || sideTab === 'research') && Boolean(firstPortfolioId),
    staleTime: 2 * 60 * 1000,
    retry: false,
  })
  const backtestQuery = useQuery({
    queryKey: ['market-research', 'backtest-overview', backtestHolding],
    queryFn: () => fetchBacktestOverview(backtestHolding, 20),
    enabled: asset === 'cgb' && !lowerCollapsed && lowerTab === 'backtest',
    staleTime: 10 * 60 * 1000,
    retry: false,
  })
  const alertsQuery = useQuery({
    queryKey: ['market-research', 'alerts'],
    queryFn: listResearchAlerts,
    staleTime: 2 * 60 * 1000,
    retry: false,
  })

  return {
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
    alertsQuery,
  }
}
