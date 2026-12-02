import { useQuery } from '@tanstack/react-query'
import { fetchMarketPanel } from '@/api/market'

export const MARKET_PANEL_QUERY_KEY = ['discover', 'market-panel', 'shared'] as const

/** One shared read for every market-panel consumer on a page. */
export function useMarketPanel() {
  return useQuery({
    queryKey: MARKET_PANEL_QUERY_KEY,
    queryFn: fetchMarketPanel,
    staleTime: 5 * 60 * 1000,
  })
}
