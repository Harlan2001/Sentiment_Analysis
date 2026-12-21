import { API_PREFIX, authHeaders, request } from './client'

export type PortfolioId = string | number
export type HoldingId = string | number
export type PortfolioStatus = 'active' | 'archived'
export type PortfolioMode = 'target_allocation' | 'simulated_position'
export type AssetScope = 'china_government_bond' | 'credit_bond' | 'china_government_bond_futures' | 'us_treasury'
export type PositionDirection = 'long' | 'short' | 'neutral_or_not_applicable'

export type PortfolioSummary = {
  id: PortfolioId
  name: string
  description: string | null
  size_amount: number
  as_of_date: string
  target_duration: number | null
  status: PortfolioStatus
  version: number
  created_at: string
  updated_at: string
  holdings_count: number
  invested_weight: number
  cash_weight: number
  /** P6 字段可选以兼容历史组合；缺失时按目标配置展示。 */
  portfolio_mode?: PortfolioMode
  base_currency?: string
}

export type Holding = {
  id: HoldingId
  bond_code: string
  bond_name: string
  asset_category: string
  weight_pct: number | null
  yield_pct: number | null
  duration_years: number | null
  sort_order: number
  note: string | null
  asset_scope?: AssetScope
  instrument_id?: string
  position_direction?: PositionDirection
  original_currency?: string
  quantity?: number | null
  face_value?: number | null
  contract_count?: number | null
  market_value?: number | null
  cost_basis?: number | null
  input_source?: string | null
  data_as_of?: string | null
}

export type AssetAllocation = {
  category: string
  weight: number | null
}

export type PortfolioRiskItem = {
  code: string
  level: string
  title: string
  detail: string
}

export type PortfolioMetrics = {
  invested_weight: number | null
  cash_weight: number | null
  weighted_duration: number | null
  duration_coverage: number | null
  weighted_yield: number | null
  yield_coverage: number | null
  asset_allocations: AssetAllocation[]
  max_holding_weight: number | null
  max_holding_share_of_invested: number | null
  risk_items: PortfolioRiskItem[]
}

export type PortfolioDetail = PortfolioSummary & {
  holdings: Holding[]
  metrics: PortfolioMetrics
}

export type PortfolioListResponse = {
  items: PortfolioSummary[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export type PortfolioSettingsInput = {
  name: string
  description?: string
  size_amount: number
  as_of_date: string
  target_duration?: number | null
  portfolio_mode?: PortfolioMode
  base_currency?: string
}

export type HoldingInput = {
  bond_code: string
  bond_name: string
  asset_category: string
  weight_pct?: number
  yield_pct?: number | null
  duration_years?: number | null
  note?: string | null
  asset_scope?: AssetScope
  instrument_id?: string
  position_direction?: PositionDirection
  original_currency?: string
  quantity?: number | null
  face_value?: number | null
  contract_count?: number | null
  market_value?: number | null
  cost_basis?: number | null
  input_source?: string | null
  data_as_of?: string | null
}

export type PortfolioImportError = {
  row: number
  field: string
  message: string
}

export type PortfolioImportResult = {
  imported_count: number
  errors: PortfolioImportError[]
  portfolio: PortfolioDetail
}

export type P6Position = {
  id: HoldingId
  asset_scope: AssetScope
  instrument_id: string
  position_direction: PositionDirection
  original_currency: string
  target_weight?: number | null
  quantity?: number | null
  face_value?: number | null
  market_value?: number | null
  cost_basis?: number | null
  contract_count?: number | null
  data_as_of?: string | null
  input_source: 'manual' | 'legacy_csv' | 'versioned_csv' | 'authorized_internal'
  data_quality: 'verified' | 'assumption' | 'stale' | 'insufficient'
  version: number
}

export type PortfolioPositionsContract = {
  portfolio: {
    id: string
    mode: PortfolioMode
    name: string
    base_currency: string
    hypothetical_capital?: number | null
    as_of: string
    input_source: P6Position['input_source']
    version: number
  }
  positions: P6Position[]
}

export type RiskCoverage = {
  numerator: number | null
  denominator: number | null
  basis: string
  covered_instrument_count: number
  total_instrument_count: number
  missing_reasons: string[]
}

export type ResearchRiskResult = {
  portfolio_id: string | null
  portfolio_version: number
  position_id: HoldingId | null
  asset_scope: AssetScope
  instrument_id: string | null
  risk_type: string
  risk_factor: string
  risk_direction: string
  value: number | null
  unit: string
  original_currency: string
  market: string
  data_as_of: string | null
  parameter_source: string | null
  parameter_version: string | null
  calculation_method: string
  calculation_version: string
  result_state: 'normal' | 'partial' | 'degraded' | 'missing_data' | 'not_calculable' | 'not_applicable' | 'not_enabled' | 'failed'
  data_quality: string
  coverage: RiskCoverage | null
  missing_reason: string | null
  assumptions: string[]
  limitations: string[]
}

export type RiskCalculationResponse = {
  usage?: 'research_only'
  formal_eligible?: false
  test_only?: boolean
  parameter_digest?: string
  run_id: string
  portfolio_id: string | null
  portfolio_version: number
  valuation_as_of: string
  calculation_version: string
  results: ResearchRiskResult[]
  summaries: ResearchRiskResult[]
  limitations: string[]
}

export type ScenarioShock = {
  risk_factor: string
  shock_value: number
  shock_unit: 'bp' | 'percent'
  asset_scope?: AssetScope
}

export type ScenarioRunResponse = {
  run_id: string
  portfolio_id: string | null
  portfolio_version: number
  scenario_id: string | null
  scenario_version: number
  valuation_as_of: string
  calculation_version: string
  status: ResearchRiskResult['result_state']
  results: Array<{
    position_id: HoldingId | null
    asset_scope: AssetScope
    risk_factor: string
    shock_value: number
    shock_unit: 'bp' | 'percent'
    calculation_method: string
    estimated_pnl: number | null
    currency: string
    result_state: ResearchRiskResult['result_state']
    coverage: RiskCoverage | null
    missing_reason: string | null
    limitations: string[]
  }>
  totals_by_currency: Record<string, number>
  limitations: string[]
}

const BASE = `${API_PREFIX}/portfolios`
const RESEARCH_BASE = `${API_PREFIX}/research/portfolios`

export const portfolioKeys = {
  all: ['portfolios'] as const,
  lists: () => [...portfolioKeys.all, 'list'] as const,
  list: (params: { includeArchived: boolean; page: number; pageSize: number }) =>
    [...portfolioKeys.lists(), params] as const,
  detail: (id: PortfolioId) => [...portfolioKeys.all, 'detail', String(id)] as const,
}

function queryString(values: Record<string, string | number | boolean | undefined>): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined) params.set(key, String(value))
  }
  return params.toString()
}

function json(body: unknown): Pick<RequestInit, 'headers' | 'body'> {
  return { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

export function listPortfolios(params: { includeArchived?: boolean; page?: number; pageSize?: number } = {}) {
  const { includeArchived = false, page = 1, pageSize = 20 } = params
  return request<PortfolioListResponse>(`${BASE}?${queryString({
    include_archived: includeArchived,
    page,
    page_size: pageSize,
  })}`)
}

export function getPortfolio(id: PortfolioId) {
  return request<PortfolioDetail>(`${BASE}/${encodeURIComponent(String(id))}`)
}

export function createPortfolio(input: PortfolioSettingsInput) {
  return request<PortfolioDetail>(BASE, { method: 'POST', ...json(input) })
}

export function updatePortfolio(
  id: PortfolioId,
  input: Partial<PortfolioSettingsInput> & { expected_version: number },
) {
  return request<PortfolioDetail>(`${BASE}/${encodeURIComponent(String(id))}`, {
    method: 'PATCH',
    ...json(input),
  })
}

export function copyPortfolio(id: PortfolioId, name?: string) {
  return request<PortfolioDetail>(`${BASE}/${encodeURIComponent(String(id))}/copy`, {
    method: 'POST',
    ...json(name ? { name } : {}),
  })
}

export function archivePortfolio(id: PortfolioId, expectedVersion: number) {
  return request<PortfolioDetail>(`${BASE}/${encodeURIComponent(String(id))}/archive`, {
    method: 'POST',
    ...json({ expected_version: expectedVersion }),
  })
}

export function restorePortfolio(id: PortfolioId, expectedVersion: number) {
  return request<PortfolioDetail>(`${BASE}/${encodeURIComponent(String(id))}/restore`, {
    method: 'POST',
    ...json({ expected_version: expectedVersion }),
  })
}

export function addPortfolioHolding(id: PortfolioId, input: HoldingInput, expectedVersion: number) {
  return request<PortfolioDetail>(`${BASE}/${encodeURIComponent(String(id))}/holdings`, {
    method: 'POST',
    ...json({ ...input, expected_version: expectedVersion }),
  })
}

export function updatePortfolioHolding(
  id: PortfolioId,
  holdingId: HoldingId,
  input: Partial<HoldingInput>,
  expectedVersion: number,
) {
  return request<PortfolioDetail>(
    `${BASE}/${encodeURIComponent(String(id))}/holdings/${encodeURIComponent(String(holdingId))}`,
    { method: 'PATCH', ...json({ ...input, expected_version: expectedVersion }) },
  )
}

export function deletePortfolioHolding(id: PortfolioId, holdingId: HoldingId, expectedVersion: number) {
  const path = `${BASE}/${encodeURIComponent(String(id))}/holdings/${encodeURIComponent(String(holdingId))}`
  return request<PortfolioDetail>(`${path}?${queryString({ expected_version: expectedVersion })}`, {
    method: 'DELETE',
  })
}

export function reorderPortfolioHoldings(id: PortfolioId, holdingIds: HoldingId[], expectedVersion: number) {
  return request<PortfolioDetail>(`${BASE}/${encodeURIComponent(String(id))}/holdings/order`, {
    method: 'PUT',
    ...json({ expected_version: expectedVersion, holding_ids: holdingIds }),
  })
}

export function importPortfolioHoldings(
  id: PortfolioId,
  file: File,
  mode: 'append' | 'replace',
  expectedVersion: number,
) {
  const body = new FormData()
  body.append('file', file)
  const path = `${BASE}/${encodeURIComponent(String(id))}/holdings/import`
  return request<PortfolioImportResult>(`${path}?${queryString({ mode, expected_version: expectedVersion })}`, {
    method: 'POST',
    body,
  })
}

/** CSV 是二进制响应，不能走会解析标准 data 壳的 request()。 */
export async function exportPortfolioCsv(id: PortfolioId): Promise<Blob> {
  const response = await fetch(`${BASE}/${encodeURIComponent(String(id))}/export`, {
    headers: authHeaders(),
  })
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as { detail?: string; message?: string } | null
    throw new Error(payload?.detail || payload?.message || '导出失败')
  }
  return response.blob()
}

/** 公共 client 目前只保留服务端错误文案；按后端 409 约定识别可恢复的版本冲突。 */
export function isPortfolioConflict(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error)
  return /409|版本.*(?:冲突|变化)|刷新后重试|已归档|并发|已被.*(?:修改|更新|归档)|conflict|expected_version|version mismatch/i.test(message)
}

export function isPortfolioNotFound(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error)
  return /404|不存在|无权访问|not found/i.test(message)
}

export function calculatePortfolioRisk(id: PortfolioId, portfolioContract: PortfolioPositionsContract, valuationAsOf: string) {
  return request<RiskCalculationResponse>(`${RESEARCH_BASE}/${encodeURIComponent(String(id))}/risk-calculations`, {
    method: 'POST',
    ...json({
      portfolio_contract: portfolioContract,
      valuation_as_of: valuationAsOf,
      risk_parameters: [],
      parameter_snapshot_id: `no-qualified-parameters:${portfolioContract.portfolio.version}`,
    }),
  })
}

export function runPortfolioScenario(id: PortfolioId, input: {
  portfolio_version: number
  valuation_as_of: string
  risk_run_id: string
  scenario: {
    id?: string
    scenario_type: 'predefined' | 'user_defined'
    name: string
    version: number
    shocks: ScenarioShock[]
    parameter_source: 'market' | 'vendor' | 'authorized_internal' | 'user_assumption'
    validation_state: 'confirmed' | 'rule_validated'
    effective_from: string
  }
  risk_parameter_snapshot_id: string
}) {
  return request<ScenarioRunResponse>(`${RESEARCH_BASE}/${encodeURIComponent(String(id))}/scenario-runs`, {
    method: 'POST',
    ...json(input),
  })
}

export type P6PositionInput = Omit<P6Position, 'id' | 'version'>

export function getResearchPortfolioContract(id: PortfolioId) {
  return request<PortfolioPositionsContract>(`${RESEARCH_BASE}/${encodeURIComponent(String(id))}`)
}

export function addResearchPosition(id: PortfolioId, position: P6PositionInput, expectedVersion: number) {
  return request<PortfolioPositionsContract>(`${RESEARCH_BASE}/${encodeURIComponent(String(id))}/positions`, {
    method: 'POST',
    ...json({ expected_version: expectedVersion, position }),
  })
}

export function updateResearchPosition(
  id: PortfolioId,
  positionId: HoldingId,
  position: P6PositionInput,
  expectedVersion: number,
) {
  return request<PortfolioPositionsContract>(
    `${RESEARCH_BASE}/${encodeURIComponent(String(id))}/positions/${encodeURIComponent(String(positionId))}`,
    { method: 'PUT', ...json({ expected_version: expectedVersion, position }) },
  )
}

export function deleteResearchPosition(id: PortfolioId, positionId: HoldingId, expectedVersion: number) {
  return request<PortfolioPositionsContract>(
    `${RESEARCH_BASE}/${encodeURIComponent(String(id))}/positions/${encodeURIComponent(String(positionId))}?expected_version=${expectedVersion}`,
    { method: 'DELETE' },
  )
}

export type PortfolioRunHistory = {
  risk_runs: Array<{ id: string; portfolio_version: number; valuation_as_of: string; status: string; calculation_version: string; created_at: string }>
  scenario_runs: Array<{ id: string; portfolio_version: number; valuation_as_of: string; status: string; calculation_version: string; scenario_version: number; created_at: string }>
}

export function getPortfolioRunHistory(id: PortfolioId) {
  return request<PortfolioRunHistory>(`${RESEARCH_BASE}/${encodeURIComponent(String(id))}/runs`)
}
