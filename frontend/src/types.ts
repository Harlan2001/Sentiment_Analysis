export interface YieldPoint {
  date: string
  value: number
}

export interface Factor {
  code: string
  name?: string
  category?: string
  direction?: string // positive | negative | neutral
  driver?: string
}

export interface NewsAnalysisProcessTrigger {
  event?: string
  evidence?: string
  [key: string]: unknown
}

export interface NewsAnalysisProcessFactor {
  code?: string
  name?: string
  category?: string
  type?: string
  direction?: string
  logic_impact?: string
  is_new_discovery?: boolean
  [key: string]: unknown
}

export interface NewsAnalysisProcessOutput {
  summary?: string
  triggers?: Array<NewsAnalysisProcessTrigger | string>
  economic_variables?: string[]
  uncertainties?: string[]
  insufficient_information?: boolean
  factors?: NewsAnalysisProcessFactor[]
  direction?: string
  horizon?: string
  reason?: string
  dominant_logic?: string
  conflicts?: string[]
  [key: string]: unknown
}

export interface NewsAnalysisStage {
  key: 'event_extraction' | 'factor_linking' | 'decision' | string
  title?: string
  status?: string
  attempts?: number
  latency_ms?: number
  total_tokens?: number
  output: NewsAnalysisProcessOutput
  [key: string]: unknown
}

export interface NewsAnalysisProcess {
  version: string
  prompt_version?: string
  stages: NewsAnalysisStage[]
  [key: string]: unknown
}

export interface NewsAnalysisItem {
  direction: string
  horizon: string
  reason: string
  model: string
  factors?: Factor[]
  analysis_process?: NewsAnalysisProcess | null
}

export interface Prediction {
  up_probability: number
  down_probability: number
  neutral_probability: number
  expected_bp_range: string
}

export interface NewsContentBlock {
  id: number
  news_id: number
  block_type: 'text' | 'quote' | 'image' | 'heading' | 'table'
  block_order: number
  content?: string
  heading_level?: 'h1' | 'h2' | 'h3' | 'h4' | 'h5' | 'h6'
  image_url?: string
  image_alt?: string
  image_width?: string
  table_caption?: string
  table_unit?: string
  table_headers?: any[]
  table_rows?: any[][]
  created_at?: string
}

export type AssetScope = 'cgb' | 'credit' | 'futures' | 'ust'
export type ImpactAnalysisState =
  | 'not_analyzed'
  | 'no_significant_impact'
  | 'insufficient_evidence'
  | 'impact_identified'
  | 'analysis_failed'

export interface EventAssetImpact {
  id: number | null
  asset_scope: AssetScope
  instrument_id: string
  target_metric: string
  target_direction: 'up' | 'down' | 'flat' | null
  market_effect: 'bullish' | 'bearish' | 'neutral' | null
  analysis_state: ImpactAnalysisState
  horizon?: string | null
  strength?: number | null
  confidence?: number | null
  reason?: string | null
  transmission_path_json?: string[] | null
  decomposition_json?: Record<string, unknown> | null
  invalidations_json?: string[] | null
  evidence_ids_json?: number[] | null
  model_name?: string | null
  provider_model?: string | null
  prompt_version?: string | null
  data_cutoff_at?: string | null
  generated_at?: string | null
  legacy_adapter?: boolean
}

export interface EventEvidence {
  id: number
  evidence_type: string
  source_name?: string | null
  source_url?: string | null
  content_nature: string
  title: string
  excerpt: string
  published_at?: string | null
  available_at: string
  source_version: string
  relationship?: string
  quote_text?: string | null
}

export interface PublicResearchEvent {
  id: number
  family_id?: number | null
  canonical_title: string
  event_type: string
  fact_state: 'fact' | 'opinion' | 'prediction' | 'market_expectation' | 'confirmed_arrangement'
  summary?: string | null
  event_time?: string | null
  event_time_precision: string
  published_at?: string | null
  available_at: string
  asset_impacts: EventAssetImpact[]
  evidence: EventEvidence[]
}

export interface NewsResearchFactor {
  factor_id: number
  factor_ref: string
  name: string
  category: string
  event_id: number
  impact_id: number
  application_id: number
  review_id: number
  asset_scope: AssetScope
  instrument_id: string
  target_metric: string
  target_direction: string
  market_effect: string | null
  horizon: string
  driver: string | null
  publication_key: string
}

export interface NewsFactorAnalysis {
  id?: number
  status: 'not_started' | 'draft' | 'queued' | 'analyzing' | 'completed' | 'failed' | 'skipped' | 'outdated'
  stage?: string | null
  reason?: string | null
  context_sha256?: string
}

export interface NewsSynthesisAssessment {
  impact_id: number
  asset_scope: AssetScope
  instrument_id: string
  target_metric: string
  horizon: string | null
  analysis_state: ImpactAnalysisState
  synthesis_state: ImpactAnalysisState | 'conflicted'
  target_direction: 'up' | 'down' | 'flat' | null
  market_effect: 'bullish' | 'bearish' | 'neutral' | null
  reason: string
  dominant_logic: string
  application_ids: number[]
  evidence_ids: number[]
  information_gaps: string[]
  invalidations: string[]
}

export interface NewsSynthesis {
  schema_version: string
  event_id: number
  p2_run_id: number
  p3_task_id: number
  context_sha256: string
  model_name: string
  data_cutoff_at: string
  overall_summary: string
  assessments: NewsSynthesisAssessment[]
  cross_asset_notes: Array<{ note: string; impact_ids: number[]; evidence_ids: number[] }>
  conflicts: Array<{ impact_ids: number[] }>
  coverage: Array<{ asset_scope: AssetScope; status: 'available' | 'analysis_failed' | 'not_analyzed'; impact_ids: number[] }>
  approved_factor_count: number
}

export interface NewsSynthesisAnalysis extends Omit<NewsFactorAnalysis, 'status'> {
  status: NewsFactorAnalysis['status'] | 'waiting_p3' | 'upstream_failed'
}

export interface NewsItem {
  id: number
  title: string
  content?: string
  content_blocks?: NewsContentBlock[]
  summary?: string
  publish_time?: string
  publisher?: string
  source?: string // 新闻源：wallstreetcn, yicai 等
  direction?: string // 分析方向：看涨、看跌、中性
  horizon?: string // 分析期限：短期、中期、长期
  reason?: string // 分析原因
  model?: string // 分析模型
  selected_model?: string // 当前选择模型
  factors?: Factor[] // 相关因子列表
  research_factors?: NewsResearchFactor[]
  factor_analysis?: NewsFactorAnalysis
  multi_asset_synthesis?: NewsSynthesis | null
  synthesis_analysis?: NewsSynthesisAnalysis
  importance_score?: number | null
  final_score?: number | null
  score_version?: string | null
  score_status?: 'pending' | 'completed' | 'failed' | 'outdated'
  score_error?: string | null
  score_signals?: Record<string, number | null> | null
  score_details?: ScoreDetails | null
  direction_state?: string
  direction_asset_scope?: AssetScope | null
  analyses?: NewsAnalysisItem[] // 多模型结果
  asset_impacts?: EventAssetImpact[]
  public_event?: PublicResearchEvent | null
  analysis_process?: NewsAnalysisProcess | null // 三阶段 AI 推导过程，旧记录为空
}

export interface NewsSearchItem {
  id: number
  title: string
  publish_time?: string
  source?: string
  direction?: string
  horizon?: string
  reason?: string
  model?: string
  selected_model?: string
  matched_keywords: string[] // 逐条命中的关键词（前端可高亮）
  matched_count: number // 命中关键词数量
  semantic_score: number | null // FAISS 语义相似度（仅语义召回项有值）
}

export interface NewsSearchResponse {
  query: {
    q: string
    keywords: string[]
  }
  total: number
  items: NewsSearchItem[]
}

export interface NewsSource {
  key: string
  name: string
  enabled: boolean
}

export interface SimilarNews {
  news_id: number
  title: string
  score: number
}

export interface SimilarPeriod {
  date_range: {
    start: string
    end: string
  }
  period: string
  similarity_score: number
  news_ids: number[]
}

export interface MultiSimilarityResult {
  news_id: number
  text_similarity: number
  yield_similarity: number
  combined_similarity: number
  period: string
  title?: string
  publish_date?: string
}

export interface RelativeChange {
  date: string
  change: number
}

export interface NewsYieldData {
  news_id: number
  period: string
  publish_date: string
  data: YieldPoint[]
  relative_changes: RelativeChange[]
  window_before: number
  window_after: number
  window_start: string
  window_end: string
}

export interface ForecastPrediction {
  上涨概率: number
  下跌概率: number
  上涨基点: number
  下跌基点: number
  分析理由: string
  置信度?: number
  假设条件?: string[]
  失效条件?: string[]
}

export interface ForecastDriver {
  类型: string
  方向?: '上行' | '下行' | '中性'
  适用周期?: Array<'日' | '周' | '月'>
  理由: string
  证据新闻ID?: number[]
}

export interface ForecastDataStatus {
  包含新闻?: boolean
  包含收益率?: boolean
  新闻截至?: string | null
  收益率截至?: string | null
}

export interface ForecastTarget {
  名称?: string
  期限?: string
  方向口径?: string
}

export interface ScenarioItem {
  描述: string
  概率: number
  触发条件?: string
  应对关注?: string
}

export interface ScenarioAnalysis {
  bullish: ScenarioItem
  bearish: ScenarioItem
  baseline?: ScenarioItem
  black_swan?: ScenarioItem
}

export interface FullForecastReport {
  // 历史报告以中文键名为主；新增字段均为可选，保证旧报告可读。
  预测标的?: ForecastTarget
  数据状态?: ForecastDataStatus
  核心驱动?: ForecastDriver[]
  市场概览?: string
  技术分析?: string
  因子分析?: string
  预测结果?: {
    日?: ForecastPrediction
    周?: ForecastPrediction
    月?: ForecastPrediction
  }
  情景分析?: {
    基准?: ScenarioItem
    牛市?: ScenarioItem
    熊市?: ScenarioItem
    黑天鹅?: ScenarioItem
  }
  策略建议?: string
  风险提示?: string
  生成时间?: string
  报告摘要?: string
}

export interface ForecastReport {
  trade_date: string
  model_name: string
  prompt_version: string
  forecast_type: string // 'full_report', 'day', 'week', 'month'
  prediction: ForecastPrediction | FullForecastReport
  created_at: string
}

export interface ForecastResponse {
  reports: ForecastReport[]
  count: number
}

export interface ForecastHistoryItem {
  date: string
  reports: {
    day?: ForecastPrediction
    week?: ForecastPrediction
    month?: ForecastPrediction
    full_report?: FullForecastReport
  }
}

export interface ForecastHistoryResponse {
  history: ForecastHistoryItem[]
}

export type ForecastCapabilityStatus = 'legacy_compatible' | 'engineering_only' | 'blocked' | 'formal'

export interface ForecastCapabilityTarget {
  target_key: string
  asset_scope: 'cn_gov_bond' | 'credit_bond' | 'cn_treasury_futures' | 'us_treasury'
  instrument_id: string
  target_metric: string
  unit: string
  horizon: '1D' | '5D' | '20D'
  observation_count: number
  forecast_type: 'qualitative' | 'direction' | 'probability' | 'magnitude' | 'interval'
  calendar_id: string
  label_definition: string
  evaluation_methods: string[]
  required_data: string[]
  capability_status: ForecastCapabilityStatus
  capability_reason: string
  blockers: string[]
  legacy_compatible: boolean
  registry_version: string
}

export interface ForecastCapabilitiesResponse {
  registry_version: string
  stage_status: string
  targets: ForecastCapabilityTarget[]
  limitations: string[]
}

// ========== 预测诊断（准确度诊断） ==========

/** 三档结论标签：直接回答"这个预测能不能用"。 */
export type ForecastQuality = 'effective' | 'noise' | 'risk'

/** 按置信度分档的实际表现；sufficient=false 表示样本不足，前端应隐藏统计量。 */
export interface ForecastConfidenceBucket {
  label: string
  sample_size: number
  sufficient: boolean
  hit_rate: number | null
  majority_base: number | null
  avg_abs_error_bp: number | null
}

/** 校准度月度序列：预测看涨占比 vs 实际上涨占比，两者背离即为方向偏置。 */
export interface ForecastCalibrationPoint {
  month: string
  sample_size: number
  predicted_up_share: number | null
  actual_up_share: number | null
}

export interface ForecastHorizonDiagnosis {
  horizon: string
  holding_days: number
  sample_size: number
  hit_count: number
  hit_rate: number | null
  /** 多数类基准：事后无脑猜多数方向的命中率。方向预测的正确对照线，不是 50%。 */
  majority_base: number | null
  delta: number | null
  avg_abs_error_bp: number | null
  predicted_up_share: number | null
  actual_up_share: number | null
  confidence_interval: [number, number] | null
  quality: ForecastQuality
  confidence_buckets: ForecastConfidenceBucket[]
  calibration: ForecastCalibrationPoint[]
}

export interface ForecastDiagnosisResponse {
  period: string
  report_count: number
  horizons: ForecastHorizonDiagnosis[]
  generated_at: string
}

// Tool-related types
export interface NewsCard {
  id: number
  title: string
  summary: string
  date: string
  source: string
  url: string
  direction?: string
  horizon?: string
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface ChatResponse {
  content: string
  usage?: {
    prompt_tokens: number
    completion_tokens: number
    total_tokens: number
  }
  error?: string
  tool_result?: ToolResultPayload
}

export interface ToolResultPayload {
  news?: NewsCard[]
}

export interface ChatResponseWithTools extends ChatResponse {
  tool_result?: ToolResultPayload
}

// ========== Agent / Skill System Types ==========

/** SSE 事件类型 */
export type SSEEventType = 'thinking' | 'content' | 'tool_call' | 'tool_executing' | 'tool_result' | 'done' | 'error'

export interface SSEContentEvent {
  type: 'content'
  content: string
}

export interface ToolCall {
  id: string
  name: string
  arguments: Record<string, unknown>
}

export interface SSEToolCallEvent {
  type: 'tool_call'
  tool_calls: ToolCall[]
}

export interface SSEToolExecutingEvent {
  type: 'tool_executing'
  tool_call_id: string
  tool_name: string
  arguments: Record<string, unknown>
}

export interface SSEToolResultEvent {
  type: 'tool_result'
  tool_call_id: string
  tool_name: string
  result?: unknown
  error?: string
  duration_ms?: number
}

export interface SSEDoneEvent {
  type: 'done'
  usage?: {
    prompt_tokens: number
    completion_tokens: number
    total_tokens: number
  }
}

export interface SSEErrorEvent {
  type: 'error'
  message: string
  code?: string
}

export interface SSEThinkingEvent {
  type: 'thinking'
}

export type SSEEvent =
  | SSEThinkingEvent
  | SSEContentEvent
  | SSEToolCallEvent
  | SSEToolExecutingEvent
  | SSEToolResultEvent
  | SSEDoneEvent
  | SSEErrorEvent

/** 工具调用结果（UI 中使用） */
export interface ToolCallResult {
  toolCallId: string
  toolName: string
  toolDisplayName: string
  toolIcon: string
  input: Record<string, unknown>
  output?: unknown
  error?: string
  durationMs?: number
  status: 'pending' | 'executing' | 'success' | 'error'
  collapsed: boolean
}

/** Agent Skill 定义（欢迎界面展示用） */
export interface AgentSkill {
  name: string
  description: string
  icon: string
  category: 'news' | 'analysis' | 'data' | 'market'
}

/** 扩展的聊天消息（Agent 专用） */
export interface AgentMessage {
  role: 'user' | 'assistant'
  content: string
  toolCalls?: ToolCall[]
  toolResults?: ToolCallResult[]
}

// ========== Factor Candidate Types ==========

export interface FactorCandidate {
  id: number
  code: string
  name: string
  category: string
  similarity_score: number
  ai_recommendation: string
  status: 'pending' | 'reviewing' | 'approved' | 'rejected' | 'merged'
  reviewer_notes?: string
  created_at: string
  reviewed_at?: string
  reviewed_by?: string
  news_id: number
  news_title: string
}

export interface CandidatesResponse {
  candidates: FactorCandidate[]
  count: number
  page: number
  total_pages: number
}

export interface CandidatesStats {
  total: number
  pending: number
  reviewing: number
  approved: number
  rejected: number
  merged: number
}

export interface ReviewAction {
  action: 'approve' | 'reject' | 'merge' | 'start_review'
  reviewer: string
  notes?: string
}

export interface ReviewResponse {
  success: boolean
  message: string
  candidate?: FactorCandidate
}

// ========== Factor Library Types ==========

export interface FactorDefinition {
  code: string
  name: string
  category: string
  description?: string
  last_updated?: string
  /** 新闻活跃度（总新闻数 / 近30天新闻数），用于按活力度排序 */
  news_count?: number
  recent_news_count?: number
}

export interface FactorNewsItem {
  id: number
  title: string
  publish_time: string
  publish_date: string
  direction: string
  horizon: string
  factor_direction: string
}

export interface FactorNewsResponse {
  factor: {
    code: string
    name: string
    category: string
  } | null
  news: FactorNewsItem[]
  count: number
}

export interface AllFactorsResponse {
  factors: FactorDefinition[]
}

export interface FactorsByCategoryResponse {
  category: string
  subcategories: string[]
  factors: FactorDefinition[]
  count: number
}

// ========== Graph Augmentation Types ==========

export interface GraphAugmentNode {
  id: string
  label: string
  direction?: 'up' | 'down'
  for_variable?: string
}

export interface GraphAugmentRelationship {
  source: string
  target: string
  relation: string
}

export interface GraphAugmentResult {
  events: GraphAugmentNode[]
  market_variables: GraphAugmentNode[]
  variable_changes: GraphAugmentNode[]
  valuation_outcomes: GraphAugmentNode[]
  relationships: GraphAugmentRelationship[]
}

export interface GraphAugmentExtractResult {
  summary: string
  main_events: string[]
  main_variable_changes: string[]
  notes: string[]
}

export type GraphAugmentStatus = 'RUNNING' | 'WAITING_REVIEW' | 'COMPLETED' | 'FAILED' | 'REJECTED'

export interface GraphAugmentJob {
  id: number
  news_id: number
  run_id: string
  status: GraphAugmentStatus
  stage: string
  result_json: GraphAugmentResult | null
  extract_json: GraphAugmentExtractResult | null
  created_at: string
  updated_at: string
}

export interface GraphAugmentStartResponse {
  runId: string
}

export interface GraphAugmentStatusResponse {
  runId: string
  status: GraphAugmentStatus
  stage: string
  startedAt: string
  updatedAt: string
}

// ========== Macro Signal Request Log Types ==========

export interface MacroSignalRequestLogItem {
  id: number
  request_id: string
  factor_code: string
  factor_name?: string | null
  signal_type: string
  query_start_time: string | null
  query_end_time: string | null
  decay_lambda: number | null
  signal_value: number | null
  confidence: number | null
  news_count: number
  queried_news: number[]
  success: number // 0 or 1
  error_message: string | null
  started_at: string
  finished_at: string | null
  latency_ms: number | null
}

export interface MacroSignalRequestLogQuery {
  page?: number
  page_size?: number
  request_id?: string
  factor_code?: string
  success?: number
  signal_type?: string
  start_time?: string
  end_time?: string
}

export interface MacroSignalRequestLogListResponse {
  items: MacroSignalRequestLogItem[]
  pagination: {
    page: number
    page_size: number
    total: number
    total_pages: number
  }
  filters: MacroSignalRequestLogQuery
}

// ========== Strategy Types ==========

export interface StrategyDetails {
  // 量化策略
  factor_type?: string
  factor_type_label?: string
  factor_category?: string
  factor_category_label?: string
  research_status?: string
  research_status_label?: string
  frequency?: string
  frequency_label?: string
  data_source?: string
  data_source_label?: string
  variety_code?: string
  exam_id?: string
  exam_interval?: string
  ic_window?: number | null
  subject_category?: string
  breed_code?: string
  // 交易策略
  strategy_type?: string
  strategy_type_label?: string
  version?: string
  scope?: string
  reference?: string
  product_type?: string
  approval_status?: string
}

export interface StrategyItem {
  id: string
  name: string
  category: string
  category_code: string
  sub_category: string
  sub_category_code?: string
  source_type: string
  source_type_label: string
  status: string
  status_code?: string
  risk_level: string
  description: string
  details: StrategyDetails
  create_time: string
  modify_time: string
  raw?: any
}

export interface AllStrategiesResponse {
  success: boolean
  strategies: StrategyItem[]
  quant_strategies: StrategyItem[]
  trading_strategies: StrategyItem[]
  total: number
  quant_total: number
  trading_total: number
  errors?: Array<{ source: string; error: string }>
}

// ========== Change / Strategy Comparison Types ==========

export interface StockRecommendItem {
  code: string
  name: string
  rating: string
  weight: number
  reason: string
  tags: string[]
  risk_level: string
}

export interface StrategyRecommendItem {
  id: string
  name: string
  priority: number
  weight: number
  target_pool: string[]
  trigger_logic: string
}

export interface SummaryStats {
  sentiment?: string
  pos_ratio?: number
  neg_ratio?: number
  hot_tags?: string[]
  market_overview?: string
}

export interface ChangeSnapshotItem {
  id: number
  version_time: string
  window_start: string
  window_end: string
  news_total: number
  news_added_count: number
  news_removed_count: number
  stock_count: number
  strategy_count: number
  generate_status: number
  create_time: string
}

export interface ChangeSnapshotsResponse {
  success: boolean
  items: ChangeSnapshotItem[]
  count: number
}

export interface StockRemovedItem {
  code: string
  name: string
  prev_rating: string
}

export interface StockModifiedItem {
  code: string
  name: string
  old_rating?: string
  new_rating?: string
  old_weight?: number
  new_weight?: number
  old_reason?: string
  new_reason?: string
}

export interface StrategyRemovedItem {
  id: string
  name: string
  prev_priority: number
}

export interface StrategyModifiedItem {
  id: string
  name: string
  old_priority?: number
  new_priority?: number
  old_weight?: number
  new_weight?: number
  old_trigger_logic?: string
  new_trigger_logic?: string
}

export interface ChangeCompareResponse {
  success: boolean
  old_snapshot_id: number
  new_snapshot_id: number
  old_summary: SummaryStats
  new_summary: SummaryStats
  base_info: {
    old_version: string
    new_version: string
    old_window: [string, string]
    new_window: [string, string]
    news_diff: {
      added_count: number
      removed_count: number
    }
  }
  diff_summary: {
    new_stocks: number
    removed_stocks: number
    rating_changes: number
    strategy_changes: number
  }
  stock_changes: {
    added: StockRecommendItem[]
    removed: StockRemovedItem[]
    modified: StockModifiedItem[]
  }
  strategy_changes: {
    added: StrategyRecommendItem[]
    removed: StrategyRemovedItem[]
    modified: StrategyModifiedItem[]
  }
}

export interface ChangeTriggerResponse {
  success: boolean
  message: string
  skipped?: boolean
  snapshot?: Record<string, unknown>
}

// ========== Dashboard Types ==========

export interface ServiceStatusItem {
  ok: boolean
  latency_ms?: number
  loaded?: boolean
  ntotal?: number
  model_name?: string
  dim?: number
  error?: string
}

export interface ServiceStatus {
  mysql: ServiceStatusItem
}

export interface TopCards {
  news_total: number
  analyzed: number
  pending: number
  factor_total: number
  yield_days: number
}

// Module A: News
export interface SourceDistribution {
  source: string
  name: string
  count: number
  percentage: number
}

export interface LatestPerSource {
  source: string
  name: string
  latest_time: string | null
  status: 'ok' | 'yellow' | 'red'
}

export interface Trend7dItem {
  date: string
  [sourceName: string]: { count: number; analyzed_count: number } | string
}

export interface NewsModuleData {
  total: number
  trend_7d: Trend7dItem[]
  source_distribution: SourceDistribution[]
  latest_per_source: LatestPerSource[]
}

// Module B: Analysis
export interface ModelDistribution {
  model: string
  count: number
  percentage: number
}

export interface Direction7dItem {
  date: string
  [direction: string]: number | string
}

export interface AnalysisModuleData {
  analyzed: number
  pending: number
  coverage_pct: number
  model_distribution: ModelDistribution[]
  direction_7d: Direction7dItem[]
  valid_analysis_pct: number
  timeliness_diff_hours: number | null
}

// Module C: Factor
export interface CategoryDistribution {
  category: string
  display_name: string
  count: number
}

export interface TypeDistribution {
  factor_type: string
  count: number
}

export interface FactorTrend {
  date: string
  count: number
}

export interface FactorModuleData {
  total: number
  category_distribution: CategoryDistribution[]
  type_distribution: TypeDistribution[]
  new_factors_7d: number
  new_factors_trend_7d: FactorTrend[]
  association_coverage_pct: number
  update_timeliness_diff_minutes: number | null
}

// Module D: Vector
export interface VectorModuleData {
  indexed_count: number
  pending_count: number
  coverage_pct: number
}

// Module E: Yield
export interface PeriodCompleteness {
  period: string
  display_name: string
  count: number
}

export interface LatestYield {
  period: string
  display_name: string
  latest_date: string | null
  latest_value: number | null
  sparkline: number[]
}

export interface YieldModuleData {
  date_min: string | null
  date_max: string | null
  coverage_days: number
  period_completeness: PeriodCompleteness[]
  latest_yields: LatestYield[]
}

// Module F: Forecast
export interface CoverageDay {
  date: string
  has_report: boolean
}

export interface ForecastModuleData {
  total_reports: number
  latest_date: string | null
  coverage_30d: CoverageDay[]
}

export interface ResearchModuleData {
  total: number
  analyzed: number
  bullish: number
  bearish: number
  neutral: number
}

// Dashboard Core Response
export interface DashboardCoreData {
  generated_at: string
  service_status: ServiceStatus
  top_cards: TopCards
  news: NewsModuleData
  analysis: AnalysisModuleData
  factor: FactorModuleData
  vector: VectorModuleData
  yield: YieldModuleData
  forecast: ForecastModuleData
  research: ResearchModuleData
}

// ========== Behavior / Audit Types ==========

export interface BehaviorStats {
  active_users_today: number
  sessions_today: number
  avg_duration_7d: number
  top_page: string | null
  power_users?: number
  churn_risk_users?: number
  activity_trend?: ActivityTrendItem[]
  hourly_heatmap?: HeatmapItem[]
  page_distribution: { page_route: string; page_title: string; count: number }[]
  page_avg_duration: { page_route: string; avg_sec: number }[]
}

export interface ActivityTrendItem {
  date: string
  dau: number
  sessions: number
}

export interface HeatmapItem {
  hour: number
  day_of_week: number
  count: number
}

export interface AuditLogEntry {
  id: number
  session_id: number
  user_id: number
  username: string
  page_route: string
  page_title: string
  enter_time: string
  leave_time: string | null
  duration_sec: number | null
  exit_type: string | null
  action_type?: string
  action_target?: string
  action_detail?: Record<string, unknown> | null
}

export interface AuditLogResponse {
  items: AuditLogEntry[]
  total: number
  limit: number
  offset: number
  total_pages: number
}

export interface PageVisitEvent {
  page_route: string
  page_title?: string
  enter_time: string
  leave_time?: string
  duration_sec?: number
  exit_type?: string
  action_type?: string
  action_target?: string
  action_detail?: Record<string, unknown>
  client_ts?: string
}

export interface BehaviorBatchResponse {
  received: number
}

// ========== User Profile Types ==========

export interface RadarDimension {
  dimension: string
  score: number // 0-100
  value: number
  unit: string
}

export interface UserPreferences {
  top_pages: { route: string; title: string; affinity: number }[]
  peak_slot: string
  peak_hour: number | null
  hour_distribution: Record<string, number>
  report_focused: boolean
  strategy_focused: boolean
  power_user: boolean
  churn_risk: number
}

export interface ActiveUser {
  id: number
  username: string
  display_name: string
  department: string | null
  company: string | null
  role: string
}

export interface UserBehaviorProfile {
  id: number
  user_id: number
  username: string
  total_sessions: number
  total_page_views: number
  total_active_sec: number
  first_visit: string | null
  last_visit: string | null
  active_days_30d: number
  avg_session_sec: number
  avg_daily_pages_30d: number
  page_affinity: Record<string, number>
  peak_hour: number | null
  hour_distribution: Record<string, number>
  distinct_pages_30d: number
  advanced_feature_used: boolean
  is_power_user: boolean
  is_report_focused: boolean
  is_strategy_focused: boolean
  churn_risk_score: number
  computed_at: string | null
  profile_version: string
  updated_at: string | null
  radar?: RadarDimension[]
  preferences?: UserPreferences
}

export interface UserProfileListResponse {
  profiles: UserBehaviorProfile[]
  count: number
}

export interface UserCompareDimension {
  dimension: string
  label: string
  values: { user_id: number; username: string; value: number }[]
}

export interface UserCompareResponse {
  profiles: UserBehaviorProfile[]
  comparison: UserCompareDimension[]
}

// ========== Token Usage Types ==========

export interface TokenOverview {
  today_tokens: number
  month_tokens: number
  all_tokens: number
  today_calls: number
  today_users: number
  today_failed: number
  by_source: { source: string; tokens: number; calls: number }[]
}

export interface TokenTrendItem {
  date: string
  total: number
  [modelName: string]: number | string
}

export interface TokenTrendResponse {
  trend: TokenTrendItem[]
}

export interface TokenModelDist {
  model: string
  tokens: number
  calls: number
  percentage: number
}

export interface TokenByModelResponse {
  models: TokenModelDist[]
}

export interface UserTokenItem {
  user_id: number
  username: string
  display_name: string
  role: string
  department: string | null
  employee_no: string | null
  is_admin: boolean
  today_tokens: number
  month_tokens: number
  total_tokens: number
  total_calls: number
  active_days_30d: number
  last_active: string | null
}

export interface UserTokenListResponse {
  items: UserTokenItem[]
  total: number
  limit: number
  offset: number
  total_pages: number
}

// ========== Macro Data Types ==========

/** 宏观指标元数据 */
export interface MacroIndicator {
  code: string
  name: string
  category: 'strong' | 'medium' | 'weak' | 'precious' | 'bond' | 'general'
  /** 业务大类分类（价格/货币/利率/实体/进出口等） */
  domain?: string
  desc: string
}

/** 指标分类 */
export interface MacroCategory {
  key: string
  label: string
}

/** /sapi/macro-data/indicators 响应 */
export interface MacroIndicatorsResponse {
  indicators: MacroIndicator[]
  categories: MacroCategory[]
  domains?: MacroCategory[]
  total: number
}

/** 单条宏观数据点 */
export interface MacroDataPoint {
  datestr: string
  value: number | null
}

/** 单个指标的时序数据 */
export interface MacroDataSeries {
  zbcode: string
  name: string
  category: string
  data: MacroDataPoint[]
}

/** /sapi/macro-data/data 响应 */
export interface MacroDataResponse {
  indicators: MacroDataSeries[]
  query: {
    zbcode: string
    start: string | null
    end: string | null
  }
}

export interface AiStrategyNewsReference {
  news_id?: number
  title: string
  pub_time: string
  direction: string
  direction_label?: string
  horizon: string
  reason: string
  usage?: string
}

export interface AiStrategyBacktestMetric {
  key: string
  label: string
  value: string
}

export interface AiStrategyGenerationResponse {
  success: boolean
  data: {
    chat_message: string
    logic_overview: string
    generated_prompt?: string
    strategy: { name: string; description: string; code: string } | null
    generation_status: number
    backtest: { passed: boolean; exit_code: number; summary: string; metrics: AiStrategyBacktestMetric[] }
    references: { news: AiStrategyNewsReference[] }
    elapsed_seconds: number
  }
}

export interface AiStrategyConfirmResponse {
  success: boolean
  data: {
    conversation_id: number
    assistant_message_id: number
    status: string
  }
}

export interface AiStrategyConversation {
  id: number
  title: string
  instrument: string | null
  status: 'active' | 'archived'
  current_local_version_no: number
  last_message_at: string | null
  created_at: string
  updated_at: string
}

export interface AiStrategyConversationMessage {
  id: number
  sequence_no: number
  role: 'user' | 'assistant'
  content: string
  status: 'pending_confirmation' | 'running' | 'succeeded' | 'failed' | 'timed_out'
  generated_prompt: string | null
  system_draft_prompt: string | null
  user_edited_prompt: string | null
  final_sent_prompt: string | null
  context_json: AiStrategyPromptContext | null
  references_json: AiStrategyGenerationResponse['data']['references']['news'] | null
  public_error_message: string | null
  created_at: string
  updated_at: string
}

export interface AiStrategyVersion {
  id: number
  source_message_id: number
  local_version_no: number
  remote_template_version_id: string | null
  remote_template_version_no: number | null
  name: string
  description: string
  code: string
  backtest_passed: boolean | null
  backtest_exit_code: number | null
  backtest_summary: string | null
  backtest_metrics_json: AiStrategyBacktestMetric[] | null
  created_at: string
}

export interface AiStrategyConversationDetailResponse {
  success: boolean
  data: {
    conversation: AiStrategyConversation
    messages: AiStrategyConversationMessage[]
    versions: AiStrategyVersion[]
  }
}

export interface AiStrategyConversationListResponse {
  success: boolean
  data: { items: AiStrategyConversation[] }
}

export interface AiStrategyPromptContext {
  references: AiStrategyNewsReference[]
  instrument: string | null
  frequency: string | null
  model_name: string | null
  lookback_days: number | null
  window_start: string | null
  reference_time: string | null
  generated_at: string | null
  prompt_version: string | null
  market_scope: Record<string, unknown> | null
}

export interface AiStrategyPromptDraftResponse {
  success: boolean
  data: {
    user_message_id: number
    assistant_message_id: number
    status: 'pending_confirmation'
    system_draft_prompt: string
    context: AiStrategyPromptContext
  }
}

export interface AiStrategyConversationCreateResponse {
  success: boolean
  data: AiStrategyConversation
}

// ── Discover 页面类型 ────────────────────────────────────────────────

export interface DiscoverNewsAssetImpact {
  asset_scope: 'cgb' | 'credit' | 'futures' | 'ust';
  asset_label: string;
  instrument_id: string;
  analysis_state?: string | null;
  market_effect: 'bullish' | 'bearish' | 'neutral' | null;
  direction_label: string;
  target_direction?: string | null;
  horizon?: string | null;
}

export interface DiscoverNewsItem {
  id: number;
  title: string;
  summary: string;
  pub_time: string;
  source: string;
  source_name: string;
  thumbnail: string | null;
  direction: string | null;       // positive | negative | neutral
  reason: string;
  factors: { id: number; name: string }[];
  research_factors?: NewsResearchFactor[];
  direction_state?: string;
  direction_asset_scope?: AssetScope | null;
  asset_directions?: Partial<Record<AssetScope, { direction: NewsDirection | null; state: string }>>;
  score_version?: string;
  score_status?: 'pending' | 'completed' | 'failed' | 'outdated';
  score_details?: ScoreDetails | null;
  asset_impacts?: DiscoverNewsAssetImpact[];
  // 推荐排序（sort=recommend）时由后端返回，时间排序模式下为 null
  importance_score: number | null;  // 静态重要性分 0-100
  final_score: number | null;       // 叠加时间衰减后的最终分
  score_signals: Record<string, number | null> | null;
  top_category: string | null;
}

export interface DiscoverNewsResponse {
  items: DiscoverNewsItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

// ── 推荐排行榜（S3-3）────────────────────────────────────────────────

export type NewsDirection = 'positive' | 'negative' | 'neutral'

export interface RankingNewsItem {
  id: number;
  title: string;
  pub_time: string;
  source_name: string;
  direction: NewsDirection | null;
  importance_score: number | null;
  final_score: number | null;
  top_category: string | null;
}

export interface RankingFactorItem {
  id: number;
  name: string;
  category: string;
  news_count: number;
  hit_rate: number | null;
  factor_ref?: string;
  origin?: 'research' | 'legacy';
}

export interface CategoryShare {
  category: string;
  news_count: number;
  share: number;
}

export interface RecommendRankingsResponse {
  days: number;
  top_news: RankingNewsItem[];
  hot_factors: RankingFactorItem[];
  direction_board: {
    positive: RankingNewsItem[];
    negative: RankingNewsItem[];
  };
  category_distribution: CategoryShare[];
  score_version?: string;
  direction_board_asset_scope?: AssetScope;
  direction_boards?: Partial<Record<AssetScope, { positive: RankingNewsItem[]; negative: RankingNewsItem[] }>>;
}

export interface ScoreDetails {
  raw: { selected_asset: AssetScope; asset_factor_count: number }
  asset_components: Partial<Record<AssetScope, { score: number; asset_factor_count: number; components: Record<string, number> }>>
  weights: Record<string, number>
}

export interface YieldRateItem {
  period: string;
  label: string;
  value: number;
  diff_bp: number;
  direction: 'up' | 'down' | 'flat';
  latest_trade_date: string;
  sparkline: { dates: string[]; values: number[] };
}

export interface SpreadData {
  value: number;
  diff_bp: number;
  direction: 'up' | 'down' | 'flat';
}

export interface MarketPanelYields {
  items: YieldRateItem[];
  spread_10y2y: SpreadData | null;
  data_as_of: string | null;
  /** @deprecated Use data_as_of or each item's latest_trade_date. */
  update_date: string | null;
}

export interface FactorActivity {
  id: number;
  name: string;
  category: string;
  news_count: number;
  activity_score: number;
}

export interface AIMarketSummaryData {
  date: string;
  text: string;
  direction: string;
  drivers: string[];
}

export interface YieldDetailData {
  period: string;
  label: string;
  value: number;
  diff_bp: number;
  direction: 'up' | 'down' | 'flat';
  sparkline: { dates: string[]; values: number[] };
  key_metrics: { label: string; value: string }[];
  significant_dates: {
    date: string;
    value: number;
    diff_bp: number;
    direction: 'up' | 'down' | 'flat';
    news: { id: number; title: string; direction: string | null }[];
  }[];
  latest_trade_date: string;
  generated_at: string;
  /** @deprecated Use latest_trade_date. */
  update_date: string;
}

export interface FactorDetailData {
  id: number;
  code: string;
  name: string;
  category: string;
  factor_type: string;
  news_count: number;
  activity_score: number;
  activity_7d: number;
  activity_30d: number;
  activity_365d: number;
  activity_change_7d: number | null;
  current_direction: '利多' | '利空' | '中性';
  heat_level: '高' | '中' | '低';
  latest_event_at: string | null;
  direction_counts: { positive: number; negative: number; neutral: number };
  trend_series: Record<'7d' | '30d' | '365d', {
    date: string;
    positive: number;
    negative: number;
    neutral: number;
    total: number;
  }[]>;
  insight: string;
  daily_counts: { date: string; count: number }[];
  related_news: {
    id: number;
    title: string;
    pub_time: string;
    direction: string | null;
    reason: string;
  }[];
  related_factors: { id: number; name: string; category: string; shared_count: number }[];
}

export interface MarketPanelResponse {
  generated_at: string;
  yields: MarketPanelYields;
  factors: FactorActivity[];
  ai_summary: AIMarketSummaryData | null;
}

// ── 收益日历 ──

export interface CalendarDayItem {
  date: string;
  weekday: string;
  bullish_count: number;
  bearish_count: number;
  neutral_count: number;
  active_factors: { id: number; name: string; category: string; news_count: number; factor_ref?: string; origin?: string }[];
  unavailable_count?: number;
}

export interface YieldChangeItem {
  label: string;
  value: number;
  previous_date: string | null;
  diff_bp: number | null;
  direction: 'up' | 'down' | 'flat' | 'unavailable';
}

export type CalendarMarketAlignment = 'supporting' | 'opposing' | 'neutral' | 'unavailable'

export interface CalendarNewsItem {
  id: number;
  title: string;
  pub_time: string;
  source: string;
  direction: string | null;
  reason: string;
  horizon: string | null;
  factors: { id: number; name: string; direction?: string; factor_ref?: string }[];
  importance_score: number | null;
  score_signals: Record<string, number | null> | null;
  score_status?: string;
  direction_state?: string;
  direction_asset_scope?: string | null;
  top_category: string | null;
  score_version: string | null;
  market_alignment: CalendarMarketAlignment;
}

export interface MacroDataSnapshot {
  code: string;
  name: string;
  value: number | null;
  datestr: string;
}

export interface ReturnsCalendarResponse {
  days: CalendarDayItem[];
  yields_by_date: Record<string, Record<string, YieldChangeItem>>;
  news_by_date: Record<string, CalendarNewsItem[]>;
  macro_by_month: Record<string, MacroDataSnapshot[]>;
  query: { start: string; end: string };
}

// ========== 国债期货持仓（中金所） ==========

export interface FuturesVariety {
  variety: string
  label: string
}

export interface FuturesContract {
  contract: string
  variety: string
  label: string
}

export interface FuturesComparisonItem {
  variety: string
  label: string
  long_total: number
  short_total: number
  ratio: number | null
}

export interface FuturesOverviewResponse {
  trade_date: string | null
  varieties: FuturesVariety[]
  contracts: FuturesContract[]
  comparison: FuturesComparisonItem[]
}

export interface FuturesRankingRow {
  rank_no: number
  volume_trader: string | null
  volume: number | null
  volume_change: number | null
  long_trader: string | null
  long_position: number | null
  long_change: number | null
  short_trader: string | null
  short_position: number | null
  short_change: number | null
}

export interface FuturesRankingResponse {
  trade_date: string
  contract: string
  rows: FuturesRankingRow[]
  summary: {
    long_total: number
    short_total: number
    /** 前 20 名多头合计 / 空头合计 */
    long_short_ratio: number | null
    long_change_total: number
    short_change_total: number
  }
}

export interface FuturesTrendPoint {
  date: string
  contract: string
  long_total: number
  short_total: number
  ratio: number | null
}

export interface FuturesTrendResponse {
  variety: string
  contract: string | null
  label: string
  series: FuturesTrendPoint[]
}

export interface FuturesSyncResult {
  trade_date: string
  fetched: number
  inserted: number
  updated: number
}

// ========== 政策文件分析（工作流内） ==========

export type PolicyDocStatus = 'queued' | 'uploaded' | 'analyzing' | 'completed' | 'failed'

/** 对债市影响方向；neutral 表示中性或信息不足无法判断。 */
export type PolicyImpactDirection = 'bullish' | 'bearish' | 'neutral'

export interface PolicyEvidence {
  /** 原文摘录（逐字来自文件） */
  text: string
  /** 由该段得出的判断 */
  inference: string
}

export interface PolicyAnalysis {
  summary: string | null
  domains: string[] | null
  impact_direction: PolicyImpactDirection | null
  impact_reason: string | null
  evidence: PolicyEvidence[] | null
  key_points: string[] | null
  model_name: string | null
  created_at: string
}

export interface PolicyDocumentItem {
  id: number
  title: string
  original_filename: string | null
  issuer: string | null
  document_no: string | null
  publish_date: string | null
  page_count: number | null
  status: PolicyDocStatus
  error_message: string | null
  model_name: string | null
  created_at: string
  impact_direction: PolicyImpactDirection | null
  stage?: string | null
  focus_title?: string | null
  analysis_requirement?: string | null
  retry_count?: number
  updated_at?: string | null
}

export interface PolicyDocumentDetail extends Omit<PolicyDocumentItem, 'impact_direction'> {
  /** 正文预览（前 2000 字） */
  text_preview: string
  analysis: PolicyAnalysis | null
}

export interface PolicyDocumentStats {
  total: number
  analyzed: number
  bullish: number
  bearish: number
  neutral: number
}

export interface PolicyDocumentListResponse {
  items: PolicyDocumentItem[]
  total: number
  page: number
  page_size: number
  total_pages: number
  /** 与当前筛选条件相同的全量统计；可选用于兼容旧调用方 mock。 */
  stats?: PolicyDocumentStats
}

// ========== 信用利差 ==========

export interface CreditSpreadPoint {
  date: string
  /** 信用债收益率(%) */
  credit: number
  /** 同期限国债收益率(%) */
  gov: number
  /** 利差(bp) */
  spread_bp: number
}

export interface CreditTermStructureItem {
  term: string
  credit: number
  gov: number
  spread_bp: number
}

export interface CreditSpreadOverview {
  term: string
  /** 最新一条；无数据时为 null */
  latest: CreditSpreadPoint | null
  /** 当前利差在历史序列中的分位（0-100） */
  percentile?: number
  min_bp?: number
  max_bp?: number
  avg_bp?: number
  sample_size?: number
  available_terms: string[]
  series: CreditSpreadPoint[]
  term_structure: CreditTermStructureItem[]
}

export interface CreditSpreadTerms {
  terms: string[]
  all_terms: string[]
}

export interface CreditSpreadSyncResult {
  fetched: number
  inserted: number
  updated: number
}

// ========== 因子事件研究（回测仿真） ==========

export interface FactorPerformanceHolding {
  holding_days: number
  sample_size: number
  hit_count: number
  /** 方向命中率 */
  hit_rate: number | null
  /** 多数类基准：无脑猜多数方向的命中率（方向命中率的正确对照组） */
  majority_base: number | null
  avg_move_bp: number | null
  median_move_bp: number | null
  period_start: string | null
  period_end: string | null
  computed_at?: string
}

export interface FactorPerformanceYear {
  period_label: string
  holding_days: number
  sample_size: number
  hit_rate: number | null
  majority_base: number | null
  avg_move_bp: number | null
}

export interface FactorPerformanceResponse {
  factor_code: string
  holding: FactorPerformanceHolding[]
  yearly: FactorPerformanceYear[]
  computed_at: string | null
  min_samples: number
}

// ========== 中美利差 ==========

export interface TreasurySpreadPoint {
  date: string
  /** 中债收益率(%) */
  cn: number
  /** 美债收益率(%) */
  us: number
  /** 利差(bp) = 中债 − 美债 */
  spread_bp: number
}

export interface TreasuryCurvePoint {
  term: string
  value: number
}

export interface TreasurySpreadOverview {
  term: string
  latest: TreasurySpreadPoint | null
  percentile?: number
  min_bp?: number
  max_bp?: number
  avg_bp?: number
  sample_size?: number
  available_terms: string[]
  series: TreasurySpreadPoint[]
  /** 最新日期的美债曲线 */
  curve: TreasuryCurvePoint[]
}

export interface TreasurySyncResult {
  year: number
  fetched: number
  inserted: number
  updated: number
}

// ========== 回测仿真总览 ==========

export interface BacktestOverviewItem {
  factor_code: string
  /** 因子主键 id（用于跳转因子详情页；详情路由按 id 取数） */
  factor_id: number | null
  factor_name: string | null
  sample_size: number
  hit_rate: number | null
  majority_base: number | null
  avg_move_bp: number | null
  median_move_bp: number | null
  /** 样本是否达到阈值 */
  sufficient: boolean
  /** 命中率 − 基准（pt） */
  delta: number | null
}

export interface BacktestOverviewResponse {
  holding_days: number
  min_samples: number
  summary: {
    factors: number
    total_samples: number
    avg_hit_rate: number | null
    avg_base: number | null
    sufficient: number
    above_base: number
  }
  items: BacktestOverviewItem[]
}
