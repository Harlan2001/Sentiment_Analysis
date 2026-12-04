import { useMemo, useState } from 'react'
import type { AssetScope, EventEvidence, NewsItem } from '@/types'

const ASSET_NAMES: Record<AssetScope, string> = { cgb: '中国国债', credit: '信用债', futures: '国债期货', ust: '美债' }
const STATE_NAMES: Record<string, string> = {
  not_analyzed: '未分析', no_significant_impact: '无显著影响', insufficient_evidence: '证据不足',
  impact_identified: '已识别影响', analysis_failed: '分析失败',
}
const FACT_NAMES: Record<string, string> = {
  fact: '已发生事实', opinion: '观点', prediction: '预测', market_expectation: '市场预期', confirmed_arrangement: '已确认未来安排',
}

export default function EventImpactDetail({ news, asset, onClose }: { news: NewsItem; asset: AssetScope; onClose: () => void }) {
  const [evidence, setEvidence] = useState<EventEvidence | null>(null)
  const impacts = useMemo(() => (news.asset_impacts ?? []).filter((item) => item.asset_scope === asset), [news.asset_impacts, asset])
  const event = news.public_event

  if (evidence) {
    return <section className="rounded-xl border border-[#30333b] bg-[#111319] p-5" aria-label="证据详情">
      <button type="button" onClick={() => setEvidence(null)} className="mb-4 text-xs text-[#9fb3e7] hover:text-white">← 返回影响分析</button>
      <div className="flex flex-wrap items-center gap-2 text-[10px] text-[#737987]"><span>{evidence.source_name || evidence.evidence_type}</span><span>版本 {evidence.source_version.slice(0, 10)}</span><span>可获得于 {evidence.available_at}</span></div>
      <h3 className="mt-3 text-base font-semibold text-white">{evidence.title}</h3>
      <blockquote className="mt-4 whitespace-pre-wrap border-l-2 border-[#536aa3] pl-4 text-sm leading-7 text-[#c5c8d0]">{evidence.excerpt}</blockquote>
      {evidence.source_url && <a href={evidence.source_url} target="_blank" rel="noreferrer" className="mt-4 inline-block text-xs text-[#9fb3e7]">打开原始来源 ↗</a>}
    </section>
  }

  return <section className="rounded-xl border border-[#30333b] bg-[#111319] p-5" aria-label={`${ASSET_NAMES[asset]}影响详情`}>
    <div className="flex items-start justify-between gap-4"><div><div className="text-[10px] font-semibold tracking-[.14em] text-[#7488bd]">EVENT IMPACT DETAIL</div><h2 className="mt-1 text-lg font-semibold text-white">{ASSET_NAMES[asset]}影响</h2></div><button type="button" onClick={onClose} className="text-xs text-[#858b98] hover:text-white">收起</button></div>
    {event && <div className="mt-4 rounded-lg border border-[#252a34] bg-[#151820] p-4"><div className="flex flex-wrap gap-2 text-[10px] text-[#818896]"><span>{FACT_NAMES[event.fact_state] || event.fact_state}</span><span>{event.event_type}</span><span>事件 #{event.id}</span></div><h3 className="mt-2 text-sm font-medium text-[#e2e4e9]">{event.canonical_title}</h3>{event.summary && <p className="mt-2 text-xs leading-6 text-[#9298a4]">{event.summary}</p>}</div>}
    <div className="mt-4 grid gap-3">
      {impacts.length ? impacts.map((impact, index) => <article key={impact.id ?? index} className="rounded-lg border border-[#252a34] bg-[#15171c] p-4">
        <div className="flex flex-wrap items-center gap-2"><strong className="text-sm text-white">{impact.instrument_id}</strong><span className="rounded bg-[#222631] px-2 py-0.5 text-[10px] text-[#aab2c4]">{impact.target_metric}</span><span className="ml-auto text-[10px] text-[#9aa1ae]">{STATE_NAMES[impact.analysis_state]}</span></div>
        {impact.reason && <p className="mt-3 text-xs leading-6 text-[#b3b7c0]">{impact.reason}</p>}
        {(impact.transmission_path_json?.length ?? 0) > 0 && <ol className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-[#9298a4]">{impact.transmission_path_json!.map((step, i) => <li key={`${i}-${step}`} className="flex items-center gap-2"><span className="rounded border border-[#303642] px-2 py-1">{step}</span>{i < impact.transmission_path_json!.length - 1 && <span>→</span>}</li>)}</ol>}
        {(impact.invalidations_json?.length ?? 0) > 0 && <div className="mt-3 text-[11px] text-[#9f8d78]">失效条件：{impact.invalidations_json!.join('；')}</div>}
        <div className="mt-3 flex flex-wrap gap-3 text-[10px] text-[#686f7c]"><span>期限 {impact.horizon || '未给出'}</span><span>置信度 {impact.confidence == null ? '未给出' : `${Math.round(impact.confidence * 100)}%`}</span><span>截止 {impact.data_cutoff_at || '历史兼容结果'}</span></div>
      </article>) : <div className="rounded-lg border border-dashed border-[#30333b] p-5 text-center text-xs text-[#777e8b]">该资产尚无影响记录；这不表示中性。</div>}
    </div>
    {(event?.evidence?.length ?? 0) > 0 && <div className="mt-5"><h3 className="text-xs font-medium text-[#c9ccd3]">引用证据</h3><div className="mt-2 grid gap-2">{event!.evidence.map((item) => <button type="button" key={item.id} onClick={() => setEvidence(item)} className="rounded-lg border border-[#252a34] bg-[#15171c] px-3 py-2 text-left text-xs text-[#aeb3be] hover:border-[#46516a]"><span className="block truncate">E{item.id} · {item.title}</span><small className="mt-1 block text-[10px] text-[#69717e]">查看原文摘录与版本信息</small></button>)}</div></div>}
  </section>
}
