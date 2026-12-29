import type { AssetScope, EventAssetImpact, NewsItem } from '@/types'
import './news-asset-impact.css'

type AssetKey = AssetScope
type ImpactStatus = 'analyzed' | 'insufficient' | 'failed' | 'none'

const ASSETS: Array<{ key: AssetKey; label: string; metric: string }> = [
  { key: 'cgb', label: '中国国债', metric: '债券价格 / 收益率' },
  { key: 'credit', label: '信用债', metric: '信用利差' },
  { key: 'futures', label: '国债期货', metric: '期货价格' },
  { key: 'ust', label: '美债', metric: '美债收益率' },
]

const ALIASES: Record<AssetKey, string[]> = {
  cgb: ['cgb', 'china_government_bond', 'government_bond', '国债', '中国国债'],
  credit: ['credit', 'credit_bond', '信用债'],
  futures: ['futures', 'treasury_futures', '国债期货'],
  ust: ['ust', 'us_treasury', '美债', '美国国债'],
}

function normalizeStatus(value?: string | null): ImpactStatus {
  const status = (value ?? '').toLowerCase()
  if (['failed', 'error', 'analysis_failed', '分析失败'].includes(status)) return 'failed'
  if (['insufficient', 'insufficient_evidence', '证据不足'].includes(status)) return 'insufficient'
  if (['analyzed', 'significant', 'impact_identified', 'no_significant_impact', '存在影响', '无显著影响'].includes(status)) return 'analyzed'
  return 'none'
}

function directionLabel(asset: AssetKey, direction?: string | null) {
  const value = (direction ?? '').toLowerCase()
  const positive = ['positive', 'bullish', '利多', 'up', 'narrower', 'down_yield'].includes(value)
  const negative = ['negative', 'bearish', '利空', 'down', 'wider', 'up_yield'].includes(value)
  const neutral = ['neutral', '中性', 'flat', 'no_significant_impact'].includes(value)
  if (!positive && !negative && !neutral) return null
  if (neutral) return { label: '无显著影响', tone: 'neutral' }
  if (asset === 'credit') return { label: positive ? '利差收窄' : '利差走阔', tone: positive ? 'positive' : 'negative' }
  if (asset === 'futures') return { label: positive ? '价格偏强' : '价格偏弱', tone: positive ? 'positive' : 'negative' }
  if (asset === 'ust') return { label: positive ? '收益率下行' : '收益率上行', tone: positive ? 'positive' : 'negative' }
  return { label: positive ? '利多' : '利空', tone: positive ? 'positive' : 'negative' }
}

function findImpacts(news: NewsItem, key: AssetKey) {
  return (news.asset_impacts ?? []).filter((item) => {
    const value = (item.asset_scope ?? '').toLowerCase()
    return ALIASES[key].some((alias) => alias.toLowerCase() === value)
  }).sort((a, b) => {
    const rank = (value?: string | null) => ['impact_identified', 'no_significant_impact', 'insufficient_evidence', 'analysis_failed', 'not_analyzed'].indexOf(value ?? '')
    return rank(a.analysis_state) - rank(b.analysis_state)
  })
}

export default function NewsAssetImpactSummary({
  news,
  onSelect,
  compact = false,
  selectedAsset = null,
}: {
  news: NewsItem
  onSelect?: (asset: AssetKey) => void
  compact?: boolean
  selectedAsset?: AssetKey | null
}) {
  return (
    <section
      className={`news-asset-impact${compact ? ' is-compact' : ''}`}
      aria-labelledby={compact ? undefined : 'news-asset-impact-title'}
      aria-label={compact ? '四资产影响' : undefined}
    >
      {!compact && (
        <header>
          <div><span>ASSET IMPACT</span><h2 id="news-asset-impact-title">四资产影响</h2></div>
        </header>
      )}
      <div className="news-asset-impact-grid">
        {ASSETS.map((asset) => {
          const matches = findImpacts(news, asset.key)
          const stored = matches[0] as (EventAssetImpact & { direction?: string; status?: string }) | undefined
          const legacyDirection = asset.key === 'cgb' ? news.direction : null
          const mixed = matches.filter((item) => item.analysis_state === 'impact_identified').some((item, _, all) => item.target_direction !== all[0]?.target_direction)
          const rawDirection = stored?.market_effect ?? stored?.direction ?? legacyDirection
          const direction = directionLabel(asset.key, rawDirection)
          const status = stored ? normalizeStatus(stored.analysis_state ?? stored.status) : legacyDirection ? 'analyzed' : 'none'
          const label = status === 'failed'
            ? '分析失败'
            : status === 'insufficient'
              ? '证据不足'
              : mixed ? '期限分化' : direction?.label ?? (status === 'analyzed' ? '无显著影响' : '未分析')
          const tone = status === 'failed' ? 'failed' : status === 'insufficient' ? 'insufficient' : direction?.tone ?? 'pending'
          const isSelected = selectedAsset === asset.key
          return (
            <button
              type="button"
              key={asset.key}
              className={`is-${tone}${isSelected ? ' is-selected' : ''}`}
              aria-pressed={onSelect ? isSelected : undefined}
              onClick={() => onSelect?.(asset.key)}
              disabled={!onSelect}
              aria-label={`查看${asset.label}影响详情`}
            >
              <span>{asset.label}</span>
              <strong>{label}</strong>
              {!compact && <small>{asset.metric}</small>}
            </button>
          )
        })}
      </div>
    </section>
  )
}
