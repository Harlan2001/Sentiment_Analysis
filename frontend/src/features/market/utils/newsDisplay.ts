import type { DiscoverNewsAssetImpact } from '@/types'

const NON_DISPLAYABLE_REASONS = new Set([
  '待分析',
  '未分析',
  '未形成方向',
  '无显著影响',
  '暂无分析',
  'P3 本轮未完成发布',
  '本轮无合格方向影响',
  '本轮没有可用于因子提取的方向影响，各资产状态及信息缺口如下。',
])

const NON_DISPLAYABLE_REASON_PREFIXES = [
  '本轮没有可用于因子提取的方向影响',
  '本轮无合格方向影响',
]

/**
 * 过滤掉流水线内部占位文案（如“本轮没有可用于因子提取的方向影响，各资产状态及信息缺口如下。”、“待分析”等），
 * 仅在存在实质研判摘要时返回文本；否则回退到新闻正文摘要或空串。
 */
export function formatNewsSummaryText(reason?: string | null, summary?: string | null): string {
  const cleanedReason = cleanReasonText(reason)
  if (cleanedReason) return cleanedReason
  return cleanReasonText(summary)
}

function cleanReasonText(value?: string | null): string {
  const trimmed = value?.trim() ?? ''
  if (!trimmed) return ''
  if (NON_DISPLAYABLE_REASONS.has(trimmed)) return ''
  if (NON_DISPLAYABLE_REASON_PREFIXES.some((prefix) => trimmed.startsWith(prefix))) return ''
  return trimmed
}

/**
 * 资讯卡片仅展示已形成方向的资产影响（利多 / 利空 / 已识别中性）；
 * 过滤掉“未形成方向 / 证据不足 / 无显著影响 / 分析失败 / 未分析”等无方向噪声胶囊。
 */
export function filterDisplayableAssetImpacts(
  impacts?: DiscoverNewsAssetImpact[] | null,
): DiscoverNewsAssetImpact[] {
  if (!impacts?.length) return []
  return impacts.filter((impact) => {
    if (impact.analysis_state && impact.analysis_state !== 'impact_identified') {
      return false
    }
    if (impact.market_effect !== 'bullish' && impact.market_effect !== 'bearish' && impact.market_effect !== 'neutral') {
      return false
    }
    const label = impact.direction_label?.trim()
    if (!label || label === '未形成方向') {
      return false
    }
    return true
  })
}
