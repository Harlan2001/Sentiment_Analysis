import type { NewsFactorAnalysis, NewsResearchFactor } from '@/types'

const ASSETS: Record<string, string> = {
  cgb: '中国国债', credit: '信用债', futures: '国债期货', ust: '美债',
}
const STATUS: Record<NewsFactorAnalysis['status'], string> = {
  not_started: '等待资产分析后处理', draft: '等待入队', queued: '排队中',
  analyzing: '正在提取、审核因子', completed: '处理完成', failed: '因子处理失败',
  skipped: '本轮无需提取因子', outdated: '资产影响已更新，等待新一轮因子处理',
}

export default function NewsResearchFactors({ items = [], analysis, onSelect }: {
  items?: NewsResearchFactor[]
  analysis?: NewsFactorAnalysis
  onSelect: (factorRef: string) => void
}) {
  if (!analysis && !items.length) return null
  return (
    <section className="news-rail-block" aria-label="多资产因子关联">
      <div className="news-rail-head flex-wrap">
        <h2>多资产因子关联</h2>
        {analysis && <span role="status" className="news-rail-hint">{STATUS[analysis.status]}</span>}
      </div>
      <p className="mt-2 news-rail-hint">仅展示当前资产影响下，独立审核与程序校验均通过的关联。</p>
      {analysis?.reason && <p className="mt-2 news-rail-hint">{analysis.reason}</p>}
      {analysis?.status === 'completed' && !items.length && (
        <p className="mt-3 text-sm text-[color:var(--text-muted)]">本轮没有通过审核的因子关联。</p>
      )}
      <div className="mt-3 grid gap-2">
        {items.map(item => (
          <button type="button" key={`${item.factor_ref}:${item.impact_id}:${item.application_id}`}
            onClick={() => onSelect(item.factor_ref)}
            className="news-factor-card is-clickable text-left">
            <span className="text-sm text-[color:var(--text-primary)]">{item.name}</span>
            <span className="ml-2 news-rail-hint">
              {ASSETS[item.asset_scope]} · {item.instrument_id} · {item.target_metric} · {item.horizon}
            </span>
            {item.driver && <p className="mt-2 news-rail-hint">{item.driver}</p>}
          </button>
        ))}
      </div>
    </section>
  )
}
