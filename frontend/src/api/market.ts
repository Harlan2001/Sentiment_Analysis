/**
 * 市场工作台 API（news / factors / forecast / macro-data / discover / returns）
 */
import type {
  NewsItem,
  SimilarNews,
  NewsYieldData,
  ForecastResponse,
  ForecastHistoryResponse,
  MacroIndicatorsResponse,
  MacroDataResponse,
  DiscoverNewsResponse,
  RecommendRankingsResponse,
  MarketPanelResponse,
  FactorDetailData,
  ReturnsCalendarResponse,
  ForecastDiagnosisResponse,
  ForecastCapabilitiesResponse,
  FactorPerformanceResponse,
  BacktestOverviewResponse,
} from '@/types'
import { API_PREFIX as BASE, request } from './client'

export interface ForecastQualificationVersion {
  forecast_version: string
  target_key: string
  result_state: string
  data_cutoff_at: string
  environment: string
  provenance: string
  evidence_json: Array<{
    registry_version: string
    reason: string
    qualification: { candidate_count: number; eligible_count: number; reasons: string[] }
    recovery_conditions: string[]
  }>
}

export function fetchForecastQualification(targetKey: string) {
  return request<{ items: ForecastQualificationVersion[]; schema_available: boolean }>(
    `${BASE}/forecast/research-history?target_key=${encodeURIComponent(targetKey)}&limit=1`,
  )
}

export async function fetchNewsById(id: number, model?: string, includeAllModels: boolean = false): Promise<NewsItem> {
  let url = `${BASE}/news/${id}`
  const params = new URLSearchParams()
  if (model) {
    params.append('model', model)
  }
  if (includeAllModels) {
    params.append('include_all_models', 'true')
  }
  const query = params.toString()
  if (query) {
    url += `?${query}`
  }
  return request<NewsItem>(url)
}

export function fetchSimilarNews(newsId: number): Promise<SimilarNews[]> {
  return request<SimilarNews[]>(`${BASE}/news/similar?news_id=${newsId}`)
}

export function fetchNewsYieldData(
  newsId: number,
  period: string = '10年',
  windowBefore: number = 10,
  windowAfter: number = 10,
): Promise<NewsYieldData> {
  return request<NewsYieldData>(
    `${BASE}/news/${newsId}/yield?period=${encodeURIComponent(period)}&window_before=${windowBefore}&window_after=${windowAfter}`,
  )
}

export interface FactorDefinition {
  id: number | string
  code: string
  name: string
  category: string
  factor_type?: string
  news_count: number
  recent_news_count: number
  activity_7d: number
  activity_30d: number
  activity_365d: number
  positive_count: number
  negative_count: number
  neutral_count: number
  current_direction: '利多' | '利空' | '中性'
  heat_level: '高' | '中' | '低'
  trend_7d: number[]
  latest_event_at: string | null
  namespace?: string
  scope_type?: 'public' | 'asset_specific'
  asset_scopes?: Array<'cgb' | 'credit' | 'futures' | 'ust'>
  status?: string
  version?: number
  source?: 'legacy' | 'p3'
  historical_effectiveness?: { status?: string; sample_count?: number; hit_rate?: number } | null
}

export interface AllFactorsResponse {
  factors: FactorDefinition[]
}

export function fetchAllFactors(): Promise<AllFactorsResponse> {
  return request<AllFactorsResponse>(`${BASE}/factors`)
}

export function fetchFactorActivityOverview(): Promise<AllFactorsResponse> {
  return request<AllFactorsResponse>(`${BASE}/factors/activity-overview`)
}

export function fetchResearchFactors(params: {
  asset_scope?: string
  scope_type?: string
  category?: string
  keyword?: string
  status?: string
} = {}): Promise<AllFactorsResponse> {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => { if (value) query.set(key, value) })
  const suffix = query.size ? `?${query.toString()}` : ''
  return request<AllFactorsResponse>(`${BASE}/research-factors${suffix}`)
}

export interface ResearchFactorApplication {
  id: number
  asset_scope: 'cgb' | 'credit' | 'futures' | 'ust'
  instrument_id: string
  target_metric: string
  horizon: string
  application_status: string
  research_eligible: boolean
  validation_eligible: boolean
  forecast_eligible: boolean
  strategy_eligible: boolean
  limitations_json: string[]
}

export interface ResearchFactorEvidence {
  id: number
  title: string
  excerpt: string
  source_name: string | null
  source_url: string | null
  source_version: string
  available_at: string
  authorization_scope: string
}

export interface ResearchFactorEvent {
  id: number
  event_id: number
  canonical_title: string
  event_summary: string | null
  fact_state: string
  asset_scope: string
  instrument_id: string
  target_metric: string
  target_direction: string | null
  market_effect: string | null
  horizon: string
  driver: string | null
  available_at: string
  evidence: ResearchFactorEvidence[]
}

export interface ResearchFactorDetail {
  id: string
  stable_key: string
  namespace: string
  standard_name: string
  category: string
  factor_type: string
  description: string | null
  version: number
  status: string
  scope_type: 'public' | 'asset_specific'
  aliases: Array<{ id: number; alias_text: string; mapping_basis: string; fact_state_scope: string; version: number }>
  applications: ResearchFactorApplication[]
  events: ResearchFactorEvent[]
  lifecycle: Array<{ id: number; from_status: string; to_status: string; reason: string; effective_at: string; version: number }>
  historical_effectiveness: Array<{ id: number; asset_scope: string; instrument_id: string; target_metric: string; horizon: string; sample_count: number; avg_move: number | null; hit_rate: number | null; majority_base: number | null; eligibility_state: string; calculation_version: string; computed_at: string; metadata_json?: { median_move?: number | null; hit_rate_denominator?: number; exclusion_reasons?: Record<string, number>; sample_ids?: string[]; data_snapshot_ids?: string[]; limitations?: string[] } }>
  transmissions: Array<{ id: number; source_asset_scope: string; source_metric: string; target_asset_scope: string; target_metric: string; relation_type: string; mechanism: string; horizon: string; validation_status: string }>
  direct_conflicts: Array<[number, number]>
}

export function fetchResearchFactorDetail(factorId: string): Promise<ResearchFactorDetail> {
  return request<ResearchFactorDetail>(`${BASE}/research-factors/${encodeURIComponent(factorId)}`)
}

// ========== Forecast Report API ==========

export function fetchForecastReport(date?: string): Promise<ForecastResponse> {
  const params = date ? `?date=${date}` : ''
  return request<ForecastResponse>(`${BASE}/forecast${params}`)
}

export function fetchForecastHistory(limit: number = 30): Promise<ForecastHistoryResponse> {
  return request<ForecastHistoryResponse>(`${BASE}/forecast/history?limit=${limit}`)
}

export function fetchForecastCapabilities(): Promise<ForecastCapabilitiesResponse> {
  return request<ForecastCapabilitiesResponse>(`${BASE}/forecast/capabilities`)
}

/** 预测诊断：历史预测与事后实际收益率对账（只读，不建表）。 */
export function fetchForecastDiagnosis(): Promise<ForecastDiagnosisResponse> {
  return request<ForecastDiagnosisResponse>(`${BASE}/forecast/diagnosis`)
}

// ========== Macro Data API ==========

export function fetchMacroIndicators(): Promise<MacroIndicatorsResponse> {
  return request<MacroIndicatorsResponse>(`${BASE}/macro-data/indicators`)
}

export function fetchMacroData(zbcodes: string[], start?: string, end?: string): Promise<MacroDataResponse> {
  const params = new URLSearchParams()
  params.set('zbcode', zbcodes.join(','))
  if (start) params.set('start', start)
  if (end) params.set('end', end)

  return request<MacroDataResponse>(`${BASE}/macro-data/data?${params.toString()}`)
}

// ── Discover 页面 API ────────────────────────────────────────────────

export function fetchDiscoverNews(params: {
  page?: number;
  page_size?: number;
  direction?: string;
  source?: string;
  days?: number;
  sort?: 'latest' | 'recommend';
  asset_scope?: 'cgb' | 'credit' | 'futures' | 'ust';
  instrument_id?: string;
  horizon?: string;
}): Promise<DiscoverNewsResponse> {
  const sp = new URLSearchParams();
  if (params.page) sp.set('page', String(params.page));
  if (params.page_size) sp.set('page_size', String(params.page_size));
  if (params.direction) sp.set('direction', params.direction);
  if (params.source) sp.set('source', params.source);
  if (params.days) sp.set('days', String(params.days));
  if (params.sort) sp.set('sort', params.sort);
  if (params.asset_scope) sp.set('asset_scope', params.asset_scope);
  if (params.instrument_id) sp.set('instrument_id', params.instrument_id);
  if (params.horizon) sp.set('horizon', params.horizon);
  return request<DiscoverNewsResponse>(`${BASE}/discover/news?${sp}`);
}

/** 推荐排行榜四榜合一（后端进程内 TTL 120s）。 */
export interface RankingOptions {
  asset_scope?: 'cgb' | 'credit' | 'futures' | 'ust'
  instrument_id?: string
  horizon?: string
}

export function fetchRecommendRankings(days = 7, options: RankingOptions = {}): Promise<RecommendRankingsResponse> {
  const params = new URLSearchParams({ days: String(days) })
  for (const [key, value] of Object.entries(options)) if (value) params.set(key, value)
  return request<RecommendRankingsResponse>(`${BASE}/discover/recommend-rankings?${params}`)
}

export function fetchMarketPanel(): Promise<MarketPanelResponse> {
  return request<MarketPanelResponse>(`${BASE}/discover/market-panel`);
}

export interface YieldCurveSnapshot {
  label: string;
  requested_date: string;
  effective_date: string | null;
  substituted: boolean;
  missing: boolean;
  values: Record<string, number | null>;
}

export interface YieldCurveComparisonRow {
  period: string;
  values: Array<number | null>;
  diffs_bp: Array<number | null>;
}

export interface YieldCurveComparisonResponse {
  asset: string;
  asset_label: string;
  source: string;
  unit: string;
  diff_unit: string;
  latest_trade_date: string | null;
  periods: string[];
  curves: YieldCurveSnapshot[];
  comparison_rows: YieldCurveComparisonRow[];
}

export function fetchYieldCurveComparison(dates?: string[]): Promise<YieldCurveComparisonResponse> {
  const query = dates && dates.length > 0 ? `?dates=${encodeURIComponent(dates.join(','))}` : '';
  return request<YieldCurveComparisonResponse>(`${BASE}/discover/yield-curves${query}`);
}

export function fetchFactorDetail(factorId: number): Promise<FactorDetailData> {
  return request<FactorDetailData>(`${BASE}/discover/factor-detail?factor_id=${factorId}`);
}

// ── 收益日历 API ──────────────────────────────────────────────────

export function fetchReturnsCalendar(params: {
  start: string;
  end: string;
}): Promise<ReturnsCalendarResponse> {
  const sp = new URLSearchParams();
  sp.set('start', params.start);
  sp.set('end', params.end);
  return request<ReturnsCalendarResponse>(`${BASE}/returns/calendar?${sp.toString()}`);
}
/** 因子历史表现（事件研究结果，按因子代码查询）。 */
export function fetchFactorPerformance(factorCode: string): Promise<FactorPerformanceResponse> {
  return request<FactorPerformanceResponse>(
    `${BASE}/factors/${encodeURIComponent(factorCode)}/performance`,
  )
}

/** 回测仿真总览：各因子历史表现 + 整体分布。 */
export function fetchBacktestOverview(
  holdingDays = 5,
  minSamples = 20,
): Promise<BacktestOverviewResponse> {
  return request<BacktestOverviewResponse>(
    `${BASE}/factors/backtest-overview?holding_days=${holdingDays}&min_samples=${minSamples}`,
  )
}

export interface PlatformReadiness {
  liveness: 'ok'
  readiness: 'ready' | 'degraded'
  stage: 'P8'
  acceptance_state: 'conditional_engineering_only'
  deterministic_research: { status: string }
  external_llm: { allowed: boolean; business_status: string; reasons: string[] }
  dream_strategy_execution: { allowed: boolean; business_status: string; reasons: string[] }
  formal_backtest_instruments: number
  blockers: string[]
  external_probe_performed: false
}

/** P8 platform boundary; read-only and never probes an external LLM or strategy service. */
export function fetchPlatformReadiness(): Promise<PlatformReadiness> {
  return request<PlatformReadiness>(`${BASE}/research/platform/readiness`)
}
