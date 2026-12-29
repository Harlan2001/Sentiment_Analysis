import type { NewsFactorAnalysis, NewsResearchFactor } from '@/types'

const ASSETS: Record<string, string> = {
  cgb: '中国国债', credit: '信用债', futures: '国债期货', ust: '美债',
}
const METRICS: Record<string, string> = {
  yield: '收益率', credit_spread: '信用利差', futures_price: '期货价格',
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
      <div className="news-rail-head">
        <h2>多资产因子关联</h2>
        {analysis && <span role="status" className="news-rail-tag">{STATUS[analysis.status]}</span>}
      </div>
      {analysis?.reason && <p className="news-synth-note">{analysis.reason}</p>}
      {analysis?.status === 'completed' && !items.length && (
        <p className="news-rail-empty">暂无关联因子</p>
      )}
      {items.length > 0 && (
        <div className="news-factor-list">
          {items.map((item) => (
            <button
              type="button"
              key={`${item.factor_ref}:${item.impact_id}:${item.application_id}`}
              onClick={() => onSelect(item.factor_ref)}
              className="news-factor-card is-clickable news-rfactor-btn"
            >
              <div className="news-factor-card-head">
                <strong>{item.name}</strong>
                <span className="news-factor-cat">
                  {ASSETS[item.asset_scope]} · {item.instrument_id} · {METRICS[item.target_metric] ?? item.target_metric} · {item.horizon}
                </span>
              </div>
              {item.driver && <p className="news-factor-driver">{item.driver}</p>}
            </button>
          ))}
        </div>
      )}
    </section>
  )
}
