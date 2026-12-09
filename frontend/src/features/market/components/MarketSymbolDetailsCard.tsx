import type { SingleAssetScope } from './MarketAssetResearchView'
import type {
  CreditSpreadOverview,
  FuturesOverviewResponse,
  MarketPanelResponse,
  TreasurySpreadOverview,
} from '@/types'

export type RailTabKey = 'quotes' | 'events' | 'signals' | 'portfolio' | 'research' | 'ai'

export function TvRailIcon({ kind }: { kind: RailTabKey }) {
  if (kind === 'quotes') {
    return (
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <path d="M3.5 5.5h13M3.5 10h13M3.5 14.5h9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
      </svg>
    )
  }
  if (kind === 'events') {
    return (
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <rect x="3.2" y="3.5" width="13.6" height="13" rx="2" stroke="currentColor" strokeWidth="1.45" />
        <path
          d="M6.2 7.5h7.6M6.2 10.5h7.6M6.2 13.5h4.8"
          stroke="currentColor"
          strokeWidth="1.4"
          strokeLinecap="round"
        />
      </svg>
    )
  }
  if (kind === 'signals') {
    return (
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <path
          d="M2.5 11h3.2l2-5 3.1 8.2 2.2-4.2h4.5"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    )
  }
  if (kind === 'portfolio') {
    return (
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <path
          d="M10 3.2a6.8 6.8 0 1 0 6.8 6.8H10V3.2Z"
          stroke="currentColor"
          strokeWidth="1.45"
          strokeLinejoin="round"
        />
        <path
          d="M12.5 3.6a6.8 6.8 0 0 1 3.9 3.9h-3.9V3.6Z"
          stroke="currentColor"
          strokeWidth="1.45"
          strokeLinejoin="round"
        />
      </svg>
    )
  }
  if (kind === 'research') {
    return (
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <path
          d="M5 3.5h10a1 1 0 0 1 1 1v12l-6-3.4-6 3.4v-12a1 1 0 0 1 1-1Z"
          stroke="currentColor"
          strokeWidth="1.45"
          strokeLinejoin="round"
        />
      </svg>
    )
  }
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M10 3.2 11.7 7.8 16.5 9.5l-4.8 1.7L10 15.8l-1.7-4.6L3.5 9.5l4.8-1.7L10 3.2Z"
        stroke="currentColor"
        strokeWidth="1.45"
        strokeLinejoin="round"
      />
    </svg>
  )
}

interface SymbolDetailsProps {
  asset: SingleAssetScope
  assetLabel: string
  symbolCode: string
  subtitle: string
  latestDisplay: string
  changeDisplay: string
  changeSign: string
  asOf: string
  cgbData?: MarketPanelResponse
  creditData?: CreditSpreadOverview
  futuresData?: FuturesOverviewResponse
  ustData?: TreasurySpreadOverview
  activeVariety: string
  onAskAi: () => void
  onOpenForecast?: () => void
}

/** TradingView 风格右下角标的详情 + 关键要点卡（对标行情自选下方详情区） */
export function MarketSymbolDetailsCard({
  asset,
  assetLabel,
  symbolCode,
  subtitle,
  latestDisplay,
  changeDisplay,
  changeSign,
  asOf,
  cgbData,
  creditData,
  futuresData,
  ustData,
  activeVariety,
  onAskAi,
  onOpenForecast,
}: SymbolDetailsProps) {
  let barLabelLeft = ''
  let barValueLeft = ''
  let barLabelRight = ''
  let barValueRight = ''
  let barRatio = 50
  let keyFactText = ''

  if (asset === 'cgb') {
    const spread = cgbData?.yields.spread_10y2y?.value
    const factorTop = cgbData?.factors?.[0]
    barLabelLeft = '10Y-2Y 利差'
    barValueLeft = spread != null ? `${(spread * 100).toFixed(1)}bp` : '—'
    barLabelRight = '最活跃因子'
    barValueRight = factorTop ? factorTop.name : '—'
    barRatio = spread != null ? Math.min(95, Math.max(8, Math.round((spread / 1.0) * 100))) : 50
    const ai = cgbData?.ai_summary
    keyFactText =
      ai?.text ||
      (factorTop
        ? `当前中国国债曲线由「${factorTop.name}」领衔活跃，建议结合曲线期限结构与近期政策动态交叉验证。`
        : '中债国债收益率曲线按有效交易日更新，点击下方按钮可带入当前期限上下文追问 AI。')
  } else if (asset === 'credit') {
    const pct = creditData?.percentile
    barLabelLeft = '历史分位'
    barValueLeft = pct != null ? `${pct.toFixed(1)}%` : '—'
    barLabelRight = '历史均值'
    barValueRight = creditData?.avg_bp != null ? `${creditData.avg_bp.toFixed(1)}bp` : '—'
    barRatio = pct != null ? Math.min(96, Math.max(4, Math.round(pct))) : 50
    keyFactText =
      creditData?.latest != null
        ? `整体信用利差当前 ${creditData.latest.spread_bp.toFixed(1)}bp（信用债 ${creditData.latest.credit.toFixed(2)}% vs 国债 ${creditData.latest.gov.toFixed(2)}%），历史区间 ${creditData.min_bp?.toFixed(0) ?? '—'}~${creditData.max_bp?.toFixed(0) ?? '—'}bp。`
        : '中债中短期票据整体利差口径（不区分评级/主体），可结合同期限国债走势比较。'
  } else if (asset === 'futures') {
    const row = futuresData?.comparison.find((c) => c.variety === activeVariety)
    const total = row ? row.long_total + row.short_total : 0
    barLabelLeft = '前20多头'
    barValueLeft = row ? row.long_total.toLocaleString() : '—'
    barLabelRight = '前20空头'
    barValueRight = row ? row.short_total.toLocaleString() : '—'
    barRatio = total > 0 && row ? Math.min(95, Math.max(5, Math.round((row.long_total / total) * 100))) : 50
    keyFactText =
      row != null
        ? `${activeVariety} 品种前 20 会员多空比 ${row.ratio?.toFixed(3) ?? '—'}，净持仓 ${row.long_total - row.short_total >= 0 ? '+' : ''}${(row.long_total - row.short_total).toLocaleString()} 手（中金所每日持仓排名，非价格 K 线）。`
        : '中金所前 20 会员成交持仓排名，用于刻画机构多空情绪结构。'
  } else {
    const pct = ustData?.percentile
    barLabelLeft = '中美利差'
    barValueLeft = ustData?.latest ? `${ustData.latest.spread_bp.toFixed(0)}bp` : '—'
    barLabelRight = '利差分位'
    barValueRight = pct != null ? `${pct.toFixed(1)}%` : '—'
    barRatio = pct != null ? Math.min(96, Math.max(4, Math.round(pct))) : 50
    keyFactText =
      ustData?.latest != null
        ? `美债 ${ustData.term} 收益率 ${ustData.latest.us.toFixed(3)}%，中债同期限 ${ustData.latest.cn.toFixed(3)}%，双边共同交易日利差 ${ustData.latest.spread_bp.toFixed(0)}bp。`
        : '美国财政部收益率曲线，中美利差严格按双边共同交易日对齐。'
  }

  return (
    <div className="tv-symbol-details" aria-label="当前标的详情">
      <div className="tv-sd-head">
        <div>
          <strong className="tv-sd-code">{symbolCode}</strong>
          <span className="tv-sd-name">
            {assetLabel} · {subtitle}
          </span>
        </div>
      </div>

      <div className="tv-sd-price-row">
        <strong className="tv-sd-price">{latestDisplay}</strong>
        <em className={`tv-sd-chg is-${changeSign}`}>{changeDisplay}</em>
      </div>
      <div className="tv-sd-date">数据截至 {asOf}</div>

      <div className="tv-sd-meter">
        <div className="tv-sd-meter-labels">
          <span>
            <small>{barLabelLeft}</small>
            <b>{barValueLeft}</b>
          </span>
          <span style={{ textAlign: 'right' }}>
            <small>{barLabelRight}</small>
            <b>{barValueRight}</b>
          </span>
        </div>
        <div className="tv-sd-meter-track" aria-hidden="true">
          <i style={{ width: `${barRatio}%` }} />
        </div>
      </div>

      <div className="tv-sd-keyfacts">
        <div className="tv-sd-kf-head">
          <span>✦ 关键要点</span>
          {asset === 'cgb' && onOpenForecast && (
            <button type="button" onClick={onOpenForecast}>
              完整研报 ›
            </button>
          )}
        </div>
        <p>{keyFactText}</p>
        <button type="button" className="tv-sd-ask-link" onClick={onAskAi}>
          继续向 AI 追问当前标的 ›
        </button>
      </div>
    </div>
  )
}
