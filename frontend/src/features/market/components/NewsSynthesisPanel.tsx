import { useEffect, useState } from 'react'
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

function stateTone(state: string): 'ok' | 'warn' | 'err' | 'muted' {
  if (state === 'impact_identified') return 'ok'
  if (state === 'analysis_failed' || state === 'conflicted') return 'err'
  if (state === 'insufficient_evidence') return 'warn'
  return 'muted'
}

function effectTone(effect?: string | null): 'pos' | 'neg' | 'neu' {
  if (effect === 'bullish') return 'pos'
  if (effect === 'bearish') return 'neg'
  return 'neu'
}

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
  const assessments = current?.assessments ?? []
  const identifiedCount = assessments.filter((item) => item.synthesis_state === 'impact_identified').length

  const [listExpanded, setListExpanded] = useState(false)
  const [expandedIds, setExpandedIds] = useState<Record<number, boolean>>({})

  useEffect(() => {
    setListExpanded(false)
    setExpandedIds({})
  }, [current?.event_id, current?.context_sha256])

  const allExpanded = assessments.length > 0 && assessments.every((item) => Boolean(expandedIds[item.impact_id]))

  const toggleItem = (impactId: number) => {
    setExpandedIds((prev) => ({ ...prev, [impactId]: !prev[impactId] }))
  }

  const toggleAll = () => {
    if (allExpanded) {
      setExpandedIds({})
    } else {
      const next: Record<number, boolean> = {}
      for (const item of assessments) next[item.impact_id] = true
      setExpandedIds(next)
    }
  }

  const coverageIssues = current ? current.coverage.filter((row) => row.status !== 'available') : []

  return (
    <section className="news-rail-block" aria-label="多资产综合研判">
      <div className="news-rail-head">
        <h2>多资产综合研判</h2>
        <span role="status" className="news-rail-tag">{STATUS[analysis?.status ?? 'not_started']}</span>
      </div>
      {analysis?.reason && <p className="news-synth-note">{analysis.reason}</p>}
      {current && (
        <>
          <div className="news-conclusion-box">
            <p>{current.overall_summary}</p>
          </div>
          {current.cross_asset_notes.map((note, index) => (
            <p key={index} className="news-synth-cross-note">{note.note}</p>
          ))}
          {coverageIssues.length > 0 && (
            <div className="news-synth-coverage">
              {coverageIssues.map((row) => (
                <span key={row.asset_scope} className="news-synth-cov-chip">
                  {ASSETS[row.asset_scope]}：{IMPACT_STATUS[row.status]}
                </span>
              ))}
            </div>
          )}
          {assessments.length > 0 && (
            <div className="news-synth-group">
              <button
                type="button"
                className={`news-synth-group-toggle${listExpanded ? ' is-open' : ''}`}
                aria-expanded={listExpanded}
                onClick={() => setListExpanded((prev) => !prev)}
              >
                <span className="news-synth-group-label">分资产研判 ({assessments.length})</span>
                {identifiedCount > 0 && (
                  <span className="news-synth-state is-ok">{identifiedCount} 项有影响</span>
                )}
                <span className="news-process-step-caret" aria-hidden="true">▸</span>
              </button>

              {listExpanded && (
                <div className="news-synth-group-body">
                  <div className="news-synth-subhead">
                    <span>点击单项查看明细</span>
                    <button type="button" className="news-inline-expand-btn" onClick={toggleAll}>
                      {allExpanded ? '全部收起 ▴' : '全部展开 ▾'}
                    </button>
                  </div>
                  <div className="news-synth-list">
                    {assessments.map((item) => {
                      const isOpen = Boolean(expandedIds[item.impact_id])
                      const linkedFactors = factors.filter((f) => item.application_ids.includes(f.application_id))
                      return (
                        <article key={item.impact_id} className={`news-synth-card${isOpen ? ' is-open' : ''}`}>
                          <details className="news-synth-details" open={isOpen}>
                            <summary
                              className="news-synth-summary"
                              onClick={(event) => {
                                event.preventDefault()
                                toggleItem(item.impact_id)
                              }}
                            >
                              <h3 className="news-synth-title">
                                {ASSETS[item.asset_scope]} · {item.instrument_id} · {item.horizon ?? '期限未明确'}
                              </h3>
                              <span className={`news-synth-state is-${stateTone(item.synthesis_state)}`}>
                                {IMPACT_STATUS[item.synthesis_state] ?? item.synthesis_state}
                              </span>
                              <span className="news-process-step-caret" aria-hidden="true">▸</span>
                            </summary>
                            <div className="news-synth-body">
                              <p className={`news-synth-metric is-${effectTone(item.market_effect)}`}>
                                {METRICS[item.target_metric] ?? item.target_metric}：
                                {item.target_direction ? DIRECTIONS[item.target_direction] : '未形成方向'}
                              </p>
                              <p className="news-synth-reason">{item.reason}</p>
                              <p className="news-synth-meta">主导逻辑：{item.dominant_logic}</p>
                              {item.information_gaps.map((gap, index) => (
                                <p key={index} className="news-synth-meta">信息缺口：{gap}</p>
                              ))}
                              {item.invalidations.map((condition, index) => (
                                <p key={index} className="news-synth-meta is-warn">失效条件：{condition}</p>
                              ))}
                              <div className="news-synth-actions">
                                <button
                                  type="button"
                                  className="news-synth-action-link"
                                  onClick={() => onSelectAsset(item.asset_scope)}
                                >
                                  查看资产影响及证据
                                </button>
                                {linkedFactors.map((f) => (
                                  <button
                                    type="button"
                                    key={f.application_id}
                                    className="news-synth-factor-btn"
                                    onClick={() => onSelectFactor(f.factor_ref)}
                                  >
                                    {f.name}
                                  </button>
                                ))}
                              </div>
                            </div>
                          </details>
                        </article>
                      )
                    })}
                  </div>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </section>
  )
}
