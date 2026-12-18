import { request } from './client'

export type StrategyStages = {
  generation: 'succeeded' | 'failed' | 'not_started'
  code_review: 'passed' | 'rejected' | 'not_started'
  sandbox: 'succeeded' | 'failed' | 'timed_out' | 'blocked' | 'not_started'
  experimental_backtest: 'passed' | 'blocked' | 'failed'
  formal_backtest: 'passed' | 'blocked'
}

export type StrategyExecutionResult = {
  id: string
  attempt_id: string
  formal_result: boolean
  assessment_json: {
    usage: 'research' | 'development_test'
    stages: StrategyStages
    formal_status: 'passed' | 'blocked'
    experimental_status: 'passed' | 'blocked' | 'failed'
    reasons: string[]
  }
  evidence_json: {
    usage: 'research' | 'development_test'
    strategy_content_hash: string | null
    execution_fingerprint: string | null
    data_snapshot_version: string
    proofs: { kind: string; source_version: string }[]
  }
}

export function getStrategyExecutionResult(attemptId: string) {
  return request<StrategyExecutionResult>(`/sapi/research/strategies/attempts/${encodeURIComponent(attemptId)}/result`)
}

/** 列表卡片所需的最近一轮摘要（后端 build_conversation_summary） */
export type StrategyConversationSummary = {
  /** 最后一条 assistant 消息状态：idle/pending_confirmation/running/succeeded/failed/timed_out/cancelled */
  turn_status: string
  verdict: ValidationVerdict | null
  verdict_passed: boolean
  failure_reason: string | null
  instrument: string | null
  instrument_code: string | null
  backtest_mode: string | null
  candle_interval: string | null
  trade_count: number | null
  /** 年化收益原始值（如 "2.1%"），未跑出指标时为 null */
  annual_return: string | null
}

export type StrategyConversation = {
  id: number
  title: string
  instrument: string | null
  status: string
  current_local_version_no: number
  last_message_at: string | null
  created_at: string
  updated_at: string
  summary: StrategyConversationSummary
}

export type StrategyMessage = {
  id: number
  sequence_no: number
  role: 'user' | 'assistant'
  content: string
  status: string
  generated_prompt?: string
  system_draft_prompt?: string
  user_edited_prompt?: string
  final_sent_prompt?: string
  references_json?: unknown
  context_json?: unknown
  /** 我方验收门结论；验收门上线前的历史消息为 null */
  validation_json?: StrategyValidation | null
  public_error_message?: string | null
  remote_message_id?: string | null
  /**
   * B1 生成阶段：preparing/generating/backtest_checking/regenerating/
   * revising/validating，终态与 status 对齐；旧消息为 null。
   */
  stage?: string | null
  stage_updated_at?: string | null
  /** 确认开跑的时刻；已用时长与 16 分钟轮询上限的锚点（刷新不重置） */
  run_started_at?: string | null
  /** 回测日志尾部快照（最近约 28 行），4s 轮询刷新 */
  log_tail?: string | null
  /** 本轮生成耗时秒数（含远端自动重生与回测等待） */
  elapsed_seconds?: number | null
  created_at: string
  updated_at: string
}

export type StrategyVersion = {
  id: number
  source_message_id: number
  local_version_no: number
  name: string
  description: string
  code: string
  backtest_passed: boolean | null
  backtest_exit_code: string | null
  backtest_summary: string
  backtest_metrics_json: unknown
  created_at: string
}

/** 因子信号面板的一行；字段与后端 signal_panel.FactorSignal.to_dict() 对应 */
export type FactorSignal = {
  code: string
  name: string
  category: string
  factor_type: string
  direction: 'positive' | 'negative' | 'neutral'
  direction_label: string
  signal_score: number
  confidence: number
  event_count: number
  positive_count: number
  negative_count: number
  hit_rate: number | null
  majority_base: number | null
  sample_size: number
  holding_days: number
  latest_event_time: string | null
  /** 口径标注：历史命中率来自全部模型混合的事件研究 */
  caliber: string
}

export type FactorSignalPanel = {
  items: FactorSignal[]
  count: number
  window_days: number
  model_name: string
  holding_days: number
  min_samples: number
  caliber: string
  reference_time: string | null
}

/** 验收门三步判定的单项结果 */
export type ValidationStep = {
  step: string
  ok: boolean
  detail?: string
}

export type ValidationVerdict = 'passed' | 'no_trade' | 'backtest_failed' | 'backtest_error'

export type StrategyValidation = {
  verdict: ValidationVerdict
  passed: boolean
  retryable: boolean
  steps: ValidationStep[]
  trade_count: number | null
  raw_trade_line: string | null
  symbol_whitelisted: boolean
  reason: string
}

/** 草稿快照里可还原的情报元信息 */
export type DraftContext = {
  instrument?: string | null
  instrument_code?: string | null
  backtest_mode?: string | null
  candle_interval?: string | null
  model_name?: string | null
  prompt_version?: string | null
  reference_time?: string | null
  factor_panel?: FactorSignalPanel | null
  token_used?: number | null
  token_budget?: number | null
  [key: string]: unknown
}

export type StrategyConversationDetail = {
  conversation: StrategyConversation
  messages: StrategyMessage[]
  versions: StrategyVersion[]
}

export type StrategyDraft = {
  user_message_id: number
  assistant_message_id: number
  status: string
  system_draft_prompt: string
  context: DraftContext
}

export async function getStrategyConversations(limit = 50) {
  return request<{ items: StrategyConversation[] }>(`/sapi/ai-strategy-generation/conversations?limit=${limit}`)
}

export function getStrategyConversation(id: number) {
  return request<StrategyConversationDetail>(`/sapi/ai-strategy-generation/conversations/${id}`)
}

export function createStrategyConversation(title: string) {
  return request<StrategyConversation>('/sapi/ai-strategy-generation/conversations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  })
}

export function createStrategyDraft(
  conversationId: number,
  requirement: string,
  lookbackDays = 7,
  options: { instrumentCode?: string; backtestMode?: string; candleInterval?: string } = {},
) {
  return request<StrategyDraft>(`/sapi/ai-strategy-generation/conversations/${conversationId}/draft`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      requirement,
      lookback_days: lookbackDays,
      ...(options.instrumentCode ? { instrument_code: options.instrumentCode } : {}),
      ...(options.backtestMode ? { backtest_mode: options.backtestMode } : {}),
      ...(options.candleInterval ? { candle_interval: options.candleInterval } : {}),
    }),
  })
}

export function confirmStrategyDraft(conversationId: number, assistantMessageId: number, editedPrompt: string) {
  return request<Record<string, unknown>>(`/sapi/ai-strategy-generation/conversations/${conversationId}/drafts/${assistantMessageId}/confirm`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ edited_prompt: editedPrompt }),
  })
}

export function abandonStrategyDraft(conversationId: number, assistantMessageId: number) {
  return request<{ status: string }>(
    `/sapi/ai-strategy-generation/conversations/${conversationId}/drafts/${assistantMessageId}/abandon`,
    { method: 'POST' },
  )
}

/** 放弃等待运行中的生成：本地置 cancelled，对端仍会跑完、结果不回收 */
export function cancelWaitStrategyGeneration(conversationId: number, assistantMessageId: number) {
  return request<{ status: string; note: string }>(
    `/sapi/ai-strategy-generation/conversations/${conversationId}/drafts/${assistantMessageId}/cancel-wait`,
    { method: 'POST' },
  )
}

export type StrategyCapabilityState =
  | 'not_enabled'
  | 'configured'
  | 'basic_validated'
  | 'formal_research_backtest'

export type SupportedInstrument = {
  code: string
  label: string
  capability_state?: StrategyCapabilityState
  formal_backtest_enabled?: boolean
  legacy_generation_enabled?: boolean
  limitations?: string[]
}
export type SupportedInstruments = {
  default: string
  instruments: SupportedInstrument[]
  excluded: { code: string; reason: string }[]
}

export function getSupportedInstruments() {
  return request<SupportedInstruments>('/sapi/ai-strategy-generation/instruments')
}

export type StrategyCapability = {
  instrument_code: string
  label: string
  asset_scope: string
  instrument_kind: string
  market: string
  currency: string
  state: StrategyCapabilityState
  research_enabled: boolean
  formal_backtest_enabled: boolean
  legacy_generation_enabled: boolean
  limitations: string[]
  rejection_reasons: string[]
  capability_version: number
}

export function getStrategyCapabilities() {
  return request<{ items: StrategyCapability[] }>('/sapi/research/strategies/capabilities')
}

export function preflightStrategy(instrumentCode: string, executionClass: 'diagnostic' | 'experimental' | 'formal') {
  return request<{
    allowed: boolean
    business_status: 'allowed' | 'capability_rejected'
    execution_class: string
    capability: StrategyCapability
    reasons: string[]
    downstream_action: null
  }>('/sapi/research/strategies/preflight', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ instrument_code: instrumentCode, execution_class: executionClass }),
  })
}

export function archiveStrategyConversation(conversationId: number) {
  return request<{ archived: boolean }>(`/sapi/ai-strategy-generation/conversations/${conversationId}/archive`, { method: 'PATCH' })
}

export function deleteStrategyConversation(conversationId: number) {
  return request<{ deleted: boolean }>(`/sapi/ai-strategy-generation/conversations/${conversationId}`, { method: 'DELETE' })
}

export function restoreStrategyConversation(conversationId: number) {
  return request<StrategyConversation>(`/sapi/ai-strategy-generation/conversations/${conversationId}/restore`, { method: 'POST' })
}

export function permanentlyDeleteStrategyConversation(conversationId: number) {
  return request<{ deleted: boolean }>(`/sapi/ai-strategy-generation/conversations/${conversationId}/permanently`, { method: 'DELETE' })
}
