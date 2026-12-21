export type IndicatorKey = 'ma5' | 'ma20' | 'ma60' | 'percentiles' | 'dailyBars'

export function computeMovingAverage(values: Array<number | null>, period: number): Array<number | null> {
  return values.map((_, idx) => {
    if (idx < period - 1) return null
    let sum = 0
    let count = 0
    for (let j = idx - period + 1; j <= idx; j += 1) {
      const v = values[j]
      if (v !== null && Number.isFinite(v)) {
        sum += v
        count += 1
      }
    }
    return count === period ? Number((sum / period).toFixed(4)) : null
  })
}

export function computePercentiles(values: Array<number | null>): { p25: number; p50: number; p75: number } | null {
  const sorted = values.filter((v): v is number => v !== null && Number.isFinite(v)).sort((a, b) => a - b)
  if (sorted.length < 4) return null
  const pick = (q: number) => sorted[Math.min(sorted.length - 1, Math.floor(q * (sorted.length - 1)))]
  return { p25: pick(0.25), p50: pick(0.5), p75: pick(0.75) }
}

export interface AdaptiveEventMarker {
  dayIndex: number
  eventDate: string
  score: number
  newsCount: number
}

export interface EventMarkerLod {
  bucketStep: number
  compact: boolean
  thinned: boolean
  lodKey: string
}

const LOD_QUANTIZED_STEPS = [2, 3, 4, 6, 8, 10, 14, 18, 24, 32]

/**
 * 计算离散事件渲染 LOD 档位（Level of Detail）：
 * 按主图常见 800–1100px 宽度控制屏幕同时可见事件圈 <= 14~18 个，保证圈与圈之间留足呼吸空间、不遮挡主曲线：
 * - 可视交易日 <= 18（如 15D 或深度放大）：全量展示，常规尺寸（bucketStep = 1）；
 * - 可视交易日 > 18（如 1M / 3M / All）：量化到稳定离散网格步长，在固定网格上挑最高重要度代表日。
 */
export function resolveEventMarkerLod(
  visibleSpanDays: number,
  opts?: { fullShowThreshold?: number; compactThreshold?: number; maxDenseMarkers?: number }
): EventMarkerLod {
  const fullShowThreshold = opts?.fullShowThreshold ?? 18
  const compactThreshold = opts?.compactThreshold ?? 18
  const maxDenseMarkers = opts?.maxDenseMarkers ?? 14

  if (visibleSpanDays <= fullShowThreshold) {
    return {
      bucketStep: 1,
      compact: visibleSpanDays > compactThreshold,
      thinned: false,
      lodKey: 'full-normal',
    }
  }
  const rawStep = Math.max(2, Math.ceil(visibleSpanDays / Math.max(1, maxDenseMarkers)))
  const bucketStep = LOD_QUANTIZED_STEPS.find((s) => s >= rawStep) ?? Math.ceil(rawStep / 10) * 10
  return { bucketStep, compact: true, thinned: true, lodKey: `lod-${bucketStep}` }
}

/**
 * 按当前可视 X 轴窗口计算稳定 LOD 事件集合：
 * - 深度放大视图（如 15D，可视交易日 <= fullShowThreshold）：全量返回所有事件日，配合 scatter `clip: true`
 *   由 ECharts Canvas 原生 60fps 裁剪与跟随平移，平移时零 setOption；
 * - 中/宽视图（1M / 3M / All）：基于绝对 `dayIndex` 对齐固定时间网格分桶，每桶取 `importance_score` 最高
 *   （同分按新闻条数多、日期新优先）的代表日，同屏始终约 12–16 个不重叠事件点，左右平移不跳变。
 */
export function selectVisibleEventMarkers<T extends AdaptiveEventMarker>(
  allMarkers: T[],
  totalPoints: number,
  startPct: number,
  endPct: number,
  opts?: {
    fullShowThreshold?: number
    compactThreshold?: number
    maxDenseMarkers?: number
    scope?: 'timeline' | 'viewport'
  }
): {
  markers: T[]
  visibleSpanDays: number
  thinned: boolean
  compact: boolean
  bucketStep: number
  lodKey: string
} {
  if (allMarkers.length === 0 || totalPoints <= 0) {
    return { markers: [], visibleSpanDays: 0, thinned: false, compact: false, bucketStep: 1, lodKey: 'empty' }
  }
  const maxDenseMarkers = opts?.maxDenseMarkers ?? 14
  const scope = opts?.scope ?? 'timeline'
  const maxIdx = Math.max(0, totalPoints - 1)
  const clampedStart = Math.max(0, Math.min(100, startPct))
  const clampedEnd = Math.max(clampedStart, Math.min(100, endPct))
  const visStartIdx = Math.max(0, Math.floor((clampedStart / 100) * maxIdx))
  const visEndIdx = Math.min(maxIdx, Math.ceil((clampedEnd / 100) * maxIdx))
  const visibleSpanDays = visEndIdx - visStartIdx + 1

  const lod = resolveEventMarkerLod(visibleSpanDays, opts)
  const pool =
    scope === 'viewport' ? allMarkers.filter((m) => m.dayIndex >= visStartIdx && m.dayIndex <= visEndIdx) : allMarkers

  if (!lod.thinned || allMarkers.length <= maxDenseMarkers) {
    return {
      markers: pool,
      visibleSpanDays,
      thinned: false,
      compact: lod.compact,
      bucketStep: 1,
      lodKey: lod.compact ? 'full-compact' : 'full-normal',
    }
  }

  // 基于绝对 dayIndex 固定网格分桶，保证平移时各桶赢家完全稳定
  const winners = new Map<number, T>()
  for (const item of pool) {
    const bucket = Math.floor(item.dayIndex / lod.bucketStep)
    const prev = winners.get(bucket)
    if (
      !prev ||
      item.score > prev.score ||
      (item.score === prev.score && item.newsCount > prev.newsCount) ||
      (item.score === prev.score && item.newsCount === prev.newsCount && item.dayIndex > prev.dayIndex)
    ) {
      winners.set(bucket, item)
    }
  }
  return {
    markers: Array.from(winners.values()).sort((a, b) => a.dayIndex - b.dayIndex),
    visibleSpanDays,
    thinned: true,
    compact: lod.compact,
    bucketStep: lod.bucketStep,
    lodKey: lod.lodKey,
  }
}
