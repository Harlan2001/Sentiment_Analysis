import { useQuery } from '@tanstack/react-query'
import { API_PREFIX, request } from '@/api/client'

interface Fact {
  ref: string; asset_scope: string; instrument_id: string; value: number; unit: string
  observed_at: string; source: string; source_version: string; available_at: string
  contract: string | null
}
interface Commentary {
  model: string; generated_at: string; data_cutoff_at: string
  sections: Array<{ asset_scope: string; headline: string; explanation: string; watch: string; evidence_refs: string[] }>
  facts: Fact[]
  curve_checks?: Record<string, { shape: string; long_above_short: boolean; same_date: boolean }>
}
const names: Record<string, string> = {
  cn_gov_bond: '中国国债', credit_bond: 'AAA 中短票', cn_treasury_futures: '国债期货价格', us_treasury: '美债',
}

export function MarketCommentaryPanel({ collapsible = false }: { collapsible?: boolean } = {}) {
  const query = useQuery({
    queryKey: ['market-commentary'],
    queryFn: () => request<{ state: string; commentary: Commentary | null }>(`${API_PREFIX}/research/market-data/commentary`),
    staleTime: 300000, retry: false,
  })
  if (query.isError) return <p role="alert">行情解读暂不可读取</p>
  const commentary = query.data?.commentary
  if (!commentary) return null
  const content = <section aria-label="四资产行情解读" className={collapsible ? 'market-commentary-body' : 'my-4 rounded-xl border border-slate-700 bg-[#111820] p-5'}>
    {!collapsible && <header className="mb-4 flex flex-wrap items-center justify-between gap-2">
      <div><h2 className="text-lg font-semibold text-slate-100">四资产行情解读</h2>
        <p className="mt-1 text-xs text-slate-400">{commentary.model} · 基于真实行情的定性研究 · 各资产日期分别列示</p></div>
      <span className="text-xs text-slate-400">数据截止 {commentary.data_cutoff_at}</span>
    </header>}
    <div className="grid gap-4 xl:grid-cols-2">
      {commentary.sections.map(section => <article key={section.asset_scope} className="rounded-lg border border-slate-700 p-4">
        <p className="text-xs text-sky-300">{names[section.asset_scope]}</p>
        <h3 className="my-2 font-semibold text-slate-100">{section.asset_scope === 'cn_treasury_futures'
          ? '具体合约收盘价格'
          : commentary.curve_checks?.[section.asset_scope]?.shape === 'non_monotone'
            ? '期限结构并非单调'
            : commentary.curve_checks?.[section.asset_scope]?.long_above_short
              ? '期限结构：长端高于短端'
              : '当前期限结构与研究关注'}</h3>
        <p className="text-sm leading-6 text-slate-300">{section.explanation}</p>
        <p className="mt-3 text-xs leading-5 text-slate-400">研究关注：{section.watch}</p>
        <div className="mt-3 space-y-2 border-t border-slate-700 pt-3">
          {commentary.facts.filter(fact => fact.asset_scope === section.asset_scope).map(fact => <details key={fact.ref} className="text-xs text-slate-400">
            <summary className="cursor-pointer text-slate-200">{fact.ref} · {fact.instrument_id}{fact.contract ? ` / ${fact.contract}` : ''}：{fact.value}{fact.unit === 'percent' ? '%' : '（每百元面值价格）'} · {fact.observed_at.slice(0, 10)}</summary>
            <p className="mt-1 break-all">来源 {fact.source} · 版本 {fact.source_version}</p>
            <p>可获得于 {fact.available_at} · 实际引用 {section.evidence_refs.includes(fact.ref) ? '是' : '否'}</p>
          </details>)}
        </div>
      </article>)}
    </div>
    <p className="mt-4 text-xs text-slate-500">解读与原始数值分别保存，标题与数值按行情证据校核。内容用于研究，不代表已通过正式预测、持仓或交易资格验证。</p>
  </section>
  if (!collapsible) return content
  return <details className="market-commentary-disclosure">
    <summary className="market-commentary-summary">
      <div className="market-commentary-summary-title">
        <strong>四资产行情解读</strong>
        <span>{commentary.model} · 基于真实行情的定性研究 · 各资产日期分别列示</span>
      </div>
      <div className="market-commentary-summary-right">
        <time>数据截止 {commentary.data_cutoff_at}</time>
        <em className="market-commentary-toggle-label" aria-hidden="true" />
      </div>
    </summary>
    {content}
  </details>
}
