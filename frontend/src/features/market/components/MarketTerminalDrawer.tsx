import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { fetchForecastHistory, fetchForecastReport } from '@/api/market'
import { fetchPolicyDocument } from '@/api/policyDocuments'
import { getDailyNewsSummary } from '@/api/newsSummary'
import { getResearchCard } from '@/api/chat'
import { getStrategyConversation } from '@/api/strategy'
import {
  anomalousMetrics,
  cleanStrategySummary,
  displayMetricLabel,
  metricTone,
  metricsFromVersion,
  type BacktestMetric,
} from '@/features/workflow/components/strategy/resultMetrics'
import { Skeleton } from '@/components/ui'
import ForecastCalendar from './ForecastCalendar'
import type { ForecastHistoryItem, ForecastPrediction, ForecastReport, FullForecastReport, ScenarioItem } from '@/types'

export type TerminalDrawerTarget =
  | { type: 'policy'; id: number }
  | { type: 'summary'; id: number }
  | { type: 'card'; id: string }
  | { type: 'forecast'; reports?: ForecastReport[]; initialDate?: string | null; openCalendar?: boolean }
  | { type: 'strategy'; id: number }
  | null

type ForecastHorizonKey = '日' | '周' | '月'

const FORECAST_HORIZONS: Array<{ key: ForecastHorizonKey; label: string; desc: string }> = [
  { key: '日', label: 'T+1 日度', desc: '1个交易日' },
  { key: '周', label: 'T+5 周度', desc: '5个交易日' },
  { key: '月', label: 'T+20 月度', desc: '20个交易日' },
]

function parseFullReport(value: unknown): FullForecastReport | null {
  try {
    const parsed = typeof value === 'string' ? JSON.parse(value) : value
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? (parsed as FullForecastReport) : null
  } catch {
    return null
  }
}

function finiteNum(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function isPredUp(prediction: ForecastPrediction): boolean {
  return (finiteNum(prediction.上涨概率) ?? 0) >= (finiteNum(prediction.下跌概率) ?? 0)
}

function predPrimaryBp(prediction: ForecastPrediction): number | null {
  return finiteNum(isPredUp(prediction) ? prediction.上涨基点 : prediction.下跌基点)
}

function formatProbPct(value: number | null): string {
  if (value === null) return '—'
  return `${Math.round(value <= 1 ? value * 100 : value)}%`
}

function findPrevReport(history: ForecastHistoryItem[] | undefined, currentDate: string): FullForecastReport | null {
  if (!currentDate) return null
  const prev = (history ?? [])
    .filter((item) => item.date < currentDate && item.reports?.full_report)
    .sort((a, b) => b.date.localeCompare(a.date))[0]
  return prev ? parseFullReport(prev.reports.full_report) : null
}

export function TerminalDocDrawer({
  target,
  onClose,
  onOpenNews,
}: {
  target: TerminalDrawerTarget
  onClose: () => void
  onOpenNews: (newsId: number) => void
}) {
  const [forecastDate, setForecastDate] = useState<string | null>(null)
  const [forecastCalOpen, setForecastCalOpen] = useState(false)
  const [forecastHorizon, setForecastHorizon] = useState<ForecastHorizonKey>('周')
  const [strategyVersionId, setStrategyVersionId] = useState<number | null>(null)
  const [copiedStrategyCode, setCopiedStrategyCode] = useState(false)

  useEffect(() => {
    if (target?.type === 'forecast') {
      setForecastDate(target.initialDate ?? null)
      setForecastCalOpen(Boolean(target.openCalendar))
    }
    if (target?.type === 'strategy') {
      setStrategyVersionId(null)
      setCopiedStrategyCode(false)
    }
  }, [target])

  useEffect(() => {
    if (!target) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [target, onClose])

  const forecastReportQ = useQuery({
    queryKey: ['market-drawer', 'forecast-report', forecastDate ?? 'latest'],
    queryFn: () => fetchForecastReport(forecastDate ?? undefined),
    enabled: target?.type === 'forecast',
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const forecastHistoryQ = useQuery({
    queryKey: ['market-drawer', 'forecast-history', 60],
    queryFn: () => fetchForecastHistory(60),
    enabled: target?.type === 'forecast',
    staleTime: 10 * 60 * 1000,
    retry: false,
  })

  const policyQ = useQuery({
    queryKey: ['market-drawer', 'policy', target?.type === 'policy' ? target.id : 0],
    queryFn: () => fetchPolicyDocument((target as { type: 'policy'; id: number }).id),
    enabled: target?.type === 'policy',
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const summaryQ = useQuery({
    queryKey: ['market-drawer', 'summary', target?.type === 'summary' ? target.id : 0],
    queryFn: () => getDailyNewsSummary((target as { type: 'summary'; id: number }).id),
    enabled: target?.type === 'summary',
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const cardQ = useQuery({
    queryKey: ['market-drawer', 'card', target?.type === 'card' ? target.id : ''],
    queryFn: () => getResearchCard((target as { type: 'card'; id: string }).id),
    enabled: target?.type === 'card',
    staleTime: 2 * 60 * 1000,
    retry: false,
  })
  const strategyQ = useQuery({
    queryKey: ['market-drawer', 'strategy', target?.type === 'strategy' ? target.id : 0],
    queryFn: () => getStrategyConversation((target as { type: 'strategy'; id: number }).id),
    enabled: target?.type === 'strategy',
    staleTime: 2 * 60 * 1000,
    retry: false,
  })

  const forecastActiveReports = useMemo(() => {
    if (target?.type !== 'forecast') return []
    if (forecastReportQ.data?.reports?.length) return forecastReportQ.data.reports
    if (!forecastDate && target.reports?.length) return target.reports
    return []
  }, [target, forecastReportQ.data, forecastDate])

  if (!target) return null

  const fullPageUrl =
    target.type === 'policy'
      ? `/computer/policy/${target.id}`
      : target.type === 'summary'
        ? `/computer/news/${target.id}`
        : target.type === 'card'
          ? `/file-library?cardId=${target.id}`
          : target.type === 'forecast'
            ? forecastDate
              ? `/forecast?date=${encodeURIComponent(forecastDate)}`
              : '/forecast'
            : `/strategy/prompt?id=${target.id}`

  const drawerKindLabel =
    target.type === 'policy'
      ? '政策文件解读'
      : target.type === 'summary'
        ? '每日新闻总结'
        : target.type === 'card'
          ? '已保存研究卡'
          : target.type === 'forecast'
            ? '10Y 国债完整情景预测报告'
            : 'AI 策略详情'

  return (
    <div className="tv-doc-drawer-backdrop" onClick={onClose}>
      <aside className="tv-doc-drawer" role="dialog" aria-label={drawerKindLabel} onClick={(e) => e.stopPropagation()}>
        <header className="tv-doc-drawer-head">
          <span>{drawerKindLabel}</span>
          <div className="tv-doc-drawer-actions">
            <Link to={fullPageUrl}>打开完整页 ↗</Link>
            <button type="button" onClick={onClose} aria-label="关闭抽屉">
              ×
            </button>
          </div>
        </header>

        <div className="tv-doc-drawer-body">
          {target.type === 'policy' &&
            (policyQ.isLoading ? (
              <Skeleton height="240px" variant="rectangular" />
            ) : !policyQ.data ? (
              <div className="tv-empty-state">政策文件加载失败</div>
            ) : (
              <article className="tv-doc-article">
                <h3>{policyQ.data.title}</h3>
                <div className="tv-doc-meta">
                  <span>{policyQ.data.issuer || '政策发文'}</span>
                  {policyQ.data.publish_date && <span>{policyQ.data.publish_date}</span>}
                  {policyQ.data.analysis?.impact_direction && (
                    <em
                      className={`tone-${policyQ.data.analysis.impact_direction === 'bullish' ? 'up' : policyQ.data.analysis.impact_direction === 'bearish' ? 'down' : 'flat'}`}
                    >
                      {policyQ.data.analysis.impact_direction === 'bullish'
                        ? '债市利多'
                        : policyQ.data.analysis.impact_direction === 'bearish'
                          ? '债市利空'
                          : '中性'}
                    </em>
                  )}
                </div>
                {policyQ.data.analysis?.summary && (
                  <section className="tv-doc-section">
                    <h4>AI 核心解读</h4>
                    <p>{policyQ.data.analysis.summary}</p>
                  </section>
                )}
                {policyQ.data.analysis?.impact_reason && (
                  <section className="tv-doc-section">
                    <h4>债市影响逻辑</h4>
                    <p>{policyQ.data.analysis.impact_reason}</p>
                  </section>
                )}
                {(policyQ.data.analysis?.key_points ?? []).length > 0 && (
                  <section className="tv-doc-section">
                    <h4>关键要点</h4>
                    <ul>
                      {policyQ.data.analysis!.key_points!.map((pt, idx) => (
                        <li key={idx}>{pt}</li>
                      ))}
                    </ul>
                  </section>
                )}
                {policyQ.data.text_preview && (
                  <section className="tv-doc-section">
                    <h4>原文节选</h4>
                    <pre className="tv-doc-pre">{policyQ.data.text_preview}</pre>
                  </section>
                )}
              </article>
            ))}

          {target.type === 'summary' &&
            (summaryQ.isLoading ? (
              <Skeleton height="240px" variant="rectangular" />
            ) : !summaryQ.data ? (
              <div className="tv-empty-state">新闻总结加载失败</div>
            ) : (
              <article className="tv-doc-article">
                <h3>
                  {summaryQ.data.start_date === summaryQ.data.end_date
                    ? `${summaryQ.data.start_date} 债市日报`
                    : `${summaryQ.data.start_date} ~ ${summaryQ.data.end_date} 新闻总结`}
                </h3>
                <div className="tv-doc-meta">
                  <span>覆盖 {summaryQ.data.news_count} 条资讯</span>
                  {summaryQ.data.focus && <span>主题：{summaryQ.data.focus}</span>}
                </div>
                {summaryQ.data.summary ? (
                  <section className="tv-doc-section">
                    <pre className="tv-doc-pre">{summaryQ.data.summary}</pre>
                  </section>
                ) : (
                  <div className="tv-empty-state">暂无总结正文</div>
                )}
                {(summaryQ.data.references_json ?? []).length > 0 && (
                  <section className="tv-doc-section">
                    <h4>关联原文（点击查看）</h4>
                    <ul className="tv-doc-ref-list">
                      {summaryQ.data.references_json!.slice(0, 12).map((ref) => (
                        <li key={ref.news_id}>
                          <button
                            type="button"
                            onClick={() => {
                              onClose()
                              onOpenNews(ref.news_id)
                            }}
                          >
                            <strong>{ref.title}</strong>
                            <small>
                              {ref.source} · {(ref.publish_time || '').slice(5, 16)}
                            </small>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
              </article>
            ))}

          {target.type === 'card' &&
            (cardQ.isLoading ? (
              <Skeleton height="240px" variant="rectangular" />
            ) : !cardQ.data ? (
              <div className="tv-empty-state">研究卡加载失败</div>
            ) : (
              <article className="tv-doc-article">
                <h3>{cardQ.data.title}</h3>
                <div className="tv-doc-meta">
                  <span>{cardQ.data.asset_label || '债市研究'}</span>
                  {cardQ.data.date_range && <span>区间：{cardQ.data.date_range}</span>}
                  <span>{(cardQ.data.created_at || '').slice(0, 16)}</span>
                </div>
                <section className="tv-doc-section">
                  <pre className="tv-doc-pre">{cardQ.data.conclusion_markdown}</pre>
                </section>
                {(cardQ.data.citations ?? []).length > 0 && (
                  <section className="tv-doc-section">
                    <h4>引用来源 ({cardQ.data.citations.length})</h4>
                    <ul>
                      {cardQ.data.citations.map((c, idx) => (
                        <li key={idx}>
                          {c.url || c.source_url ? (
                            <a href={c.url || c.source_url || '#'} target="_blank" rel="noreferrer">
                              {c.title}
                            </a>
                          ) : (
                            c.title
                          )}
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
              </article>
            ))}

          {target.type === 'forecast' &&
            (() => {
              const fullCandidates = forecastActiveReports.filter((r) => r.forecast_type === 'full_report')
              const list = fullCandidates.length ? fullCandidates : forecastActiveReports
              const fullRow = list.length
                ? list.reduce((latest, cur) => (new Date(cur.created_at) > new Date(latest.created_at) ? cur : latest))
                : undefined
              const full = parseFullReport(fullRow?.prediction)
              const reportDate = fullRow?.trade_date || forecastDate || ''
              const availableHorizons = FORECAST_HORIZONS.filter((h) => full?.预测结果?.[h.key])
              const activeKey = full?.预测结果?.[forecastHorizon]
                ? forecastHorizon
                : (availableHorizons[0]?.key ?? '日')
              const activePred = full?.预测结果?.[activeKey]
              const prevFull = findPrevReport(forecastHistoryQ.data?.history, reportDate)
              const prevPred = prevFull?.预测结果?.[activeKey]

              let comparisonText = '暂无上期对照'
              if (activePred && prevPred) {
                const sameDir = isPredUp(activePred) === isPredUp(prevPred)
                const curBp = predPrimaryBp(activePred)
                const oldBp = predPrimaryBp(prevPred)
                const bpDelta = curBp !== null && oldBp !== null ? curBp - oldBp : null
                comparisonText = `${
                  sameDir
                    ? '方向不变'
                    : `${isPredUp(prevPred) ? '上行' : '下行'} → ${isPredUp(activePred) ? '上行' : '下行'}`
                }${bpDelta !== null ? ` · 主方向BP较上期 ${bpDelta > 0 ? '+' : ''}${bpDelta.toFixed(1)}bp` : ''}`
              }

              const scenarios = full?.情景分析
              const drivers = (full?.核心驱动 ?? []).filter(
                (d) => !d.适用周期?.length || d.适用周期.includes(activeKey)
              )
              const analysisSections = full
                ? [
                    ['市场概览', full.市场概览],
                    ['技术分析', full.技术分析],
                    ['因子分析', full.因子分析],
                    ['策略建议', full.策略建议],
                  ].filter((s): s is [string, string] => Boolean(s[1]))
                : []

              return (
                <article className="tv-doc-article">
                  <div className="tv-drawer-forecast-bar">
                    <div className="tv-drawer-forecast-bar-left">
                      <button
                        type="button"
                        className={'tv-inline-action-btn' + (forecastCalOpen ? ' active' : '')}
                        onClick={() => setForecastCalOpen((v) => !v)}
                      >
                        {forecastCalOpen ? '收起历史日历' : '历史预测日历'}
                      </button>
                      {forecastDate && (
                        <button type="button" className="tv-inline-action-btn" onClick={() => setForecastDate(null)}>
                          返回最新
                        </button>
                      )}
                    </div>
                    <span className="tv-drawer-date-tag">{reportDate ? `报告日 ${reportDate}` : '最新报告'}</span>
                  </div>

                  {forecastCalOpen && (
                    <div className="tv-drawer-calendar-wrap">
                      <ForecastCalendar
                        history={forecastHistoryQ.data?.history}
                        selectedDate={reportDate || null}
                        onSelect={(date) => {
                          setForecastDate(date)
                          setForecastCalOpen(false)
                        }}
                      />
                    </div>
                  )}

                  {forecastReportQ.isLoading && !full ? (
                    <Skeleton height="240px" variant="rectangular" />
                  ) : !full || !fullRow ? (
                    <div className="tv-empty-state">
                      {forecastDate ? `${forecastDate} 暂无完整预测报告` : '暂无完整预测报告'}
                    </div>
                  ) : (
                    <>
                      <h3>10Y 国债收益率预测 · 完整报告</h3>
                      <div className="tv-doc-meta">
                        <span>交易日：{fullRow.trade_date || '最新'}</span>
                        {fullRow.model_name && <span>模型：{fullRow.model_name}</span>}
                        {fullRow.prompt_version && <span>Prompt：{fullRow.prompt_version}</span>}
                        {full.数据状态?.新闻截至 && <span>新闻截至：{full.数据状态.新闻截至}</span>}
                        {full.数据状态?.收益率截至 && <span>收益率截至：{full.数据状态.收益率截至}</span>}
                      </div>

                      {availableHorizons.length > 0 && (
                        <div className="tv-drawer-horizon-grid" role="group" aria-label="T+1/T+5/T+20 三周期方向纵览">
                          {availableHorizons.map((h) => {
                            const p = full.预测结果?.[h.key]
                            if (!p) return null
                            const pUp = finiteNum(p.上涨概率)
                            const pDown = finiteNum(p.下跌概率)
                            const pBp = predPrimaryBp(p)
                            const pConf = finiteNum(p.置信度)
                            const pDirUp = isPredUp(p)
                            const isCurrent = activeKey === h.key
                            return (
                              <button
                                key={h.key}
                                type="button"
                                aria-pressed={isCurrent}
                                className={'tv-drawer-horizon-card' + (isCurrent ? ' active' : '')}
                                onClick={() => setForecastHorizon(h.key)}
                              >
                                <div className="tv-drawer-hc-head">
                                  <b>{h.label}</b>
                                  <small>{h.desc}</small>
                                </div>
                                <strong className={pDirUp ? 'tone-up' : 'tone-down'}>
                                  {pDirUp ? '收益率上行' : '收益率下行'}
                                </strong>
                                <div className="tv-drawer-hc-probs">
                                  <span>上 {formatProbPct(pUp)}</span>
                                  <span>下 {formatProbPct(pDown)}</span>
                                </div>
                                <div className="tv-drawer-hc-foot">
                                  <em>{pBp !== null ? `${pBp > 0 ? '+' : ''}${pBp.toFixed(1)}bp` : '—'}</em>
                                  <small>置信 {pConf !== null ? pConf.toFixed(2) : '—'}</small>
                                </div>
                              </button>
                            )
                          })}
                        </div>
                      )}

                      {activePred &&
                        (() => {
                          const up = finiteNum(activePred.上涨概率)
                          const down = finiteNum(activePred.下跌概率)
                          const conf = finiteNum(activePred.置信度)
                          const bp = predPrimaryBp(activePred)
                          const dirUp = isPredUp(activePred)
                          const upPct = up !== null ? Math.round(up <= 1 ? up * 100 : up) : 50
                          return (
                            <section className="tv-drawer-hero-card">
                              <div className="tv-drawer-hero-top">
                                <strong className={dirUp ? 'tone-up' : 'tone-down'}>
                                  收益率{dirUp ? '上行' : '下行'}为主
                                </strong>
                                <span>
                                  主方向 {bp !== null ? `${bp > 0 ? '+' : ''}${bp.toFixed(1)}bp` : '—'}
                                  {' · '}置信度 {conf !== null ? conf.toFixed(2) : '—'}
                                </span>
                              </div>
                              <div className="tv-drawer-prob-bar" aria-hidden="true">
                                <i className="is-up" style={{ width: `${Math.min(100, Math.max(0, upPct))}%` }} />
                                <i
                                  className="is-down"
                                  style={{ width: `${Math.min(100, Math.max(0, 100 - upPct))}%` }}
                                />
                              </div>
                              <div className="tv-drawer-prob-meta">
                                <span>
                                  上行 {formatProbPct(up)} / 下行 {formatProbPct(down)}
                                </span>
                                <em title="对比上一份历史预测报告">较上期：{comparisonText}</em>
                              </div>
                            </section>
                          )
                        })()}

                      {full.报告摘要 && (
                        <section className="tv-doc-section">
                          <h4>报告摘要</h4>
                          <p>{full.报告摘要}</p>
                        </section>
                      )}

                      {(activePred?.假设条件?.length || activePred?.失效条件?.length || full.风险提示) && (
                        <section className="tv-doc-section">
                          <h4>成立条件与失效风险</h4>
                          {activePred?.假设条件?.length ? (
                            <div className="tv-cond-block">
                              <small>核心假设</small>
                              <ul>
                                {activePred.假设条件.filter(Boolean).map((item, idx) => (
                                  <li key={idx}>{item}</li>
                                ))}
                              </ul>
                            </div>
                          ) : null}
                          {activePred?.失效条件?.length ? (
                            <div className="tv-cond-block">
                              <small>观点失效条件</small>
                              <ul>
                                {activePred.失效条件.filter(Boolean).map((item, idx) => (
                                  <li key={idx}>{item}</li>
                                ))}
                              </ul>
                            </div>
                          ) : null}
                          {full.风险提示 && <p style={{ marginTop: 6 }}>{full.风险提示}</p>}
                        </section>
                      )}

                      {(drivers.length > 0 || activePred?.分析理由) && (
                        <section className="tv-doc-section">
                          <h4>
                            核心驱动与分析理由
                            {drivers.length > 0 ? ` (${drivers.length})` : ''}
                          </h4>
                          {drivers.length > 0 && (
                            <div className="tv-drawer-driver-list">
                              {drivers.map((d, idx) => {
                                const evidenceIds = Array.from(
                                  new Set((d.证据新闻ID ?? []).filter((id) => Number.isInteger(id) && id > 0))
                                )
                                return (
                                  <div key={idx} className="tv-drawer-driver-item">
                                    <div className="tv-drawer-driver-head">
                                      <b>{d.类型 || '市场驱动'}</b>
                                      <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                                        {!!d.适用周期?.length && (
                                          <small style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>
                                            {d.适用周期
                                              .map((k) =>
                                                k === '日' ? 'T+1' : k === '周' ? 'T+5' : k === '月' ? 'T+20' : k
                                              )
                                              .join(' / ')}
                                          </small>
                                        )}
                                        {d.方向 && (
                                          <em
                                            className={
                                              d.方向 === '上行'
                                                ? 'tone-up'
                                                : d.方向 === '下行'
                                                  ? 'tone-down'
                                                  : 'tone-flat'
                                            }
                                          >
                                            {d.方向 === '中性' ? '影响中性' : `收益率${d.方向}`}
                                          </em>
                                        )}
                                      </div>
                                    </div>
                                    <p>{d.理由 || '—'}</p>
                                    {evidenceIds.length > 0 && (
                                      <div className="tv-drawer-evidence-chips">
                                        {evidenceIds.map((nid) => (
                                          <button
                                            key={nid}
                                            type="button"
                                            onClick={() => {
                                              onClose()
                                              onOpenNews(nid)
                                            }}
                                          >
                                            证据 · 新闻 {nid} →
                                          </button>
                                        ))}
                                      </div>
                                    )}
                                  </div>
                                )
                              })}
                            </div>
                          )}
                          {activePred?.分析理由 && (
                            <div className="tv-cond-block" style={{ marginTop: drivers.length > 0 ? 8 : 0 }}>
                              <small>
                                {activeKey === '日' ? 'T+1' : activeKey === '周' ? 'T+5' : 'T+20'} 周期分析理由
                              </small>
                              <p style={{ margin: '2px 0 0' }}>{activePred.分析理由}</p>
                            </div>
                          )}
                        </section>
                      )}

                      {scenarios && (
                        <section className="tv-doc-section">
                          <h4>情景预案</h4>
                          <div className="tv-scenario-grid">
                            {(
                              [
                                ['基准', scenarios.基准],
                                ['牛市', scenarios.牛市],
                                ['熊市', scenarios.熊市],
                                ['黑天鹅', scenarios.黑天鹅],
                              ] as Array<[string, ScenarioItem | undefined]>
                            )
                              .filter((pair): pair is [string, ScenarioItem] => Boolean(pair[1]))
                              .map(([name, item]) => (
                                <div key={name} className="tv-scenario-card">
                                  <div className="tv-scenario-head">
                                    <strong>{name}</strong>
                                    <em>{formatProbPct(finiteNum(item.概率))}</em>
                                  </div>
                                  <p>{item.描述}</p>
                                  {item.触发条件 && <small>触发：{item.触发条件}</small>}
                                  {item.应对关注 && <small>应对：{item.应对关注}</small>}
                                </div>
                              ))}
                          </div>
                        </section>
                      )}

                      {analysisSections.length > 0 && (
                        <section className="tv-doc-section">
                          <h4>完整分析（按需展开）</h4>
                          <div className="tv-drawer-details-list">
                            {analysisSections.map(([title, text]) => (
                              <details key={title} className="tv-drawer-details">
                                <summary>{title}</summary>
                                <p>{text}</p>
                              </details>
                            ))}
                          </div>
                        </section>
                      )}
                    </>
                  )}
                </article>
              )
            })()}

          {target.type === 'strategy' &&
            (strategyQ.isLoading ? (
              <Skeleton height="240px" variant="rectangular" />
            ) : !strategyQ.data ? (
              <div className="tv-empty-state">策略详情加载失败</div>
            ) : (
              (() => {
                const { conversation, versions, messages } = strategyQ.data
                const lastVersion = versions[versions.length - 1] ?? null
                const activeVersion = versions.find((v) => v.id === strategyVersionId) ?? lastVersion
                const sourceMsg = activeVersion
                  ? messages.find((m) => m.id === activeVersion.source_message_id)
                  : undefined
                const validation = sourceMsg?.validation_json ?? null
                const latestAssistant = [...messages].reverse().find((m) => m.role === 'assistant' && m.content)

                const groups = metricsFromVersion(activeVersion)
                const allMetrics = [...groups.core, ...groups.quality, ...groups.risk, ...groups.other]
                const anomalies = anomalousMetrics(allMetrics)
                const coreByKey = new Map<string, BacktestMetric>()
                for (const m of groups.core) {
                  if (m.key) coreByKey.set(m.key, m)
                }

                const CORE_HERO = [
                  { key: 'total_orders', fallback: 'Total Orders' },
                  { key: 'compounding_annual_return', fallback: 'Compounding Annual Return' },
                  { key: 'drawdown', fallback: 'Drawdown' },
                  { key: 'win_rate', fallback: 'Win Rate' },
                  { key: 'net_profit', fallback: 'Net Profit' },
                ] as const

                const verdictText = !activeVersion
                  ? '待回测'
                  : validation
                    ? validation.verdict === 'passed'
                      ? '验收通过'
                      : validation.verdict === 'no_trade'
                        ? '无成交 · 不合格'
                        : validation.verdict === 'backtest_failed'
                          ? '回测失败'
                          : '回测异常'
                    : activeVersion.backtest_passed
                      ? '回测通过（未验收）'
                      : activeVersion.backtest_passed === false
                        ? '回测未通过'
                        : conversation.summary?.verdict_passed
                          ? '验收通过'
                          : conversation.summary?.turn_status || conversation.status

                const verdictTone =
                  validation?.verdict === 'passed' || conversation.summary?.verdict_passed
                    ? 'pass'
                    : validation?.verdict === 'no_trade'
                      ? 'warn'
                      : validation?.verdict === 'backtest_failed' ||
                          validation?.verdict === 'backtest_error' ||
                          activeVersion?.backtest_passed === false
                        ? 'fail'
                        : 'flat'

                const cleanedSummary = activeVersion?.description ? cleanStrategySummary(activeVersion.description) : ''

                const handleCopyCode = async () => {
                  if (!activeVersion?.code) return
                  try {
                    await navigator.clipboard.writeText(activeVersion.code)
                    setCopiedStrategyCode(true)
                    window.setTimeout(() => setCopiedStrategyCode(false), 1800)
                  } catch {
                    // fallback silent
                  }
                }

                return (
                  <article className="tv-doc-article">
                    <div className="tv-drawer-forecast-bar">
                      <div className="tv-drawer-forecast-bar-left">
                        <span className={`tv-st-badge is-${verdictTone}`}>{verdictText}</span>
                        {versions.length > 1 && (
                          <select
                            className="tv-tool-select"
                            aria-label="切换策略版本"
                            value={activeVersion?.id ?? ''}
                            onChange={(e) => {
                              setStrategyVersionId(Number(e.target.value))
                              setCopiedStrategyCode(false)
                            }}
                          >
                            {versions.map((v) => (
                              <option key={v.id} value={v.id}>
                                版本 v{v.local_version_no}
                                {v.id === lastVersion?.id ? '（最新）' : ''}
                              </option>
                            ))}
                          </select>
                        )}
                      </div>
                      <span className="tv-drawer-date-tag">
                        {conversation.summary?.instrument || conversation.instrument || '债市策略'}
                      </span>
                    </div>

                    <h3>{conversation.title || activeVersion?.name || 'AI 量化策略'}</h3>
                    <div className="tv-doc-meta">
                      {activeVersion && <span>版本：v{activeVersion.local_version_no}</span>}
                      {conversation.summary?.backtest_mode && <span>模式：{conversation.summary.backtest_mode}</span>}
                      {conversation.summary?.candle_interval && (
                        <span>周期：{conversation.summary.candle_interval}</span>
                      )}
                      {activeVersion?.created_at && <span>生成：{activeVersion.created_at.slice(0, 16)}</span>}
                    </div>

                    {/* 核心 5 项回测大字指标卡 */}
                    {activeVersion && (
                      <section className="tv-doc-section">
                        <h4>核心回测指标</h4>
                        <div className="tv-st-hero-grid">
                          {CORE_HERO.map(({ key, fallback }) => {
                            const m = coreByKey.get(key)
                            const tone = m?.anomaly ? 'anomaly' : m ? metricTone(m.label, m.value) : 'neutral'
                            return (
                              <div
                                key={key}
                                className={`tv-st-metric-card is-${tone}`}
                                title={m?.anomaly ? `${m.label}：${m.anomaly}` : m?.value}
                              >
                                <span>{displayMetricLabel(m?.label ?? fallback)}</span>
                                <strong>{m?.value || '—'}</strong>
                                {m?.anomaly && <em>⚠ 计算异常</em>}
                              </div>
                            )
                          })}
                        </div>
                      </section>
                    )}

                    {/* 计算异常警告 */}
                    {anomalies.length > 0 && (
                      <div className="tv-review-warn" role="alert">
                        ⚠ 检测到 {anomalies.length} 项计算异常指标：
                        {anomalies.map((m) => `${displayMetricLabel(m.label)}（${m.anomaly}）`).join('；')}
                      </div>
                    )}

                    {/* 收益质量 & 风险分层指标 */}
                    {groups.quality.length > 0 && (
                      <section className="tv-doc-section">
                        <h4>收益质量 ({groups.quality.length})</h4>
                        <div className="tv-st-tier-grid">
                          {groups.quality.map((m, idx) => (
                            <div
                              key={`${m.key ?? m.label}-${idx}`}
                              className={`tv-st-metric-card is-${m.anomaly ? 'anomaly' : metricTone(m.label, m.value)}`}
                            >
                              <span>{displayMetricLabel(m.label)}</span>
                              <strong>{m.value || '—'}</strong>
                            </div>
                          ))}
                        </div>
                      </section>
                    )}

                    {groups.risk.length > 0 && (
                      <section className="tv-doc-section">
                        <h4>风险与波动 ({groups.risk.length})</h4>
                        <div className="tv-st-tier-grid">
                          {groups.risk.map((m, idx) => (
                            <div
                              key={`${m.key ?? m.label}-${idx}`}
                              className={`tv-st-metric-card is-${m.anomaly ? 'anomaly' : metricTone(m.label, m.value)}`}
                            >
                              <span>{displayMetricLabel(m.label)}</span>
                              <strong>{m.value || '—'}</strong>
                            </div>
                          ))}
                        </div>
                      </section>
                    )}

                    {groups.other.length > 0 && (
                      <section className="tv-doc-section">
                        <details className="tv-drawer-details">
                          <summary>其他工程指标（{groups.other.length} 项）</summary>
                          <div className="tv-st-tier-grid" style={{ marginTop: 8 }}>
                            {groups.other.map((m, idx) => (
                              <div key={`${m.key ?? m.label}-${idx}`} className="tv-st-metric-card is-neutral">
                                <span>{displayMetricLabel(m.label)}</span>
                                <strong>{m.value || '—'}</strong>
                              </div>
                            ))}
                          </div>
                        </details>
                      </section>
                    )}

                    {cleanedSummary && (
                      <section className="tv-doc-section">
                        <h4>策略概要</h4>
                        <pre className="tv-doc-pre">{cleanedSummary}</pre>
                      </section>
                    )}

                    {activeVersion?.code && (
                      <section className="tv-doc-section">
                        <div className="tv-pf-box-head">
                          <h4 style={{ margin: 0 }}>Python 回测代码 · v{activeVersion.local_version_no}</h4>
                          <button type="button" className="tv-inline-action-btn" onClick={() => void handleCopyCode()}>
                            {copiedStrategyCode ? '已复制 ✓' : '一键复制代码'}
                          </button>
                        </div>
                        <pre className="tv-doc-pre tv-st-code-pre">{activeVersion.code}</pre>
                      </section>
                    )}

                    {(activeVersion?.backtest_summary || latestAssistant?.content) && (
                      <section className="tv-doc-section">
                        <div className="tv-drawer-details-list">
                          {activeVersion?.backtest_summary && (
                            <details className="tv-drawer-details">
                              <summary>原始回测日志</summary>
                              <pre className="tv-doc-pre" style={{ marginTop: 6 }}>
                                {activeVersion.backtest_summary}
                              </pre>
                            </details>
                          )}
                          {latestAssistant?.content && (
                            <details className="tv-drawer-details">
                              <summary>策略逻辑与对话复盘</summary>
                              <pre className="tv-doc-pre" style={{ marginTop: 6 }}>
                                {latestAssistant.content}
                              </pre>
                            </details>
                          )}
                        </div>
                      </section>
                    )}
                  </article>
                )
              })()
            ))}
        </div>
      </aside>
    </div>
  )
}
