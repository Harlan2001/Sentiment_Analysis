import { API_PREFIX as BASE, request } from './client'

export interface CustomerMarketStatus {
  state: string
  configured: boolean
  message: string
  connection_tested: boolean
  schedule_required: false
  auth_mode: string | null
  snapshot_key: string
}

export interface CustomerObservation {
  asset_scope: string
  instrument_id: string
  metric: string
  dataset_kind: 'curve_yield' | 'futures_price' | 'member_positions'
  value: number | null
  unit: string
  observed_at: string
  observed_at_precision: 'date' | 'datetime'
  available_at: string
  available_at_basis: string
  source: string
  source_version: string
  retrieved_at: string
  quality_status: string
  contract: string | null
}

export interface CustomerMarketReply {
  state: string
  message: string
  validation_cutoff_at: string | null
  observation_anchor_date: string | null
  records: CustomerObservation[]
  coverage: Array<{
    asset_scope: string
    instrument_id: string
    state: string
    sample_count: number
    formal_training_qualified: false
  }>
  limitations: string[]
  issues: string[]
}

export const fetchCustomerMarketStatus = () => request<CustomerMarketStatus>(`${BASE}/research/market-data/status`)
export const fetchMarketValidationSnapshot = () =>
  request<CustomerMarketReply>(`${BASE}/research/market-data/observations?mode=snapshot&limit=200`)
export const testCustomerMarketConnection = () =>
  request<CustomerMarketReply>(`${BASE}/research/market-data/connection-test`, { method: 'POST' })
