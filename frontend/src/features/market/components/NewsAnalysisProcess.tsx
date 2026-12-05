import type { ReactNode } from 'react'
import type { NewsAnalysisProcess } from '@/types'

type UnknownRecord = Record<string, unknown>

interface NormalizedStage {
  key?: string
  title?: string
  record: UnknownRecord
  output: UnknownRecord
  index: number
}

interface TriggerView {
  event?: string
  evidence?: string
}

interface FactorView {
  code?: string
  name?: string
  category?: string
  type?: string
  direction?: string
  logicImpact?: string
  isNewDiscovery: boolean
}

const STAGE_ORDER = ['event_extraction', 'factor_linking', 'decision'] as const
const STAGE_LABELS: Record<string, string> = {
  event_extraction: '事件识别',
  factor_linking: '因子匹配与传导',
  decision: '方向与冲突汇总',
}

function asRecord(value: unknown): UnknownRecord | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as UnknownRecord
    : null
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

function text(value: unknown): string | undefined {
  if (typeof value === 'string') {
    const trimmed = value.trim()
    return trimmed || undefined
  }
  if (typeof value === 'number' && Number.isFinite(value)) return String(value)
  return undefined
}

function usableReason(value: unknown): string | undefined {
  const normalized = text(value)
  return normalized === '待分析' ? undefined : normalized
}

function stringList(value: unknown): string[] {
  return asArray(value)
    .map((item) => text(item))
    .filter((item): item is string => item !== undefined)
}

function finiteNumber(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : undefined
}

function normalizeStages(value: NewsAnalysisProcess | null | undefined): NormalizedStage[] {
  const process = asRecord(value)
  if (!process) return []

  return asArray(process.stages).flatMap((stage, index): NormalizedStage[] => {
    const record = asRecord(stage)
    if (!record) return []
    const key = text(record.key)
    const title = text(record.title)
    if (!key && !title) return []
    return [{
      key,
      title,
      record,
      output: asRecord(record.output) ?? {},
      index,
    }]
  }).sort((left, right) => {
    const leftRank = STAGE_ORDER.indexOf(left.key as typeof STAGE_ORDER[number])
    const rightRank = STAGE_ORDER.indexOf(right.key as typeof STAGE_ORDER[number])
    const normalizedLeft = leftRank === -1 ? STAGE_ORDER.length : leftRank
    const normalizedRight = rightRank === -1 ? STAGE_ORDER.length : rightRank
    return normalizedLeft - normalizedRight || left.index - right.index
  })
}

function stageLabel(stage: NormalizedStage): string {
  return (stage.key && STAGE_LABELS[stage.key]) || stage.title || stage.key || '未命名阶段'
}

function readTriggers(value: unknown): TriggerView[] {
  return asArray(value).flatMap((item): TriggerView[] => {
    if (typeof item === 'string') {
      const event = text(item)
      return event ? [{ event }] : []
    }
    const record = asRecord(item)
    if (!record) return []
    const event = text(record.event)
    const evidence = text(record.evidence)
    return event || evidence ? [{ event, evidence }] : []
  })
}

function readFactors(value: unknown): FactorView[] {
  return asArray(value).flatMap((item): FactorView[] => {
    const record = asRecord(item)
    if (!record) return []
    const factor = {
      code: text(record.code),
      name: text(record.name),
      category: text(record.category),
      type: text(record.type),
      direction: text(record.direction),
      logicImpact: text(record.logic_impact),
      isNewDiscovery: record.is_new_discovery === true,
    }
    return factor.code || factor.name || factor.direction || factor.logicImpact || factor.category || factor.type
      ? [factor]
      : []
  })
}

function factorDirection(value?: string): { label: string; className: string } | null {
  switch (value?.toLowerCase()) {
    case 'positive':
    case '利多':
      return { label: '利多', className: 'text-[#ef4444]' }
    case 'negative':
    case '利空':
      return { label: '利空', className: 'text-[#22c55e]' }
    case 'neutral':
    case '中性':
      return { label: '中性', className: 'text-[#8b949e]' }
    default:
      return null
  }
}

function DetailSection({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <h4 className="mb-1 text-[10px] font-medium tracking-wide text-[#6b7280]">{label}</h4>
      <div className="text-[11px] leading-relaxed text-[#9a9a9a]">{children}</div>
    </div>
  )
}

function StringItems({ items }: { items: string[] }) {
  return (
    <ul className="space-y-1">
      {items.map((item, index) => (
        <li key={`${item}-${index}`} className="flex gap-1.5">
          <span className="shrink-0 text-[#555]">·</span>
          <span className="min-w-0 whitespace-pre-wrap break-words">{item}</span>
        </li>
      ))}
    </ul>
  )
}

function StageMetrics({ stage }: { stage: UnknownRecord }) {
  const attempts = finiteNumber(stage.attempts)
  const latency = finiteNumber(stage.latency_ms)
  const tokens = finiteNumber(stage.total_tokens)
  const metrics: string[] = []
  if (attempts !== undefined && attempts > 1) metrics.push(`尝试 ${Math.round(attempts)} 次`)
  if (latency !== undefined && latency > 0) metrics.push(`耗时 ${Math.round(latency)} ms`)
  if (tokens !== undefined && tokens > 0) metrics.push(`tokens ${Math.round(tokens)}`)
  if (metrics.length === 0) return null
  return <span className="ml-auto text-[9px] font-normal text-[#555]">{metrics.join(' · ')}</span>
}

function EventStage({ output }: { output: UnknownRecord }) {
  const summary = text(output.summary)
  const triggers = readTriggers(output.triggers)
  const variables = stringList(output.economic_variables)
  const uncertainties = stringList(output.uncertainties)
  const hasContent = summary || triggers.length || variables.length || uncertainties.length || output.insufficient_information === true

  return (
    <div className="space-y-3">
      {summary && <DetailSection label="事件摘要"><p className="whitespace-pre-wrap break-words">{summary}</p></DetailSection>}
      {triggers.length > 0 && (
        <DetailSection label="触发事件与证据">
          <ul className="space-y-1.5">
            {triggers.map((trigger, index) => (
              <li key={`trigger-${index}`} className="space-y-0.5">
                {trigger.event && <p className="break-words text-[#b5b5b5]">{trigger.event}</p>}
                {trigger.evidence && <p className="break-words text-[#777]">证据：{trigger.evidence}</p>}
              </li>
            ))}
          </ul>
        </DetailSection>
      )}
      {variables.length > 0 && (
        <DetailSection label="经济变量">
          <div className="flex flex-wrap gap-1">
            {variables.map((variable, index) => (
              <span key={`${variable}-${index}`} className="rounded border border-[#2c2c2c] bg-[#1c1c1c] px-1.5 py-0.5 text-[10px] text-[#999]">
                {variable}
              </span>
            ))}
          </div>
        </DetailSection>
      )}
      {uncertainties.length > 0 && (
        <DetailSection label="不确定性"><StringItems items={uncertainties} /></DetailSection>
      )}
      {output.insufficient_information === true && (
        <p className="rounded border border-[#3a3322] bg-[#211d14] px-2 py-1.5 text-[10px] text-[#c2a86a]">
          信息不足：现有证据不足以形成明确判断
        </p>
      )}
      {!hasContent && <p className="text-[10px] text-[#666]">暂无事件识别输出</p>}
    </div>
  )
}

function FactorStage({ output }: { output: UnknownRecord }) {
  const factors = readFactors(output.factors)
  const rawFactors = output.factors
  const isEmptyList = Array.isArray(rawFactors) && rawFactors.length === 0

  return (
    <DetailSection label="相关因子与传导逻辑">
      {isEmptyList || factors.length === 0 ? (
        <p className="text-[#777]">{isEmptyList ? '无相关因子' : '暂无有效因子明细'}</p>
      ) : (
        <ul className="space-y-1.5">
          {factors.map((factor, index) => {
            const direction = factorDirection(factor.direction)
            return (
              <li key={`${factor.code || factor.name || 'factor'}-${index}`} className="rounded-md border border-[#262626] bg-[#141414] px-2.5 py-2">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="text-[11px] font-medium text-[#c8c8c8]">{factor.name || factor.code || '未命名因子'}</span>
                  {factor.name && factor.code && <code className="text-[9px] text-[#666]">{factor.code}</code>}
                  {factor.category && <span className="text-[9px] text-[#666]">{factor.category}</span>}
                  {factor.type && <span className="text-[9px] text-[#666]">{factor.type}</span>}
                  {factor.isNewDiscovery && <span className="rounded border border-[#30402c] px-1 py-px text-[9px] text-[#8fba82]">新发现</span>}
                  {direction && <span className={`ml-auto text-[10px] ${direction.className}`}>{direction.label}</span>}
                </div>
                {factor.logicImpact && <p className="mt-1 whitespace-pre-wrap break-words text-[10px] leading-relaxed text-[#858585]">{factor.logicImpact}</p>}
              </li>
            )
          })}
        </ul>
      )}
    </DetailSection>
  )
}

function DecisionStage({ output, finalReason }: { output: UnknownRecord; finalReason?: string }) {
  const dominantLogic = text(output.dominant_logic)
  const conflicts = stringList(output.conflicts)
  const outputReason = usableReason(output.reason)
  const showOutputReason = outputReason && outputReason !== finalReason
  const hasContent = dominantLogic || conflicts.length || showOutputReason

  return (
    <div className="space-y-3">
      {dominantLogic && <DetailSection label="主导逻辑"><p className="whitespace-pre-wrap break-words">{dominantLogic}</p></DetailSection>}
      {conflicts.length > 0 && <DetailSection label="冲突与反证"><StringItems items={conflicts} /></DetailSection>}
      {showOutputReason && <DetailSection label="阶段结论"><p className="whitespace-pre-wrap break-words">{outputReason}</p></DetailSection>}
      {!hasContent && <p className="text-[10px] text-[#666]">暂无方向与冲突汇总</p>}
    </div>
  )
}

export default function NewsAnalysisProcessPanel({
  reason,
  horizon,
  process: analysisProcess,
}: {
  reason?: string | null
  horizon?: string | null
  process?: NewsAnalysisProcess | null
}) {
  const finalReason = usableReason(reason)
  const horizonText = text(horizon)
  const stages = normalizeStages(analysisProcess)

  if (!finalReason && stages.length === 0) return null

  return (
    <div className="space-y-2">
      {finalReason && (
        <section className="rounded-xl border border-[#2a2a2a] bg-[#111111] px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[11px] font-medium tracking-wide text-[#8b949e]">分析结论</h2>
            {horizonText && (
              <span className="rounded border border-[#303030] bg-[#1a1a1a] px-1.5 py-0.5 text-[9px] text-[#8b8b8b]">
                {horizonText}
              </span>
            )}
          </div>
          <p className="mt-1.5 whitespace-pre-wrap break-words text-[12px] leading-relaxed text-[#b5b5b5]">{finalReason}</p>
        </section>
      )}

      {stages.length > 0 && (
        <section className="rounded-xl border border-[#2a2a2a] bg-[#111111] p-4" aria-label="AI 推导过程">
          <div className="mb-2 flex items-center justify-between gap-3">
            <h2 className="text-[11px] font-medium uppercase tracking-wide text-[#6b7280]">AI 推导过程</h2>
            <span className="text-[9px] text-[#555]">点击展开各阶段</span>
          </div>
          <div className="space-y-1.5">
            {stages.map((stage, index) => {
              const key = stage.key
              return (
                <details key={`${key || stage.title || 'stage'}-${stage.index}`} className="group rounded-lg border border-[#252525] bg-[#161616]">
                  <summary className="cursor-pointer rounded-lg px-3 py-2.5 text-[11px] text-[#a0a0a0] marker:text-[#555] hover:bg-[#1a1a1a]">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="text-[10px] text-[#555]">{String(index + 1).padStart(2, '0')}</span>
                      <span className="font-medium text-[#c8c8c8]">{stageLabel(stage)}</span>
                      <StageMetrics stage={stage.record} />
                    </span>
                  </summary>
                  <div className="border-t border-[#252525] px-3 py-2.5">
                    {key === 'event_extraction' && <EventStage output={stage.output} />}
                    {key === 'factor_linking' && <FactorStage output={stage.output} />}
                    {key === 'decision' && <DecisionStage output={stage.output} finalReason={finalReason} />}
                    {!STAGE_LABELS[key || ''] && (
                      text(stage.output.summary)
                        ? <p className="whitespace-pre-wrap break-words text-[11px] leading-relaxed text-[#9a9a9a]">{text(stage.output.summary)}</p>
                        : <p className="text-[10px] text-[#666]">暂无阶段明细</p>
                    )}
                  </div>
                </details>
              )
            })}
          </div>
        </section>
      )}
    </div>
  )
}
