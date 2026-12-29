import type { AssetScope, NewsResearchFactor, NewsSynthesis, NewsSynthesisAnalysis } from '@/types'

const ASSETS: Record<AssetScope, string> = {
  cgb: '中国国债', credit: '信用债', futures: '国债期货', ust: '美债',
}
const STATUS: Record<NewsSynthesisAnalysis['status'], string> = {
  not_started: '等待综合研判', draft: '等待入队', queued: '综合研判排队中',
  analyzing: '正在整理主导逻辑和证据', completed: '综合研判完成',
  failed: '综合研判失败，可在任务中心重试', skipped: '本轮暂不生成综合研判',
  outdated: '分析材料已更新，等待新的综合研判', waiting_p3: '等待因子处理完成',
  upstream_failed: '因子处理失败，等待重试',
}
const IMPACT_STATUS: Record<string, string> = {
  impact_identified: '已识别影响', no_significant_impact: '无显著影响',
  insufficient_evidence: '证据不足', analysis_failed: '分析失败', not_analyzed: '尚未分析',
  conflicted: '同口径存在方向冲突',
}
const METRICS: Record<string, string> = { yield: '收益率', credit_spread: '信用利差', futures_price: '期货价格' }
const DIRECTIONS = { up: '上行', down: '下行', flat: '无显著影响' }

export function usesMultiAssetPipeline(publishedAt?: string) {
  if (!publishedAt) return false
  const day = /(?:Z|[+-]\d{2}:\d{2})$/.test(publishedAt)
    ? new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    }).format(new Date(publishedAt))
    : publishedAt.slice(0, 10)
  return day >= '2026-11-22'
}

export function synthesisNeedsPolling(status?: NewsSynthesisAnalysis['status']) {
  return status === 'queued' || status === 'analyzing' || status === 'waiting_p3'
}

export default function NewsSynthesisPanel({ result, analysis, factors = [], onSelectAsset, onSelectFactor }: {
  result?: NewsSynthesis | null
  analysis?: NewsSynthesisAnalysis
  factors?: NewsResearchFactor[]
  onSelectAsset: (asset: AssetScope) => void
  onSelectFactor: (factorRef: string) => void
}) {
  const current = analysis?.status === 'completed' ? result : null
  return (
    <section className="rounded-xl border border-[#2a2a2a] bg-[#111111] p-5" aria-label="多资产综合研判">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-medium text-[#d6d6d6]">多资产综合研判</h2>
        <span role="status" className="text-xs text-[#8b949e]">{STATUS[analysis?.status ?? 'not_started']}</span>
      </div>
      {analysis?.reason && <p className="mt-3 text-sm text-[#8b949e]">{analysis.reason}</p>}
      {current && <>
        <p className="mt-4 text-sm leading-relaxed text-[#d6d6d6]">{current.overall_summary}</p>
        {current.approved_factor_count === 0 && (
          <p className="mt-2 text-xs text-[#8b949e]">本轮没有已通过的因子，说明依据已保存的资产影响。</p>
        )}
        <div className="mt-3 flex flex-wrap gap-3 text-xs text-[#8b949e]">
          {current.coverage.filter(row => row.status !== 'available').map(row => (
            <span key={row.asset_scope}>{ASSETS[row.asset_scope]}：{IMPACT_STATUS[row.status]}</span>
          ))}
        </div>
        <div className="mt-4 grid gap-3">
          {current.assessments.map(item => (
            <article key={item.impact_id} className="rounded-lg border border-[#252525] bg-[#161616] p-4">
              <h3 className="text-sm text-[#d6d6d6]">
                {ASSETS[item.asset_scope]} · {item.instrument_id} · {item.horizon ?? '期限未明确'}
                <span className="ml-2 text-xs text-[#8b949e]">{IMPACT_STATUS[item.synthesis_state]}</span>
              </h3>
              <p className="mt-2 text-xs text-[#9aadd5]">
                {METRICS[item.target_metric] ?? item.target_metric}：{item.target_direction ? DIRECTIONS[item.target_direction] : '未形成方向'}
              </p>
              <p className="mt-2 text-sm leading-relaxed text-[#aab1bb]">{item.reason}</p>
              <p className="mt-2 text-xs text-[#8b949e]">主导逻辑：{item.dominant_logic}</p>
              {item.information_gaps.map((gap, index) => <p key={index} className="mt-2 text-xs text-[#8b949e]">信息缺口：{gap}</p>)}
              {item.invalidations.map((condition, index) => <p key={index} className="mt-2 text-xs text-[#8b949e]">失效条件：{condition}</p>)}
              <div className="mt-3 flex flex-wrap gap-3 text-xs text-[#9aadd5]">
                <button type="button" onClick={() => onSelectAsset(item.asset_scope)}>查看资产影响及证据</button>
                {factors.filter(f => item.application_ids.includes(f.application_id)).map(f => (
                  <button type="button" key={f.application_id} onClick={() => onSelectFactor(f.factor_ref)}>{f.name}</button>
                ))}
              </div>
            </article>
          ))}
        </div>
        {current.cross_asset_notes.map((note, index) => (
          <p key={index} className="mt-3 text-sm leading-relaxed text-[#aab1bb]">{note.note}</p>
        ))}
      </>}
    </section>
  )
}
