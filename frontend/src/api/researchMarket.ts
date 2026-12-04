import { API_PREFIX as BASE, request } from './client'

export type ResearchAssetScope = 'cn_gov_bond' | 'credit_bond' | 'cn_treasury_futures' | 'us_treasury'
export type MarketQualityStatus = 'fresh' | 'stale' | 'partial' | 'missing' | 'error'

export interface ResearchMarketObservation {
  observed_at: string
  value: number | null
  unit: string
  components: Record<string, unknown>
}

export interface ResearchMarketInstrument {
  instrument_id: string
  label: string
  selector: string
  metric: string
  unit: string
  latest: ResearchMarketObservation | null
  previous: ResearchMarketObservation | null
  change_value: number | null
  change_unit: string | null
  series: ResearchMarketObservation[]
  metadata: Record<string, unknown>
}

export interface ResearchMarketSnapshot {
  asset_scope: ResearchAssetScope
  display_name: string
  default_instrument: string
  source: { code: string; name: string }
  observed_at: string | null
  published_at: string | null
  available_at: string | null
  ingested_at: string | null
  timezone: string
  calendar: string
  quality: {
    status: MarketQualityStatus
    latest_observation: string | null
    warnings: string[]
    stale_after_days: number | null
  }
  instruments: ResearchMarketInstrument[]
  details: Record<string, unknown>
}

export interface ResearchMarketOverview {
  assets: Record<ResearchAssetScope, ResearchMarketSnapshot>
  generated_at: string
}

export type ResearchHorizon = '1D' | '5D' | '20D'

export interface ResearchMarketPerformance {
  asset_scope: ResearchAssetScope
  instrument_id: string
  target_metric: string
  start_value: number | null
  end_value: number | null
  change_value: number | null
  unit: string
  start_at: string | null
  end_at: string | null
  horizon: ResearchHorizon
  calculation_method: string
  benchmark_id: string | null
  source_references: string[]
  data_snapshot_id: string
  quality_status: 'available' | 'insufficient_data' | 'not_applicable' | 'error'
  calculator_version: string
  components: Record<string, unknown>
  limitations: string[]
}

export function fetchResearchMarket(
  assetScope: ResearchAssetScope,
  selector?: string,
  limit = 60,
): Promise<ResearchMarketSnapshot> {
  const params = new URLSearchParams({ limit: String(limit) })
  if (selector) params.set('selector', selector)
  return request<ResearchMarketSnapshot>(`${BASE}/research/${assetScope}/market?${params.toString()}`)
}

export function fetchResearchMarketOverview(limit = 60): Promise<ResearchMarketOverview> {
  return request<ResearchMarketOverview>(`${BASE}/research/market/overview?limit=${limit}`)
}

export function fetchResearchMarketPerformance(
  assetScope: ResearchAssetScope,
  selector: string,
  horizon: ResearchHorizon,
): Promise<{ result_type: 'market_performance'; items: ResearchMarketPerformance[] }> {
  const params = new URLSearchParams({ selector, horizon })
  return request(`${BASE}/research/${assetScope}/performance?${params.toString()}`)
}
