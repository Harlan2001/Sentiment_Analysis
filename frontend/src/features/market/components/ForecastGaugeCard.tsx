import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { ForecastDiagnosisResponse, ForecastPrediction, ForecastReport, FullForecastReport } from '@/types'

interface ForecastGaugeCardProps {
  reports?: ForecastReport[]
  diagnosis?: ForecastDiagnosisResponse
  onOpenFullReport?: () => void
}

type HorizonKey = 'day' | 'week' | 'month'
type ZhHorizonKey = '日' | '周' | '月'

const EN_TO_ZH: Record<HorizonKey, ZhHorizonKey> = { day: '日', week: '周', month: '月' }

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

function normalizeDirection(raw: string | undefined): { label: string; tone: 'up' | 'down' | 'flat'; angle: number } {
  const text = (raw || '').toLowerCase()
  if (
    text.includes('看涨') ||
    text.includes('利多') ||
    text.includes('下行') ||
    text.includes('bull') ||
    text.includes('down')
  ) {
    return { label: '债市偏多', tone: 'down', angle: 52 }
  }
  if (
    text.includes('看跌') ||
    text.includes('利空') ||
    text.includes('上行') ||
    text.includes('bear') ||
    text.includes('up')
  ) {
    return { label: '债市偏空', tone: 'up', angle: -52 }
  }
  return { label: '震荡观望', tone: 'flat', angle: 0 }
}

function resolveZhPrediction(
  full: FullForecastReport | null,
  legacyRow: ForecastReport | undefined,
  zhKey: ZhHorizonKey
): ForecastPrediction | null {
  if (full?.预测结果?.[zhKey]) return full.预测结果[zhKey] ?? null
  if (legacyRow?.prediction && typeof legacyRow.prediction === 'object') {
    const p = legacyRow.prediction as unknown as ForecastPrediction
    if (finiteNum(p.上涨概率) !== null || finiteNum(p.下跌概率) !== null) return p
  }
  return null
}

export function ForecastGaugeCard({ reports, diagnosis, onOpenFullReport }: ForecastGaugeCardProps) {
  const [horizon, setHorizon] = useState<HorizonKey>('week')

  if (!reports || reports.length === 0) return null

  const fullCandidates = reports.filter((r) => r.forecast_type === 'full_report')
  const fullRow = fullCandidates.length
    ? fullCandidates.reduce((latest, cur) => (new Date(cur.created_at) > new Date(latest.created_at) ? cur : latest))
    : undefined
  const full = fullRow ? parseFullReport(fullRow.prediction) : null

  const hasHorizon = (k: HorizonKey): boolean => {
    const zh = EN_TO_ZH[k]
    if (full?.预测结果?.[zh]) return true
    return reports.some((r) => r.forecast_type === k)
  }

  const activeHorizon: HorizonKey = hasHorizon(horizon)
    ? horizon
    : hasHorizon('week')
      ? 'week'
      : hasHorizon('day')
        ? 'day'
        : hasHorizon('month')
          ? 'month'
          : horizon

  const activeZh = EN_TO_ZH[activeHorizon]
  const legacyRow =
    reports.find((r) => r.forecast_type === activeHorizon) ??
    reports.find((r) => r.forecast_type === 'week') ??
    reports.find((r) => r.forecast_type === 'day') ??
    reports[0]
  const sourceRow = fullRow ?? legacyRow
  if (!sourceRow) return null

  const zhPred = resolveZhPrediction(full, legacyRow, activeZh)

  let dir: { label: string; tone: 'up' | 'down' | 'flat'; angle: number }
  let confidencePct: number | null = null
  let probDetail = ''
  let bpText = ''
  let summaryText = ''

  if (zhPred) {
    const up = finiteNum(zhPred.上涨概率)
    const down = finiteNum(zhPred.下跌概率)
    const upNorm = up !== null ? (up > 1 ? up / 100 : up) : null
    const downNorm = down !== null ? (down > 1 ? down / 100 : down) : null
    const isYieldUp = (upNorm ?? 0) >= (downNorm ?? 0)
    const leadProb = Math.max(upNorm ?? 0.5, downNorm ?? 0.5)
    // 收益率上行=债市偏空(左偏负角), 收益率下行=债市偏多(右偏正角)
    const magnitude = Math.min(62, Math.max(18, Math.round((leadProb - 0.5) * 2 * 62)))
    dir = isYieldUp
      ? { label: '收益率上行', tone: 'up', angle: -magnitude }
      : { label: '收益率下行', tone: 'down', angle: magnitude }
    if (upNorm !== null && downNorm !== null) {
      probDetail = `上行 ${Math.round(upNorm * 100)}% / 下行 ${Math.round(downNorm * 100)}%`
    }
    const bp = finiteNum(isYieldUp ? zhPred.上涨基点 : zhPred.下跌基点)
    if (bp !== null) {
      bpText = `${bp > 0 ? '+' : ''}${bp.toFixed(1)}bp`
    }
    const conf = finiteNum(zhPred.置信度)
    confidencePct = conf !== null ? (conf <= 1 ? Math.round(conf * 100) : Math.round(conf)) : null
    summaryText = zhPred.分析理由 || full?.报告摘要 || ''
  } else {
    const pred = (legacyRow?.prediction ?? {}) as unknown as Record<string, unknown>
    const directionRaw =
      (typeof pred.direction === 'string' && pred.direction) ||
      (typeof pred.trend === 'string' && pred.trend) ||
      (typeof pred.overall_direction === 'string' && pred.overall_direction) ||
      ''
    const confidenceRaw =
      typeof pred.confidence === 'number'
        ? pred.confidence
        : typeof pred.confidence_score === 'number'
          ? pred.confidence_score
          : null
    confidencePct =
      confidenceRaw !== null ? (confidenceRaw <= 1 ? Math.round(confidenceRaw * 100) : Math.round(confidenceRaw)) : null
    summaryText =
      (typeof pred.summary === 'string' && pred.summary) ||
      (typeof pred.rationale === 'string' && pred.rationale) ||
      (typeof pred.core_logic === 'string' && pred.core_logic) ||
      ''
    dir = normalizeDirection(directionRaw)
  }

  const diagRow =
    diagnosis?.horizons?.find((h) => h.horizon === activeZh || h.horizon === activeHorizon) ?? diagnosis?.horizons?.[0]

  return (
    <section className="tv-gauge-card" aria-label="10Y 国债预测仪表盘">
      <header className="tv-gauge-head">
        <span>10Y 预测信号</span>
        <div className="tv-gauge-horizons" role="group" aria-label="预测周期">
          {(
            [
              ['day', '日'],
              ['week', '周'],
              ['month', '月'],
            ] as const
          ).map(([k, label]) => (
            <button
              key={k}
              type="button"
              className={activeHorizon === k ? 'active' : ''}
              onClick={() => setHorizon(k)}
              disabled={!hasHorizon(k)}
            >
              {label}
            </button>
          ))}
        </div>
        {onOpenFullReport ? (
          <button type="button" className="tv-clear-link" onClick={onOpenFullReport}>
            情景报告
          </button>
        ) : (
          <Link to="/forecast">对账 ↗</Link>
        )}
      </header>
      <div className="tv-gauge-body">
        <svg viewBox="0 0 140 76" className="tv-gauge-svg" aria-hidden="true">
          <path
            d="M 16 68 A 54 54 0 0 1 52 17"
            fill="none"
            stroke="var(--sem-up)"
            strokeWidth="6"
            strokeLinecap="round"
            opacity="0.72"
          />
          <path
            d="M 56 16 A 54 54 0 0 1 84 16"
            fill="none"
            stroke="var(--border-strong)"
            strokeWidth="6"
            strokeLinecap="round"
            opacity="0.85"
          />
          <path
            d="M 88 17 A 54 54 0 0 1 124 68"
            fill="none"
            stroke="var(--sem-down)"
            strokeWidth="6"
            strokeLinecap="round"
            opacity="0.8"
          />
          <g transform={`translate(70, 68) rotate(${dir.angle})`}>
            <line x1="0" y1="0" x2="0" y2="-42" stroke="var(--text-primary)" strokeWidth="2.2" strokeLinecap="round" />
            <circle cx="0" cy="0" r="4" fill="var(--text-primary)" />
          </g>
        </svg>
        <div className="tv-gauge-labels">
          <span>上行(偏空)</span>
          <strong className={`is-${dir.tone}`}>{dir.label}</strong>
          <span>下行(偏多)</span>
        </div>
        {(probDetail || bpText) && (
          <div className="tv-gauge-meta">
            {probDetail && <span>{probDetail}</span>}
            {bpText && <strong>{bpText}</strong>}
          </div>
        )}
        <div className="tv-gauge-meta">
          <span>{sourceRow.trade_date}</span>
          {confidencePct !== null && <span>置信度 {confidencePct}%</span>}
        </div>
        {diagRow && diagRow.hit_rate != null && (
          <div className="tv-gauge-diag">
            <span>
              历史胜率 <b>{(diagRow.hit_rate * 100).toFixed(1)}%</b>
            </span>
            {diagRow.majority_base != null && <span>基准 {(diagRow.majority_base * 100).toFixed(1)}%</span>}
            <span>样本 {diagRow.sample_size}</span>
          </div>
        )}
        {summaryText && <p className="tv-gauge-summary">{summaryText}</p>}
      </div>
    </section>
  )
}
