import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { fetchResearchFactorDetail, type ResearchFactorEvidence } from '@/api/market'
import { STRATEGY_GENERATION_ENABLED } from '@/config/routes'
import { Loading } from '@/components/ui'
import type { ResearchContext } from '../utils/researchContext'

const ASSETS: Record<string, string> = { cgb: '中国国债', credit: '信用债', futures: '国债期货', ust: '美债' }
const STATUS: Record<string, string> = {
  candidate: '候选', reviewing: '审核中', active: '正式', dormant: '休眠', watch: '观察', paused: '暂停',
  merged: '已合并', rejected: '已拒绝', retired: '已退休', eligible: '可用于研究', restricted: '受限',
  insufficient_evidence: '证据不足',
  exploratory: '探索性统计', formal_validation: '正式验证',
}

export default function ResearchFactorDetailPanel({ factorId, onClose, onNavigateContext }: {
  factorId: string
  onClose: () => void
  onNavigateContext: (pathname: string, context: ResearchContext) => void
}) {
  const [evidence, setEvidence] = useState<ResearchFactorEvidence | null>(null)
  const { data, isLoading, isError } = useQuery({
    queryKey: ['research-factor-detail', factorId],
    queryFn: () => fetchResearchFactorDetail(factorId),
  })

  if (isLoading) return <div className="factor-detail-overlay factor-detail-state"><Loading text="加载中…" /></div>
  if (isError || !data) return <div className="factor-detail-overlay factor-detail-state">因子数据暂不可用</div>

  if (evidence) return <div className="factor-detail-overlay"><div className="factor-detail-topbar"><button type="button" onClick={() => setEvidence(null)} className="factor-detail-back">← <span>返回因子详情</span></button></div><main className="factor-detail-page"><article className="factor-detail-card p-6"><div className="text-xs text-gray-500">{evidence.source_name || '研究证据'} · 版本 {evidence.source_version.slice(0, 12)} · 可获得于 {evidence.available_at}</div><h1 className="mt-3 text-xl font-semibold text-white">{evidence.title}</h1><blockquote className="mt-5 whitespace-pre-wrap border-l-2 border-[#536aa3] pl-4 text-sm leading-7 text-[#c5c8d0]">{evidence.excerpt}</blockquote>{evidence.source_url && <a href={evidence.source_url} target="_blank" rel="noreferrer" className="mt-5 inline-block text-sm text-[#9fb3e7]">打开原始来源 ↗</a>}</article></main></div>

  return <div className="factor-detail-overlay">
    <div className="factor-detail-topbar"><button type="button" onClick={onClose} className="factor-detail-back">← <span>返回因子</span></button></div>
    <main className="factor-detail-page">
      <header className="factor-detail-header">
        <div className="factor-detail-kickers"><span>{data.namespace === 'public' ? '公共核心因子' : '资产专属因子'}</span><span>{STATUS[data.status] || data.status}</span><span>版本 {data.version}</span></div>
        <h1>{data.standard_name}</h1><div className="factor-detail-code">{data.stable_key} · {data.namespace}</div>
        <p className="factor-detail-insight">{data.description || '该定义不绑定固定利好或利空，方向由具体资产、标的、目标指标和研究周期共同确定。'}</p>
      </header>

      <section className="factor-detail-metrics" aria-label="因子三维评价">
        <article><span>事件重要性</span><strong className="date">按事件独立评价</strong><small>不等于预测概率</small></article>
        <article><span>因子活跃度</span><strong>{new Set(data.events.map(item => item.event_id)).size}</strong><small>去重公共事件</small></article>
        <article><span>历史有效性</span><strong className="date">{data.historical_effectiveness.length ? '已有验证结果' : '证据不足'}</strong><small>不以活跃度补值</small></article>
        <article><span>资产应用</span><strong>{data.applications.length}</strong><small>独立资格组合</small></article>
        <article><span>直接冲突</span><strong>{data.direct_conflicts.length}</strong><small>仅统计四维可比方向</small></article>
      </section>

      <section className="factor-detail-card p-5">
        <header><div><h2>资产应用</h2><p>资产 × 标的 × 目标指标 × 研究周期分别管理，不继承固定方向</p></div></header>
        <div className="mt-4 grid gap-3 md:grid-cols-2">{data.applications.length ? data.applications.map(app => {
          const context = { asset: app.asset_scope, instrument: app.instrument_id, target_metric: app.target_metric, horizon: app.horizon, version: String(data.version) }
          return <article key={app.id} className="rounded-lg border border-[#292d35] bg-[#15171c] p-4"><div className="flex flex-wrap gap-2 text-xs"><span className="text-white">{ASSETS[app.asset_scope] || app.asset_scope}</span><span className="text-gray-500">{app.instrument_id}</span><span className="text-gray-500">{app.target_metric}</span><span className="text-gray-500">{app.horizon}</span></div><div className="mt-3 text-sm text-[#aeb4c0]">{STATUS[app.application_status] || app.application_status}</div>{app.limitations_json?.length > 0 && <p className="mt-2 text-xs leading-5 text-gray-500">限制：{app.limitations_json.join('；')}</p>}<div className="mt-3 flex flex-wrap gap-2"><button type="button" className="factor-filter-tab" onClick={() => onNavigateContext('/info', context)}>市场数据</button><button type="button" className="factor-filter-tab" onClick={() => onNavigateContext('/returns', context)}>市场表现</button><button type="button" className="factor-filter-tab" onClick={() => onNavigateContext('/backtest', context)}>事件研究</button><button type="button" className="factor-filter-tab" onClick={() => onNavigateContext('/portfolio', context)}>组合研究</button>{app.forecast_eligible && <button type="button" className="factor-filter-tab" onClick={() => onNavigateContext('/forecast', context)}>预测研究</button>}{app.strategy_eligible && STRATEGY_GENERATION_ENABLED && <button type="button" className="factor-filter-tab" onClick={() => onNavigateContext('/strategy', context)}>策略研究</button>}</div></article>
        }) : <div className="factor-detail-empty">尚无正式资产应用资格</div>}</div>
      </section>

      <section className="factor-detail-card p-5">
        <header><div><h2>历史有效性</h2><p>事件研究结果；与因子重要性、活跃度及策略回测相互独立</p></div></header>
        <div className="mt-4 grid gap-3 md:grid-cols-2">{data.historical_effectiveness.length ? data.historical_effectiveness.map(item => <article key={item.id} className="rounded-lg border border-[#292d35] bg-[#15171c] p-4">
          <div className="flex flex-wrap gap-2 text-xs"><span className="text-white">{ASSETS[item.asset_scope] || item.asset_scope}</span><span className="text-gray-500">{item.instrument_id}</span><span className="text-gray-500">{item.target_metric}</span><span className="text-gray-500">{item.horizon}</span></div>
          <div className="mt-3 grid grid-cols-3 gap-2 text-xs"><div><span className="block text-gray-600">有效样本</span><strong className="text-gray-200">{item.sample_count}</strong></div><div><span className="block text-gray-600">平均变化</span><strong className="text-gray-200">{item.avg_move ?? '—'}</strong></div><div><span className="block text-gray-600">方向命中</span><strong className="text-gray-200">{item.hit_rate == null ? '无有效信号' : `${(item.hit_rate * 100).toFixed(1)}%`}</strong></div></div>
          <p className="mt-3 text-xs text-gray-500">{STATUS[item.eligibility_state] || item.eligibility_state} · {item.calculation_version}</p>
          {item.metadata_json?.median_move != null && <p className="mt-1 text-xs text-gray-600">中位变化 {item.metadata_json.median_move} · 命中率分母 {item.metadata_json.hit_rate_denominator ?? 0}</p>}
          {item.metadata_json?.limitations?.length ? <p className="mt-2 text-xs leading-5 text-gray-600">限制：{item.metadata_json.limitations.join('；')}</p> : null}
        </article>) : <div className="factor-detail-empty">尚无合格历史统计；不会用活跃度、重要性或AI置信度补值</div>}</div>
      </section>

      <section className="factor-detail-bottom-grid">
        <article className="factor-detail-card factor-news-panel"><header><div><h2>关联事件与证据</h2><p>同一公共事件只计一次，资产影响独立展示</p></div></header><div className="factor-detail-news-scroll">{data.events.length ? data.events.map(event => <div key={event.id} className="factor-news-item"><div><time>{event.available_at}</time><span>{ASSETS[event.asset_scope] || event.asset_scope}</span></div><strong>{event.canonical_title}</strong><p>{event.instrument_id} · {event.target_metric} · {event.horizon} · {event.target_direction || '方向待定'}</p>{event.driver && <p>{event.driver}</p>}<div className="mt-2 flex flex-wrap gap-2">{event.evidence.map(item => <button type="button" key={item.id} onClick={() => setEvidence(item)} className="rounded border border-[#30343d] px-2 py-1 text-xs text-[#9fb3e7]">查看证据 E{item.id}</button>)}</div></div>) : <div className="factor-detail-empty">暂无关联事件</div>}</div></article>
        <article className="factor-detail-card p-5"><header><div><h2>跨资产传导</h2><p>关系型机制卡片，不将相关性升级为因果</p></div></header><div className="mt-4 grid gap-3">{data.transmissions.length ? data.transmissions.map(item => <div key={item.id} className="rounded-lg border border-[#292d35] bg-[#15171c] p-3"><div className="text-xs text-gray-500">{ASSETS[item.source_asset_scope] || item.source_asset_scope} · {item.source_metric} → {ASSETS[item.target_asset_scope] || item.target_asset_scope} · {item.target_metric}</div><p className="mt-2 text-sm leading-6 text-[#b5bac5]">{item.mechanism}</p><small className="text-gray-600">{item.horizon} · {item.validation_status}</small></div>) : <div className="factor-detail-empty">暂无已保存的传导关系</div>}</div></article>
      </section>
    </main>
  </div>
}
