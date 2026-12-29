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
      return { label: '利多', className: 'text-up' }
    case 'negative':
    case '利空':
      return { label: '利空', className: 'text-down' }
    case 'neutral':
    case '中性':
      return { label: '中性', className: 'text-ink-2' }
    default:
      return null
  }
}

function DetailSection({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <h4 className="mb-1 text-xs font-medium tracking-wide text-ink-3">{label}</h4>
      <div className="text-xs leading-relaxed text-ink-2">{children}</div>
    </div>
  )
}

function StringItems({ items }: { items: string[] }) {
  return (
    <ul className="space-y-1">
      {items.map((item, index) => (
        <li key={`${item}-${index}`} className="flex gap-1.5">
          <span className="shrink-0 text-ink-3">·</span>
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
  return <span className="ml-auto text-xs font-normal text-ink-3">{metrics.join(' · ')}</span>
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
                {trigger.event && <p className="break-words text-ink">{trigger.event}</p>}
                {trigger.evidence && <p className="break-words text-ink-3">证据：{trigger.evidence}</p>}
              </li>
            ))}
          </ul>
        </DetailSection>
      )}
      {variables.length > 0 && (
        <DetailSection label="经济变量">
          <div className="flex flex-wrap gap-1">
            {variables.map((variable, index) => (
              <span key={`${variable}-${index}`} className="rounded border border-line bg-elevated px-1.5 py-0.5 text-xs text-ink-2">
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
        <p className="rounded border border-warn/40 bg-elevated px-2 py-1.5 text-xs text-warn">
          信息不足：现有证据不足以形成明确判断
        </p>
      )}
      {!hasContent && <p className="text-xs text-ink-3">暂无事件识别输出</p>}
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
        <p className="text-ink-3">{isEmptyList ? '无相关因子' : '暂无有效因子明细'}</p>
      ) : (
        <ul className="space-y-1.5">
          {factors.map((factor, index) => {
            const direction = factorDirection(factor.direction)
            return (
              <li key={`${factor.code || factor.name || 'factor'}-${index}`} className="rounded-md border border-line bg-recessed px-2.5 py-2">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="text-xs font-medium text-ink">{factor.name || factor.code || '未命名因子'}</span>
                  {factor.name && factor.code && <code className="text-xs text-ink-3">{factor.code}</code>}
                  {factor.category && <span className="text-xs text-ink-3">{factor.category}</span>}
                  {factor.type && <span className="text-xs text-ink-3">{factor.type}</span>}
                  {factor.isNewDiscovery && <span className="rounded border border-down/40 px-1 py-px text-xs text-down">新发现</span>}
                  {direction && <span className={`ml-auto text-xs ${direction.className}`}>{direction.label}</span>}
                </div>
                {factor.logicImpact && <p className="mt-1 whitespace-pre-wrap break-words text-xs leading-relaxed text-ink-2">{factor.logicImpact}</p>}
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
      {!hasContent && <p className="text-xs text-ink-3">暂无方向与冲突汇总</p>}
    </div>
  )
}

export default function NewsAnalysisProcessPanel({
  reason,
  horizon,
  process: analysisProcess,
  hideConclusion = false,
  defaultOpen = false,
  defaultOpenFirst = false,
  bare = false,
}: {
  reason?: string | null
  horizon?: string | null
  process?: NewsAnalysisProcess | null
  hideConclusion?: boolean
  defaultOpen?: boolean
  defaultOpenFirst?: boolean
  bare?: boolean
}) {
  const finalReason = usableReason(reason)
  const horizonText = text(horizon)
  const stages = normalizeStages(analysisProcess)
  const showConclusion = Boolean(finalReason && !hideConclusion)

  if (!showConclusion && stages.length === 0) return null

  return (
    <div className="space-y-3">
      {showConclusion && (
        <section className="rounded-xl border border-line bg-surface px-4 py-3.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-medium tracking-wide text-ink-2">分析结论</h2>
            {horizonText && (
              <span className="rounded border border-line bg-surface px-2 py-0.5 text-xs text-ink-2">
                {horizonText}
              </span>
            )}
          </div>
          <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-relaxed text-ink">{finalReason}</p>
        </section>
      )}

      {stages.length > 0 && (
        bare ? (
          <div className="news-process-timeline" aria-label="AI 推导过程">
            {stages.map((stage, index) => {
              const key = stage.key
              const attempts = finiteNumber(stage.record.attempts)
              const latency = finiteNumber(stage.record.latency_ms)
              const tokens = finiteNumber(stage.record.total_tokens)
              const metricHint = [
                attempts && attempts > 1 ? `尝试 ${Math.round(attempts)} 次` : null,
                latency && latency > 0 ? `耗时 ${Math.round(latency)} ms` : null,
                tokens && tokens > 0 ? `tokens ${Math.round(tokens)}` : null,
              ]
                .filter(Boolean)
                .join(' · ')
              const isOpenInitially = defaultOpen || (defaultOpenFirst && index === 0)
              return (
                <details
                  key={`${key || stage.title || 'stage'}-${stage.index}`}
                  open={isOpenInitially}
                  className="news-process-step group"
                >
                  <summary
                    className="news-process-summary"
                    title={metricHint || undefined}
                  >
                    <span className="news-process-step-num">{String(index + 1).padStart(2, '0')}</span>
                    <span className="news-process-step-title">{stageLabel(stage)}</span>
                    <span className="news-process-step-caret" aria-hidden="true">▸</span>
                  </summary>
                  <div className="news-process-step-body">
                    {key === 'event_extraction' && <EventStage output={stage.output} />}
                    {key === 'factor_linking' && <FactorStage output={stage.output} />}
                    {key === 'decision' && <DecisionStage output={stage.output} finalReason={finalReason} />}
                    {!STAGE_LABELS[key || ''] && (
                      text(stage.output.summary)
                        ? <p className="whitespace-pre-wrap break-words text-xs leading-relaxed text-ink">{text(stage.output.summary)}</p>
                        : <p className="text-xs text-ink-3">暂无阶段明细</p>
                    )}
                  </div>
                </details>
              )
            })}
          </div>
        ) : (
          <section className="rounded-xl border border-line bg-surface p-4" aria-label="AI 推导过程">
            <div className="mb-2.5 flex items-center justify-between gap-3">
              <h2 className="text-sm font-medium uppercase tracking-wide text-ink-2">AI 推导过程</h2>
              <span className="text-xs text-ink-3">点击展开各阶段</span>
            </div>
            <div className="space-y-2">
              {stages.map((stage, index) => {
                const key = stage.key
                return (
                  <details
                    key={`${key || stage.title || 'stage'}-${stage.index}`}
                    open={defaultOpen}
                    className="group rounded-lg border border-line-subtle bg-surface"
                  >
                    <summary className="cursor-pointer rounded-lg px-3.5 py-2.5 text-sm text-ink marker:text-ink-3 hover:bg-elevated">
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="text-xs text-ink-3">{String(index + 1).padStart(2, '0')}</span>
                        <span className="font-medium text-ink">{stageLabel(stage)}</span>
                        <StageMetrics stage={stage.record} />
                      </span>
                    </summary>
                    <div className="border-t border-line-subtle px-3.5 py-3">
                      {key === 'event_extraction' && <EventStage output={stage.output} />}
                      {key === 'factor_linking' && <FactorStage output={stage.output} />}
                      {key === 'decision' && <DecisionStage output={stage.output} finalReason={finalReason} />}
                      {!STAGE_LABELS[key || ''] && (
                        text(stage.output.summary)
                          ? <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-ink">{text(stage.output.summary)}</p>
                          : <p className="text-sm text-ink-3">暂无阶段明细</p>
                      )}
                    </div>
                  </details>
                )
              })}
            </div>
          </section>
        )
      )}
    </div>
  )
}
