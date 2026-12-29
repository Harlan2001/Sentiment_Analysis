import EChartsReactCore from 'echarts-for-react/lib/core'
import type { EChartsReactProps } from 'echarts-for-react/lib/types'
import * as echarts from 'echarts/core'
import { BarChart, LineChart, PieChart, ScatterChart } from 'echarts/charts'
import {
  AriaComponent,
  AxisPointerComponent,
  BrushComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TitleComponent,
  ToolboxComponent,
  TooltipComponent,
} from 'echarts/components'
import { LabelLayout, UniversalTransition } from 'echarts/features'
import { CanvasRenderer, SVGRenderer } from 'echarts/renderers'
import { useMemo } from 'react'
import { useAppearance, type ChartThemePalette } from '@/contexts/AppearanceContext'

// Shared market chart features. Monitor-only chart types live in EChartsMonitor.tsx.
// Canvas remains registered for default callers.
echarts.use([
  BarChart,
  LineChart,
  PieChart,
  ScatterChart,
  AriaComponent,
  AxisPointerComponent,
  BrushComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TitleComponent,
  ToolboxComponent,
  TooltipComponent,
  LabelLayout,
  UniversalTransition,
  CanvasRenderer,
  SVGRenderer,
])

export type ProjectEChartsProps = Omit<EChartsReactProps, 'echarts'>

type AnyRecord = Record<string, unknown>

const DARK_NEUTRAL_TEXT = new Set([
  '#eee', '#eeeeee', '#ececef', '#f5f8ff', '#fff', '#ffffff', '#e4e6ed', '#e2e4e9', '#e5e7eb',
  '#d4d6dc', '#c4c6d0', '#b4b6c0', '#a4b3cb', '#9ca3b5', '#9ca3af', '#9a9ca6', '#90909b',
  '#8e909b', '#8c9cb8', '#8a90a2', '#8a8c98', '#888a96', '#848692', '#828592', '#7e818e',
  '#7c7e88', '#787a86', '#7888a3', '#6e707a', '#6b7280', '#8b949e', '#9aa1ae', '#6f7382', '#646878',
])

const DARK_SURFACE_BG = new Set([
  '#0f131c', '#131824', '#171e2d', '#1f283b', '#14151a', '#18191e', '#1a1b20',
  'rgba(19, 24, 36, 0.96)', 'rgba(19,24,36,0.96)', 'rgba(19, 24, 36,0.95)', 'rgba(19,24,36,0.95)',
  'rgba(20, 21, 26, 0.96)', 'rgba(23, 30, 45, 0.96)', 'rgba(15, 19, 28, 0.95)', '#111319', '#0b0e14',
])

const DARK_BORDER_OR_GRID = new Set([
  '#1f283b', '#28344c', '#32415d', '#43577a', '#52688f', '#24262f', '#252730', '#2a2d38', '#2d3340',
  '#374151', '#1f2937', '#4b5563',
  'rgba(255, 255, 255, 0.08)', 'rgba(255,255,255,0.08)', 'rgba(255, 255, 255, 0.06)',
  'rgba(198, 215, 245, 0.11)', 'rgba(148, 163, 184, 0.14)',
])

function isObj(v: unknown): v is AnyRecord {
  return Boolean(v) && typeof v === 'object' && !Array.isArray(v)
}

function hexToRgba(hex: string, alpha: number): string {
  const clean = hex.trim().replace(/^#/, '')
  if (clean.length !== 6) return hex
  const r = Number.parseInt(clean.slice(0, 2), 16)
  const g = Number.parseInt(clean.slice(2, 4), 16)
  const b = Number.parseInt(clean.slice(4, 6), 16)
  return `rgba(${r}, ${g}, ${b}, ${Number(alpha.toFixed(3))})`
}

function resolveChartVarToken(val: string, ct: ChartThemePalette): string {
  const match = /^var\((--[a-z0-9-]+)\)(?:\/(\d{1,3}))?$/i.exec(val.trim())
  if (!match) return val
  const [, name, alphaStr] = match
  let base: string | undefined
  switch (name) {
    case '--bg-canvas': base = ct.canvasBg; break
    case '--bg-recessed': base = ct.recessedBg; break
    case '--bg-surface': base = ct.surfaceBg; break
    case '--bg-elevated': base = ct.tooltipBg; break
    case '--border-subtle': base = ct.splitLine; break
    case '--border-default': base = ct.axisLine; break
    case '--border-strong': base = ct.tooltipBorder; break
    case '--text-primary': base = ct.text; break
    case '--text-secondary': base = ct.muted; break
    case '--text-muted': base = ct.axisLabel; break
    case '--text-on-accent': base = ct.onAccent; break
    case '--accent':
    case '--accent-link': base = ct.accent; break
    case '--sem-up': base = ct.up; break
    case '--sem-down': base = ct.down; break
    case '--sem-warn': base = ct.secondary; break
    case '--chart-1': base = ct.series[0]; break
    case '--chart-2': base = ct.series[1]; break
    case '--chart-3': base = ct.series[2]; break
    case '--chart-4': base = ct.series[3]; break
    case '--chart-5': base = ct.series[4]; break
    case '--chart-6': base = ct.series[5]; break
    default: return val
  }
  if (!base) return val
  if (alphaStr !== undefined) {
    const pct = Math.max(0, Math.min(100, Number(alphaStr))) / 100
    if (base.startsWith('#')) return hexToRgba(base, pct)
  }
  return base
}

function resolveTokensDeep(node: unknown, ct: ChartThemePalette, depth = 0): unknown {
  if (depth > 8 || node == null) return node
  if (typeof node === 'string') {
    return node.startsWith('var(--') ? resolveChartVarToken(node, ct) : node
  }
  if (Array.isArray(node)) {
    let changed = false
    const out = node.map((item) => {
      if (typeof item === 'number' || typeof item === 'boolean') return item
      const next = resolveTokensDeep(item, ct, depth + 1)
      if (next !== item) changed = true
      return next
    })
    return changed ? out : node
  }
  if (typeof node === 'object') {
    let changed = false
    const rec = node as AnyRecord
    const out: AnyRecord = {}
    for (const [k, v] of Object.entries(rec)) {
      if (typeof v === 'function' || typeof v === 'number' || typeof v === 'boolean') {
        out[k] = v
      } else {
        const next = resolveTokensDeep(v, ct, depth + 1)
        if (next !== v) changed = true
        out[k] = next
      }
    }
    return changed ? out : node
  }
  return node
}

function normColor(val: unknown): string {
  return typeof val === 'string' ? val.trim().toLowerCase() : ''
}

function scaleFontSize(current: unknown, minSize: number, boost: number): number {
  if (typeof current === 'number' && Number.isFinite(current)) {
    return Math.round(Math.max(minSize, current + boost))
  }
  return Math.round(minSize)
}

function adaptTextStyle(
  style: unknown,
  fallbackColor: string,
  minFont: number,
  boost: number,
  isLight: boolean,
): AnyRecord {
  const src = isObj(style) ? { ...style } : {}
  const c = normColor(src.color)
  if (!c || DARK_NEUTRAL_TEXT.has(c) || (isLight && c.startsWith('rgba(255'))) {
    src.color = fallbackColor
  }
  src.fontSize = scaleFontSize(src.fontSize, minFont, boost)
  return src
}

function adaptAxisPointer(ap: unknown, ct: ChartThemePalette, boost: number): unknown {
  if (!isObj(ap)) return ap
  const next: AnyRecord = { ...ap }
  const isLight = ct.mode === 'light'
  if (isObj(next.lineStyle)) {
    const ls = { ...next.lineStyle }
    if (!ls.color || DARK_BORDER_OR_GRID.has(normColor(ls.color)) || DARK_NEUTRAL_TEXT.has(normColor(ls.color)) || isLight) {
      ls.color = ct.axisLine
    }
    next.lineStyle = ls
  }
  if (isObj(next.crossStyle)) {
    const cs = { ...next.crossStyle }
    if (!cs.color || DARK_BORDER_OR_GRID.has(normColor(cs.color)) || isLight) {
      cs.color = ct.axisLine
    }
    next.crossStyle = cs
  }
  if (isObj(next.label)) {
    const lbl = { ...next.label }
    const bg = normColor(lbl.backgroundColor)
    if (!bg || DARK_SURFACE_BG.has(bg) || DARK_BORDER_OR_GRID.has(bg) || isLight) {
      lbl.backgroundColor = ct.tooltipBg
      lbl.borderColor = ct.tooltipBorder
      lbl.borderWidth = 1
    }
    const c = normColor(lbl.color)
    if (!c || DARK_NEUTRAL_TEXT.has(c) || isLight) {
      lbl.color = ct.text
    }
    lbl.fontSize = scaleFontSize(lbl.fontSize, ct.axisFontSize, boost)
    next.label = lbl
  }
  return next
}

function adaptDataZoomItem(dz: unknown, ct: ChartThemePalette, boost: number): unknown {
  if (!isObj(dz)) return dz
  const next: AnyRecord = { ...dz }
  if (next.type === 'slider') {
    const isLight = ct.mode === 'light'
    const bg = normColor(next.backgroundColor)
    if (!bg || DARK_SURFACE_BG.has(bg) || isLight) {
      next.backgroundColor = isLight ? ct.recessedBg : ct.tooltipBg
    }
    next.borderColor = isLight ? ct.splitLine : 'transparent'
    next.fillerColor = isLight ? `${ct.accent}1f` : `${ct.accent}24`
    if (isObj(next.dataBackground)) {
      const db: AnyRecord = { ...next.dataBackground }
      if (isObj(db.lineStyle)) {
        db.lineStyle = { ...db.lineStyle, color: ct.axisLine }
      }
      next.dataBackground = db
    }
    if (isObj(next.selectedDataBackground)) {
      const sdb: AnyRecord = { ...next.selectedDataBackground }
      if (isObj(sdb.lineStyle)) {
        sdb.lineStyle = { ...sdb.lineStyle, color: ct.accent }
      }
      next.selectedDataBackground = sdb
    }
    if (isObj(next.handleStyle)) {
      next.handleStyle = {
        ...next.handleStyle,
        color: isLight ? ct.surfaceBg : ct.muted,
        borderColor: ct.axisLine,
      }
    }
    next.textStyle = adaptTextStyle(next.textStyle, ct.muted, ct.axisFontSize, boost, isLight)
  }
  return next
}

function adaptAxisItem(axis: unknown, ct: ChartThemePalette, boost: number): unknown {
  if (!isObj(axis)) return axis
  const next: AnyRecord = { ...axis }
  const isLight = ct.mode === 'light'

  if (next.axisLabel !== false) {
    const label = isObj(next.axisLabel) ? { ...next.axisLabel } : {}
    const c = normColor(label.color)
    if (!c || DARK_NEUTRAL_TEXT.has(c)) {
      label.color = ct.axisLabel
    }
    label.fontSize = scaleFontSize(label.fontSize, ct.axisFontSize, boost)
    next.axisLabel = label
  }

  if (isObj(next.axisPointer)) {
    next.axisPointer = adaptAxisPointer(next.axisPointer, ct, boost)
  }

  if (isObj(next.nameTextStyle)) {
    next.nameTextStyle = adaptTextStyle(next.nameTextStyle, ct.muted, ct.axisFontSize, boost, isLight)
  }

  if (isObj(next.splitLine) && next.splitLine.show !== false) {
    const lineStyle = isObj(next.splitLine.lineStyle) ? { ...next.splitLine.lineStyle } : {}
    const lc = normColor(lineStyle.color)
    if (!lc || DARK_BORDER_OR_GRID.has(lc) || isLight) {
      lineStyle.color = ct.splitLine
    }
    next.splitLine = { ...next.splitLine, lineStyle }
  }

  if (isObj(next.axisLine) && next.axisLine.show !== false) {
    const lineStyle = isObj(next.axisLine.lineStyle) ? { ...next.axisLine.lineStyle } : {}
    const lc = normColor(lineStyle.color)
    if (!lc || DARK_BORDER_OR_GRID.has(lc) || isLight) {
      lineStyle.color = ct.axisLine
    }
    next.axisLine = { ...next.axisLine, lineStyle }
  }

  return next
}

function mapLegacySeriesColor(val: unknown, ct: ChartThemePalette): unknown {
  if (typeof val !== 'string') return val
  const c = val.trim().toLowerCase()
  switch (c) {
    case '#7aa2f7':
    case '#6f8cff':
    case '#3b82f6':
    case '#60a5fa':
    case '#5b8ff9':
    case '#9bb4f0':
    case '#78a9e8':
      return ct.series[0]
    case '#65c9b2':
    case '#4bc9b2':
    case '#61d9a5':
    case '#10b981':
      return ct.series[1]
    case '#e7b66f':
    case '#e0af68':
    case '#d6a45b':
    case '#f59e0b':
    case '#f6bd16':
    case '#c8b273':
      return ct.series[2]
    case '#bb9af7':
    case '#c792ea':
    case '#a855f7':
    case '#9270ca':
      return ct.series[3]
    case '#f7768e':
    case '#ef4444':
    case '#e8684a':
      return ct.up
    case '#22c55e':
      return ct.down
    case '#6dc8ec':
    case '#38bdf8':
      return ct.series[5]
    default:
      break
  }
  if (/^rgba\(\s*(?:122\s*,\s*162\s*,\s*247|155\s*,\s*180\s*,\s*240|59\s*,\s*130\s*,\s*246)\s*,/.test(c)) {
    return `${ct.series[0]}26`
  }
  if (/^rgba\(\s*101\s*,\s*201\s*,\s*178\s*,/.test(c)) {
    return `${ct.series[1]}26`
  }
  if (/^rgba\(\s*247\s*,\s*118\s*,\s*142\s*,/.test(c)) {
    return `${ct.up}45`
  }
  return val
}

function adaptSeriesItem(item: unknown, ct: ChartThemePalette, boost: number): unknown {
  if (!isObj(item)) return item
  const next: AnyRecord = { ...item }
  const isLight = ct.mode === 'light'

  if (isObj(next.lineStyle) && typeof next.lineStyle.color === 'string') {
    const mapped = mapLegacySeriesColor(next.lineStyle.color, ct)
    if (mapped !== next.lineStyle.color) {
      next.lineStyle = { ...next.lineStyle, color: mapped }
    }
  }

  if (isObj(next.itemStyle)) {
    const is: AnyRecord = { ...next.itemStyle }
    if (typeof is.color === 'string') {
      is.color = mapLegacySeriesColor(is.color, ct)
    }
    if (typeof is.borderColor === 'string' && (DARK_SURFACE_BG.has(normColor(is.borderColor)) || DARK_BORDER_OR_GRID.has(normColor(is.borderColor)))) {
      is.borderColor = isLight ? ct.surfaceBg : ct.tooltipBg
    }
    next.itemStyle = is
  }

  if (isObj(next.areaStyle) && typeof next.areaStyle.color === 'string') {
    const mapped = mapLegacySeriesColor(next.areaStyle.color, ct)
    if (mapped !== next.areaStyle.color) {
      next.areaStyle = { ...next.areaStyle, color: mapped }
    }
  }

  if (Array.isArray(next.data)) {
    next.data = next.data.map((entry) => {
      if (!isObj(entry)) return entry
      let changed = false
      const cloned: AnyRecord = { ...entry }
      if (isObj(cloned.itemStyle)) {
        const is: AnyRecord = { ...cloned.itemStyle }
        if (typeof is.color === 'string') {
          const mapped = mapLegacySeriesColor(is.color, ct)
          if (mapped !== is.color) {
            is.color = mapped
            changed = true
          }
        }
        if (typeof is.borderColor === 'string' && (DARK_SURFACE_BG.has(normColor(is.borderColor)) || DARK_BORDER_OR_GRID.has(normColor(is.borderColor)))) {
          is.borderColor = isLight ? ct.surfaceBg : ct.tooltipBg
          changed = true
        }
        if (changed) cloned.itemStyle = is
      }
      if (isObj(cloned.lineStyle) && typeof cloned.lineStyle.color === 'string') {
        const mapped = mapLegacySeriesColor(cloned.lineStyle.color, ct)
        if (mapped !== cloned.lineStyle.color) {
          cloned.lineStyle = { ...cloned.lineStyle, color: mapped }
          changed = true
        }
      }
      if (isObj(cloned.areaStyle) && typeof cloned.areaStyle.color === 'string') {
        const mapped = mapLegacySeriesColor(cloned.areaStyle.color, ct)
        if (mapped !== cloned.areaStyle.color) {
          cloned.areaStyle = { ...cloned.areaStyle, color: mapped }
          changed = true
        }
      }
      return changed ? cloned : entry
    })
  }

  if (isObj(next.label) && next.label.show !== false) {
    const lbl = { ...next.label }
    const c = normColor(lbl.color)
    if (isLight && !lbl.backgroundColor && (!c || DARK_NEUTRAL_TEXT.has(c))) {
      lbl.color = ct.muted
    }
    if (typeof lbl.fontSize === 'number') {
      lbl.fontSize = scaleFontSize(lbl.fontSize, ct.axisFontSize, boost)
    }
    next.label = lbl
  }

  if (isObj(next.endLabel) && next.endLabel.show !== false) {
    const lbl = { ...next.endLabel }
    if (typeof lbl.fontSize === 'number') {
      lbl.fontSize = scaleFontSize(lbl.fontSize, ct.axisFontSize, boost)
    }
    next.endLabel = lbl
  }

  if (isObj(next.emphasis) && isObj(next.emphasis.label)) {
    const lbl = { ...next.emphasis.label }
    if (typeof lbl.fontSize === 'number') {
      lbl.fontSize = scaleFontSize(lbl.fontSize, ct.axisFontSize, boost)
    }
    next.emphasis = { ...next.emphasis, label: lbl }
  }

  if (isObj(next.markPoint)) {
    const mp: AnyRecord = { ...next.markPoint }
    if (isObj(mp.label) && typeof mp.label.fontSize === 'number') {
      mp.label = { ...mp.label, fontSize: scaleFontSize(mp.label.fontSize, ct.axisFontSize, boost) }
    }
    next.markPoint = mp
  }

  if (isObj(next.markArea)) {
    const ma: AnyRecord = { ...next.markArea }
    if (isObj(ma.label) && typeof ma.label.fontSize === 'number') {
      ma.label = { ...ma.label, fontSize: scaleFontSize(ma.label.fontSize, ct.axisFontSize, boost) }
    }
    next.markArea = ma
  }

  if (isObj(next.markLine)) {
    const ml: AnyRecord = { ...next.markLine }
    if (isObj(ml.lineStyle) && DARK_BORDER_OR_GRID.has(normColor(ml.lineStyle.color))) {
      ml.lineStyle = { ...ml.lineStyle, color: ct.axisLine }
    }
    if (isObj(ml.label)) {
      const lbl = { ...ml.label }
      if (typeof lbl.fontSize === 'number') {
        lbl.fontSize = scaleFontSize(lbl.fontSize, ct.axisFontSize, boost)
      }
      if (isLight && !lbl.backgroundColor && DARK_NEUTRAL_TEXT.has(normColor(lbl.color))) {
        lbl.color = ct.muted
      }
      ml.label = lbl
    }
    if (Array.isArray(ml.data)) {
      ml.data = ml.data.map((entry) => {
        if (!isObj(entry)) return entry
        const e: AnyRecord = { ...entry }
        if (isObj(e.lineStyle) && DARK_BORDER_OR_GRID.has(normColor(e.lineStyle.color))) {
          e.lineStyle = { ...e.lineStyle, color: ct.axisLine }
        }
        if (isObj(e.label)) {
          const lbl = { ...e.label }
          if (typeof lbl.fontSize === 'number') {
            lbl.fontSize = scaleFontSize(lbl.fontSize, ct.axisFontSize, boost)
          }
          if (DARK_BORDER_OR_GRID.has(normColor(lbl.backgroundColor)) || DARK_SURFACE_BG.has(normColor(lbl.backgroundColor))) {
            lbl.backgroundColor = ct.tooltipBg
            lbl.borderColor = ct.tooltipBorder
            lbl.borderWidth = 1
            lbl.color = ct.text
          } else if (isLight && !lbl.backgroundColor && DARK_NEUTRAL_TEXT.has(normColor(lbl.color))) {
            lbl.color = ct.muted
          }
          e.label = lbl
        }
        return e
      })
    }
    next.markLine = ml
  }

  return next
}

function adaptChartOption(option: unknown, ct: ChartThemePalette, fontScale: 'standard' | 'large'): unknown {
  if (!isObj(option)) return option
  const resolved = resolveTokensDeep(option, ct)
  if (!isObj(resolved)) return resolved
  const next: AnyRecord = { ...resolved }
  const isLight = ct.mode === 'light'
  const boost = fontScale === 'large' ? 2 : 0

  if (next.xAxis) {
    next.xAxis = Array.isArray(next.xAxis)
      ? next.xAxis.map((a) => adaptAxisItem(a, ct, boost))
      : adaptAxisItem(next.xAxis, ct, boost)
  }

  if (next.yAxis) {
    next.yAxis = Array.isArray(next.yAxis)
      ? next.yAxis.map((a) => adaptAxisItem(a, ct, boost))
      : adaptAxisItem(next.yAxis, ct, boost)
  }

  if (isObj(next.tooltip)) {
    const tip: AnyRecord = { ...next.tooltip }
    const bg = normColor(tip.backgroundColor)
    if (!bg || DARK_SURFACE_BG.has(bg) || bg.startsWith('rgba(1') || bg.startsWith('rgba(2')) {
      tip.backgroundColor = ct.tooltipBg
    }
    const bc = normColor(tip.borderColor)
    if (!bc || DARK_BORDER_OR_GRID.has(bc) || isLight) {
      tip.borderColor = ct.tooltipBorder
    }
    tip.textStyle = adaptTextStyle(tip.textStyle, ct.tooltipText, ct.tooltipFontSize, boost, isLight)
    if (isObj(tip.axisPointer)) {
      tip.axisPointer = adaptAxisPointer(tip.axisPointer, ct, boost)
    }
    next.tooltip = tip
  }

  if (isObj(next.axisPointer)) {
    next.axisPointer = adaptAxisPointer(next.axisPointer, ct, boost)
  }

  if (Array.isArray(next.dataZoom)) {
    next.dataZoom = next.dataZoom.map((dz) => adaptDataZoomItem(dz, ct, boost))
  } else if (isObj(next.dataZoom)) {
    next.dataZoom = adaptDataZoomItem(next.dataZoom, ct, boost)
  }

  if (next.legend) {
    const adaptLegend = (leg: unknown) => {
      if (!isObj(leg)) return leg
      return {
        ...leg,
        textStyle: adaptTextStyle(leg.textStyle, ct.muted, ct.legendFontSize, boost, isLight),
      }
    }
    next.legend = Array.isArray(next.legend) ? next.legend.map(adaptLegend) : adaptLegend(next.legend)
  }

  if (isObj(next.title)) {
    const title: AnyRecord = { ...next.title }
    title.textStyle = adaptTextStyle(title.textStyle, ct.text, 14, boost, isLight)
    if (isObj(title.subtextStyle)) {
      title.subtextStyle = adaptTextStyle(title.subtextStyle, ct.muted, ct.axisFontSize, boost, isLight)
    }
    next.title = title
  }

  if (!next.color) {
    next.color = [...ct.series]
  } else if (Array.isArray(next.color)) {
    next.color = next.color.map((entry) => mapLegacySeriesColor(entry, ct))
  }

  if (isObj(next.visualMap)) {
    const vm: AnyRecord = { ...next.visualMap }
    if (isObj(vm.inRange) && Array.isArray(vm.inRange.color)) {
      vm.inRange = {
        ...vm.inRange,
        color: vm.inRange.color.map((entry) =>
          DARK_BORDER_OR_GRID.has(normColor(entry)) ? ct.splitLine : mapLegacySeriesColor(entry, ct),
        ),
      }
    }
    if (isObj(vm.textStyle)) {
      vm.textStyle = adaptTextStyle(vm.textStyle, ct.muted, ct.axisFontSize, boost, isLight)
    }
    next.visualMap = vm
  }

  if (isObj(next.calendar)) {
    const cal: AnyRecord = { ...next.calendar }
    if (isObj(cal.dayLabel)) cal.dayLabel = adaptTextStyle(cal.dayLabel, ct.muted, ct.axisFontSize, boost, isLight)
    if (isObj(cal.monthLabel)) cal.monthLabel = adaptTextStyle(cal.monthLabel, ct.muted, ct.axisFontSize, boost, isLight)
    if (isObj(cal.itemStyle) && DARK_BORDER_OR_GRID.has(normColor(cal.itemStyle.borderColor))) {
      cal.itemStyle = { ...cal.itemStyle, borderColor: ct.splitLine }
    }
    next.calendar = cal
  }

  if (isObj(next.radar)) {
    const rad: AnyRecord = { ...next.radar }
    if (isObj(rad.axisName)) rad.axisName = adaptTextStyle(rad.axisName, ct.muted, ct.axisFontSize, boost, isLight)
    if (isObj(rad.splitLine) && isObj(rad.splitLine.lineStyle)) {
      rad.splitLine = { ...rad.splitLine, lineStyle: { ...rad.splitLine.lineStyle, color: ct.splitLine } }
    }
    if (isObj(rad.axisLine) && isObj(rad.axisLine.lineStyle)) {
      rad.axisLine = { ...rad.axisLine, lineStyle: { ...rad.axisLine.lineStyle, color: ct.axisLine } }
    }
    if (isObj(rad.splitArea) && isObj(rad.splitArea.areaStyle)) {
      rad.splitArea = {
        ...rad.splitArea,
        areaStyle: { ...rad.splitArea.areaStyle, color: [`${ct.accent}0a`, `${ct.accent}16`] },
      }
    }
    next.radar = rad
  }

  if (Array.isArray(next.series)) {
    next.series = next.series.map((s) => adaptSeriesItem(s, ct, boost))
  }

  return next
}

/** Inject the modular ECharts instance while applying active theme and font scale. */
export default function ReactECharts({ option, ...rest }: ProjectEChartsProps) {
  const { chartTheme, fontScale } = useAppearance()
  const themedOption = useMemo(
    () => adaptChartOption(option, chartTheme, fontScale),
    [option, chartTheme, fontScale],
  )
  return <EChartsReactCore echarts={echarts} option={themedOption} {...rest} />
}
