import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { ForecastDiagnosisResponse, ForecastReport } from '@/types'

interface ForecastGaugeCardProps {
  reports?: ForecastReport[]
  diagnosis?: ForecastDiagnosisResponse
}

type HorizonKey = 'day' | 'week' | 'month'

function normalizeDirection(raw: string | undefined): { label: string; tone: 'up' | 'down' | 'flat'; angle: number } {
  const text = (raw || '').toLowerCase()
  if (text.includes('看涨') || text.includes('利多') || text.includes('下行') || text.includes('bull') || text.includes('down')) {
    return { label: '债市偏多', tone: 'down', angle: 52 }
  }
  if (text.includes('看跌') || text.includes('利空') || text.includes('上行') || text.includes('bear') || text.includes('up')) {
    return { label: '债市偏空', tone: 'up', angle: -52 }
  }
  return { label: '震荡观望', tone: 'flat', angle: 0 }
}

export function ForecastGaugeCard({ reports, diagnosis }: ForecastGaugeCardProps) {
  const [horizon, setHorizon] = useState<HorizonKey>('week')

  if (!reports || reports.length === 0) return null
  const primary =
    reports.find((r) => r.forecast_type === horizon) ??
    reports.find((r) => r.forecast_type === 'week') ??
    reports.find((r) => r.forecast_type === 'day') ??
    reports[0]
  if (!primary) return null

  const pred = primary.prediction as unknown as Record<string, unknown>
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
  const confidencePct =
    confidenceRaw !== null ? (confidenceRaw <= 1 ? Math.round(confidenceRaw * 100) : Math.round(confidenceRaw)) : null
  const summaryText =
    (typeof pred.summary === 'string' && pred.summary) ||
    (typeof pred.rationale === 'string' && pred.rationale) ||
    (typeof pred.core_logic === 'string' && pred.core_logic) ||
    ''

  const dir = normalizeDirection(directionRaw)
  const diagRow = diagnosis?.horizons?.find((h) => h.horizon === primary.forecast_type) ?? diagnosis?.horizons?.[0]

  return (
    <section className="tv-gauge-card" aria-label="10Y 国债预测仪表盘">
      <header className="tv-gauge-head">
        <span>10Y 预测信号</span>
        <div className="tv-gauge-horizons" role="group" aria-label="预测周期">
          {([['day', '日'], ['week', '周'], ['month', '月']] as const).map(([k, label]) => (
            <button
              key={k}
              type="button"
              className={primary.forecast_type === k ? 'active' : ''}
              onClick={() => setHorizon(k)}
              disabled={!reports.some((r) => r.forecast_type === k)}
            >
              {label}
            </button>
          ))}
        </div>
        <Link to="/forecast">对账 ↗</Link>
      </header>
      <div className="tv-gauge-body">
        <svg viewBox="0 0 140 76" className="tv-gauge-svg" aria-hidden="true">
          <path d="M 16 68 A 54 54 0 0 1 52 17" fill="none" stroke="#c95b6e" strokeWidth="6" strokeLinecap="round" opacity="0.7" />
          <path d="M 56 16 A 54 54 0 0 1 84 16" fill="none" stroke="#5a5c68" strokeWidth="6" strokeLinecap="round" opacity="0.8" />
          <path d="M 88 17 A 54 54 0 0 1 124 68" fill="none" stroke="#55b59f" strokeWidth="6" strokeLinecap="round" opacity="0.8" />
          <g transform={`translate(70, 68) rotate(${dir.angle})`}>
            <line x1="0" y1="0" x2="0" y2="-42" stroke="#f0f0f2" strokeWidth="2.2" strokeLinecap="round" />
            <circle cx="0" cy="0" r="4" fill="#f0f0f2" />
          </g>
        </svg>
        <div className="tv-gauge-labels">
          <span>偏空</span>
          <strong className={`is-${dir.tone}`}>{dir.label}</strong>
          <span>偏多</span>
        </div>
        <div className="tv-gauge-meta">
          <span>{primary.trade_date}</span>
          {confidencePct !== null && <span>置信度 {confidencePct}%</span>}
        </div>
        {diagRow && diagRow.hit_rate != null && (
          <div className="tv-gauge-diag">
            <span>历史胜率 <b>{(diagRow.hit_rate * 100).toFixed(1)}%</b></span>
            {diagRow.majority_base != null && <span>基准 {(diagRow.majority_base * 100).toFixed(1)}%</span>}
            <span>样本 {diagRow.sample_size}</span>
          </div>
        )}
        {summaryText && <p className="tv-gauge-summary">{summaryText}</p>}
      </div>
    </section>
  )
}
