import { useMemo, useState } from 'react'
import type { AssetScope, EventEvidence, NewsItem } from '@/types'

const ASSET_NAMES: Record<AssetScope, string> = { cgb: '中国国债', credit: '信用债', futures: '国债期货', ust: '美债' }
const STATE_NAMES: Record<string, string> = {
  not_analyzed: '未分析', no_significant_impact: '无显著影响', insufficient_evidence: '证据不足',
  impact_identified: '已识别影响', analysis_failed: '分析失败',
}
const METRIC_NAMES: Record<string, string> = {
  yield: '收益率',
  credit_spread: '信用利差',
  futures_price: '期货价格',
}
const FACT_NAMES: Record<string, string> = {
  fact: '已发生事实', opinion: '观点', prediction: '预测', market_expectation: '市场预期', confirmed_arrangement: '已确认未来安排',
}

export default function EventImpactDetail({ news, asset, onClose }: { news: NewsItem; asset: AssetScope; onClose: () => void }) {
  const [evidence, setEvidence] = useState<EventEvidence | null>(null)
  const impacts = useMemo(() => (news.asset_impacts ?? []).filter((item) => item.asset_scope === asset), [news.asset_impacts, asset])
  const event = news.public_event

  if (evidence) {
    const versionText = (evidence.source_version ?? '').trim().slice(0, 10)
    const sourceLabel = evidence.source_name || evidence.evidence_type || (evidence as { source_table?: string }).source_table
    return (
      <section className="min-w-0 max-w-full overflow-hidden rounded-xl border border-line-strong bg-surface p-4" aria-label="证据详情">
        <button type="button" onClick={() => setEvidence(null)} className="mb-3 text-xs text-accent-link hover:text-ink">
          ← 返回影响分析
        </button>
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-3 break-all">
          {sourceLabel && <span>{sourceLabel}</span>}
          {versionText && <span>版本 {versionText}</span>}
          {evidence.available_at && <span>可获得于 {evidence.available_at.replace('T', ' ')}</span>}
        </div>
        <h3 className="mt-2.5 text-sm font-semibold leading-snug text-ink break-words">{evidence.title}</h3>
        <blockquote className="mt-3 whitespace-pre-wrap break-words border-l-2 border-accent pl-3 text-xs leading-6 text-ink">
          {evidence.excerpt}
        </blockquote>
        {evidence.source_url && (
          <a href={evidence.source_url} target="_blank" rel="noreferrer" className="mt-3 inline-block text-xs text-accent-link">
            打开原始来源 ↗
          </a>
        )}
      </section>
    )
  }

  return (
    <section className="min-w-0 max-w-full overflow-hidden rounded-xl border border-line-strong bg-surface p-4" aria-label={`${ASSET_NAMES[asset]}影响详情`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-xs font-semibold tracking-[.12em] text-accent-link">EVENT IMPACT DETAIL</div>
          <h2 className="mt-1 text-base font-semibold text-ink">{ASSET_NAMES[asset]}影响</h2>
        </div>
        <button type="button" onClick={onClose} className="shrink-0 whitespace-nowrap text-xs text-ink-2 hover:text-ink">
          收起
        </button>
      </div>
      {event && (
        <div className="mt-3 min-w-0 overflow-hidden rounded-lg border border-line bg-surface p-3">
          <div className="flex flex-wrap gap-2 text-xs text-ink-2">
            <span>{FACT_NAMES[event.fact_state] || event.fact_state}</span>
            <span>{event.event_type}</span>
            <span>事件 #{event.id}</span>
          </div>
          <h3 className="mt-1.5 text-sm font-medium leading-snug text-ink break-words">{event.canonical_title}</h3>
          {event.summary && <p className="mt-1.5 text-xs leading-6 text-ink-2 break-words">{event.summary}</p>}
        </div>
      )}
      <div className="mt-3 grid grid-cols-1 gap-3 min-w-0">
        {impacts.length ? impacts.map((impact, index) => {
          const steps = impact.transmission_path_json ?? (impact as { transmission_path?: string[] }).transmission_path ?? []
          const invalidations = impact.invalidations_json ?? (impact as { invalidations?: string[] }).invalidations ?? []
          return (
            <article key={impact.id ?? index} className="min-w-0 overflow-hidden rounded-lg border border-line bg-surface p-3">
              <div className="flex flex-wrap items-center gap-2">
                <strong className="text-sm text-ink">{impact.instrument_id}</strong>
                <span className="rounded bg-hover px-2 py-0.5 text-xs text-ink-2">
                  {METRIC_NAMES[impact.target_metric] ?? impact.target_metric}
                </span>
                <span className="ml-auto whitespace-nowrap text-xs text-ink-2">{STATE_NAMES[impact.analysis_state]}</span>
              </div>
              {impact.reason && <p className="mt-2.5 text-xs leading-6 text-ink break-words">{impact.reason}</p>}
              {steps.length > 0 && (
                <ol className="mt-2.5 flex flex-wrap items-center gap-1.5 text-xs text-ink-2">
                  {steps.map((step, i) => (
                    <li key={`${i}-${step}`} className="flex max-w-full items-center gap-1.5">
                      <span className="break-words rounded border border-line-strong px-2 py-0.5">{step}</span>
                      {i < steps.length - 1 && <span aria-hidden="true">→</span>}
                    </li>
                  ))}
                </ol>
              )}
              {invalidations.length > 0 && (
                <div className="mt-2.5 text-xs leading-5 text-warn break-words">失效条件：{invalidations.join('；')}</div>
              )}
              {(impact.horizon || impact.confidence != null || impact.data_cutoff_at) && (
                <div className="mt-2.5 flex flex-wrap gap-x-3 gap-y-1 text-xs text-ink-3">
                  {impact.horizon && <span>期限 {impact.horizon}</span>}
                  {impact.confidence != null && <span>置信度 {Math.round(impact.confidence * 100)}%</span>}
                  {impact.data_cutoff_at && <span>截止 {impact.data_cutoff_at.replace('T', ' ')}</span>}
                </div>
              )}
            </article>
          )
        }) : (
          <div className="rounded-lg border border-dashed border-line-strong p-4 text-center text-xs text-ink-3">
            暂无影响记录
          </div>
        )}
      </div>
      {(event?.evidence?.length ?? 0) > 0 && (
        <div className="mt-4 min-w-0">
          <h3 className="text-xs font-medium text-ink">引用证据</h3>
          <div className="mt-2 grid grid-cols-1 gap-2 min-w-0">
            {event!.evidence.map((item) => (
              <button
                type="button"
                key={item.id}
                onClick={() => setEvidence(item)}
                title={`E${item.id} · ${item.title}`}
                className="w-full min-w-0 max-w-full overflow-hidden rounded-lg border border-line bg-surface px-3 py-2 text-left text-xs text-ink-2 hover:border-line-strong"
              >
                <span className="block truncate">E{item.id} · {item.title}</span>
                <small className="mt-1 block truncate text-xs text-ink-3">查看原文摘录与版本信息</small>
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}
