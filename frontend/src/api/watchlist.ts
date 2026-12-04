import { request } from './client'

export type WatchlistObjectType = 'news' | 'event' | 'factor' | 'asset' | 'instrument' | 'macro_signal'
export type WatchlistAssetType = 'cn_gov_bond' | 'credit_bond' | 'cn_treasury_futures' | 'us_treasury'

export type WatchlistItem = {
  id: string
  object_type: WatchlistObjectType
  object_id: string
  title: string
  source_url: string | null
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
  asset_type?: WatchlistAssetType | null
  instrument_id?: string | null
  object_version?: string | number | null
  reference_type?: string | null
  reference_id?: string | null
}

export type MonitoringRule = {
  id: string
  watchlist_item_id: string
  current_version: number
  asset_type: WatchlistAssetType
  instrument_id: string | null
  metric_key: string
  condition_type: string
  operator: string
  threshold_value: number | null
  threshold_unit: string | null
  data_source: string
  source_frequency_seconds: number
  check_frequency_seconds: number
  maximum_data_age_seconds: number
  user_timezone: string
  cooldown_seconds: number
  enabled: boolean
  created_at?: string
  updated_at?: string
}

export type MonitoringRuleInput = Omit<MonitoringRule, 'id' | 'current_version' | 'created_at' | 'updated_at'>

export type ResearchAlert = {
  id: string
  rule_id: string
  rule_version: number
  asset_type?: WatchlistAssetType
  instrument_id?: string | null
  observed_value: number | null
  comparison_value: number | null
  data_at: string | null
  acquired_at: string | null
  evaluated_at: string
  triggered_at: string
  source_record_id: string | null
  status: string
  detail_url: string | null
  message?: string | null
  read_at?: string | null
}

function queryString(values: Record<string, string | undefined>): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) if (value) params.set(key, value)
  const query = params.toString()
  return query ? `?${query}` : ''
}

function json(body: unknown): Pick<RequestInit, 'headers' | 'body'> {
  return { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

export function getWatchlistItems() {
  return queryWatchlistItems()
}

export function queryWatchlistItems(filters: { assetType?: string; objectType?: string; search?: string } = {}) {
  return request<{ items: WatchlistItem[] }>(`/sapi/watchlist${queryString({
    asset_type: filters.assetType,
    object_type: filters.objectType,
    search: filters.search,
  })}`)
}

export function addWatchlistItem(input: {
  object_type: WatchlistObjectType
  object_id: string
  title: string
  source_url?: string
  metadata?: Record<string, unknown>
    asset_type?: WatchlistAssetType
    instrument_id?: string
    object_version?: string | number
    reference_type?: string
    reference_id?: string
}) {
  return request<WatchlistItem>('/sapi/watchlist', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function removeWatchlistItem(itemId: string) {
  return request<{ deleted: boolean }>(`/sapi/watchlist/${itemId}`, { method: 'DELETE' })
}

export function listMonitoringRules() {
  return request<{ items: MonitoringRule[] }>('/sapi/watchlist/monitoring-rules')
}

export function createMonitoringRule(input: MonitoringRuleInput) {
  return request<MonitoringRule>('/sapi/watchlist/monitoring-rules', { method: 'POST', ...json(input) })
}

export function updateMonitoringRule(ruleId: string, input: Partial<MonitoringRuleInput>) {
  return request<MonitoringRule>(`/sapi/watchlist/monitoring-rules/${encodeURIComponent(ruleId)}`, { method: 'PUT', ...json(input) })
}

export function evaluateMonitoringRule(ruleId: string, observation: {
  observed_value?: number | null
  previous_value?: number | null
  event_occurred?: boolean | null
  data_at: string
  acquired_at: string
  evaluated_at: string
  data_batch_id?: string | null
  event_family_id?: string | null
  source_record_id?: string | null
}) {
  return request<{ evaluation_id: string; alert_id: string | null; disposition: string; decision: { matched: boolean; eligible: boolean; status: string; comparison_value: number | null; observed_value: number | null; reason: string | null; dedupe_key: string; downstream_action: null } }>(`/sapi/watchlist/monitoring-rules/${encodeURIComponent(ruleId)}/evaluate`, { method: 'POST', ...json(observation) })
}

export function listResearchAlerts() {
  return request<{ items: ResearchAlert[] }>('/sapi/watchlist/alerts')
}

export function markResearchAlertRead(alertId: string) {
  return request<ResearchAlert>(`/sapi/watchlist/alerts/${encodeURIComponent(alertId)}/read`, { method: 'PATCH' })
}
