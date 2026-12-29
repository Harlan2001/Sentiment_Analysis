export const HOME_WIDGET_IDS = [
  'market_snapshot',
  'yield_chart',
  'top_news',
  'hot_factors',
  'forecast_summary',
  'research_tools',
  'watchlist',
  'portfolio',
  'tasks',
] as const

export type HomeWidgetId = typeof HOME_WIDGET_IDS[number]
export type HomeBreakpoint = 'desktop' | 'mobile'
export type HomePresetId = 'balanced' | 'factors_forecast' | 'rates_trading' | 'workbench_full'

export interface HomeLayoutItem {
  id: HomeWidgetId
  x: number
  y: number
  w: number
  h: number
}

export interface HomeLayoutConfig {
  schema_version: 2
  layouts: Record<HomeBreakpoint, { items: HomeLayoutItem[] }>
}

export interface HomeWidgetMeta {
  id: HomeWidgetId
  title: string
  description: string
  category: 'core' | 'personal'
  defaultVisible: boolean
}

export const HOME_WIDGET_CATALOG: Record<HomeWidgetId, HomeWidgetMeta> = {
  market_snapshot: {
    id: 'market_snapshot',
    title: '四资产行情概览',
    description: '中国国债、信用利差、国债期货与美债核心指标一览',
    category: 'core',
    defaultVisible: true,
  },
  yield_chart: {
    id: 'yield_chart',
    title: '中国国债收益率',
    description: '期限曲线对比与 10Y 历史走势切换',
    category: 'core',
    defaultVisible: true,
  },
  top_news: {
    id: 'top_news',
    title: '市场资讯',
    description: '近 7 天推荐与最新要闻，附利多利空及关联因子标签',
    category: 'core',
    defaultVisible: true,
  },
  hot_factors: {
    id: 'hot_factors',
    title: '热门因子',
    description: '近 7 天 / 近 30 天高热驱动因子排行与关联新闻热度',
    category: 'core',
    defaultVisible: true,
  },
  forecast_summary: {
    id: 'forecast_summary',
    title: '债市预测',
    description: '中债 10Y 基准预测方向、核心摘要与 AI 解读入口',
    category: 'core',
    defaultVisible: true,
  },
  research_tools: {
    id: 'research_tools',
    title: '研究工具',
    description: '事件研究、策略、研报、政策、文件库等快捷入口',
    category: 'core',
    defaultVisible: true,
  },
  watchlist: {
    id: 'watchlist',
    title: '我的关注',
    description: '登录账号关注的新闻、因子与标的最近更新',
    category: 'personal',
    defaultVisible: false,
  },
  portfolio: {
    id: 'portfolio',
    title: '投资组合',
    description: '登录账号维护的研究组合与权重概览',
    category: 'personal',
    defaultVisible: false,
  },
  tasks: {
    id: 'tasks',
    title: '任务进度',
    description: '研报分析、新闻总结与政策解读最近任务状态',
    category: 'personal',
    defaultVisible: false,
  },
}

interface SizeConstraint {
  minW: number
  maxW: number
  minH: number
  maxH: number
}

export const HOME_COLUMNS: Record<HomeBreakpoint, number> = { desktop: 12, mobile: 4 }
export const HOME_MAX_Y = 1000
export const HOME_LAYOUT_STORAGE_KEY = 'bondsense.home.layout.v2'

export const HOME_WIDGET_CONSTRAINTS: Record<HomeWidgetId, Record<HomeBreakpoint, SizeConstraint>> = {
  market_snapshot: { desktop: { minW: 6, maxW: 12, minH: 2, maxH: 6 }, mobile: { minW: 4, maxW: 4, minH: 2, maxH: 6 } },
  yield_chart: { desktop: { minW: 4, maxW: 12, minH: 4, maxH: 10 }, mobile: { minW: 4, maxW: 4, minH: 4, maxH: 8 } },
  top_news: { desktop: { minW: 4, maxW: 12, minH: 4, maxH: 12 }, mobile: { minW: 4, maxW: 4, minH: 4, maxH: 10 } },
  hot_factors: { desktop: { minW: 4, maxW: 12, minH: 4, maxH: 12 }, mobile: { minW: 4, maxW: 4, minH: 4, maxH: 10 } },
  forecast_summary: { desktop: { minW: 4, maxW: 12, minH: 4, maxH: 10 }, mobile: { minW: 4, maxW: 4, minH: 4, maxH: 9 } },
  research_tools: { desktop: { minW: 3, maxW: 12, minH: 1, maxH: 6 }, mobile: { minW: 4, maxW: 4, minH: 2, maxH: 6 } },
  watchlist: { desktop: { minW: 4, maxW: 12, minH: 4, maxH: 10 }, mobile: { minW: 4, maxW: 4, minH: 4, maxH: 8 } },
  portfolio: { desktop: { minW: 4, maxW: 12, minH: 4, maxH: 10 }, mobile: { minW: 4, maxW: 4, minH: 4, maxH: 8 } },
  tasks: { desktop: { minW: 4, maxW: 12, minH: 4, maxH: 10 }, mobile: { minW: 4, maxW: 4, minH: 4, maxH: 8 } },
}

const DEFAULT_SINGLE_SIZES: Record<HomeWidgetId, { desktop: { w: number; h: number }; mobile: { w: number; h: number } }> = {
  market_snapshot: { desktop: { w: 12, h: 2 }, mobile: { w: 4, h: 4 } },
  yield_chart: { desktop: { w: 6, h: 5 }, mobile: { w: 4, h: 5 } },
  top_news: { desktop: { w: 6, h: 5 }, mobile: { w: 4, h: 5 } },
  hot_factors: { desktop: { w: 6, h: 6 }, mobile: { w: 4, h: 6 } },
  forecast_summary: { desktop: { w: 6, h: 6 }, mobile: { w: 4, h: 6 } },
  research_tools: { desktop: { w: 12, h: 2 }, mobile: { w: 4, h: 3 } },
  watchlist: { desktop: { w: 6, h: 5 }, mobile: { w: 4, h: 5 } },
  portfolio: { desktop: { w: 6, h: 5 }, mobile: { w: 4, h: 5 } },
  tasks: { desktop: { w: 6, h: 5 }, mobile: { w: 4, h: 5 } },
}

/* 默认平衡投研版：四资产条清爽舒展、曲线与资讯完整不裁切、重点放大热门因子与债市预测、底部研究工具自适应换行 */
const balancedDesktopItems: HomeLayoutItem[] = [
  { id: 'market_snapshot', x: 0, y: 0, w: 12, h: 2 },
  { id: 'yield_chart', x: 0, y: 2, w: 6, h: 5 },
  { id: 'top_news', x: 6, y: 2, w: 6, h: 5 },
  { id: 'hot_factors', x: 0, y: 7, w: 6, h: 6 },
  { id: 'forecast_summary', x: 6, y: 7, w: 6, h: 6 },
  { id: 'research_tools', x: 0, y: 13, w: 12, h: 2 },
]

const balancedMobileItems: HomeLayoutItem[] = [
  { id: 'market_snapshot', x: 0, y: 0, w: 4, h: 4 },
  { id: 'yield_chart', x: 0, y: 4, w: 4, h: 5 },
  { id: 'top_news', x: 0, y: 9, w: 4, h: 5 },
  { id: 'hot_factors', x: 0, y: 14, w: 4, h: 6 },
  { id: 'forecast_summary', x: 0, y: 20, w: 4, h: 6 },
  { id: 'research_tools', x: 0, y: 26, w: 4, h: 3 },
]

/* 因子与预测聚焦版：核心研判置顶 */
const factorsForecastDesktopItems: HomeLayoutItem[] = [
  { id: 'market_snapshot', x: 0, y: 0, w: 12, h: 2 },
  { id: 'hot_factors', x: 0, y: 2, w: 6, h: 6 },
  { id: 'forecast_summary', x: 6, y: 2, w: 6, h: 6 },
  { id: 'yield_chart', x: 0, y: 8, w: 6, h: 5 },
  { id: 'top_news', x: 6, y: 8, w: 6, h: 5 },
  { id: 'research_tools', x: 0, y: 13, w: 12, h: 2 },
]

/* 利率盯盘版：放大收益率曲线与四资产行情 */
const ratesTradingDesktopItems: HomeLayoutItem[] = [
  { id: 'market_snapshot', x: 0, y: 0, w: 12, h: 2 },
  { id: 'yield_chart', x: 0, y: 2, w: 7, h: 6 },
  { id: 'top_news', x: 7, y: 2, w: 5, h: 6 },
  { id: 'hot_factors', x: 0, y: 8, w: 6, h: 6 },
  { id: 'forecast_summary', x: 6, y: 8, w: 6, h: 6 },
  { id: 'research_tools', x: 0, y: 14, w: 12, h: 2 },
]

/* 全功能投研工作台：核心行情研判 + 个人关注与任务进度 */
const workbenchFullDesktopItems: HomeLayoutItem[] = [
  { id: 'market_snapshot', x: 0, y: 0, w: 12, h: 2 },
  { id: 'yield_chart', x: 0, y: 2, w: 6, h: 5 },
  { id: 'top_news', x: 6, y: 2, w: 6, h: 5 },
  { id: 'hot_factors', x: 0, y: 7, w: 6, h: 6 },
  { id: 'forecast_summary', x: 6, y: 7, w: 6, h: 6 },
  { id: 'watchlist', x: 0, y: 13, w: 6, h: 5 },
  { id: 'tasks', x: 6, y: 13, w: 6, h: 5 },
  { id: 'research_tools', x: 0, y: 18, w: 12, h: 2 },
]

const workbenchFullMobileItems: HomeLayoutItem[] = [
  ...balancedMobileItems,
  { id: 'watchlist', x: 0, y: 29, w: 4, h: 5 },
  { id: 'tasks', x: 0, y: 34, w: 4, h: 5 },
]

export const HOME_LAYOUT_PRESETS: ReadonlyArray<{ id: HomePresetId; name: string; description: string }> = [
  { id: 'balanced', name: '平衡投研版（默认）', description: '全模块舒展无裁切，重点突出热门因子与债市预测' },
  { id: 'factors_forecast', name: '因子预测聚焦版', description: '热门因子与债市预测置顶，直击每日核心研判' },
  { id: 'rates_trading', name: '利率盯盘版', description: '放大国债收益率曲线，紧盯利率与要闻变化' },
  { id: 'workbench_full', name: '全功能工作台', description: '叠加我的关注与工作流任务进度，一站式盯盘' },
]

function copyItems(items: HomeLayoutItem[]) {
  return items.map((item) => ({ ...item }))
}

export function cloneHomeLayout(config: HomeLayoutConfig): HomeLayoutConfig {
  return {
    schema_version: 2,
    layouts: {
      desktop: { items: copyItems(config.layouts.desktop.items) },
      mobile: { items: copyItems(config.layouts.mobile.items) },
    },
  }
}

export function createPresetHomeLayout(preset: HomePresetId): HomeLayoutConfig {
  const desktop =
    preset === 'factors_forecast'
      ? factorsForecastDesktopItems
      : preset === 'rates_trading'
        ? ratesTradingDesktopItems
        : preset === 'workbench_full'
          ? workbenchFullDesktopItems
          : balancedDesktopItems
  const mobile = preset === 'workbench_full' ? workbenchFullMobileItems : balancedMobileItems
  return {
    schema_version: 2,
    layouts: {
      desktop: { items: copyItems(desktop) },
      mobile: { items: copyItems(mobile) },
    },
  }
}

export function detectPresetId(config: HomeLayoutConfig): HomePresetId | null {
  for (const preset of HOME_LAYOUT_PRESETS) {
    const ref = createPresetHomeLayout(preset.id).layouts.desktop.items
    const cur = config.layouts.desktop.items
    if (ref.length !== cur.length) continue
    const same = ref.every((item) => {
      const match = cur.find((c) => c.id === item.id)
      return match && match.x === item.x && match.y === item.y && match.w === item.w && match.h === item.h
    })
    if (same) return preset.id
  }
  return null
}

export function createDefaultHomeLayout(): HomeLayoutConfig {
  return createPresetHomeLayout('balanced')
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function exactKeys(value: Record<string, unknown>, keys: string[]) {
  const actual = Object.keys(value).sort()
  return actual.length === keys.length && actual.every((key, index) => key === [...keys].sort()[index])
}

function rectanglesOverlap(a: HomeLayoutItem, b: HomeLayoutItem) {
  return a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y
}

function validItem(item: unknown, breakpoint: HomeBreakpoint): item is HomeLayoutItem {
  if (!isRecord(item) || !exactKeys(item, ['id', 'x', 'y', 'w', 'h'])) return false
  if (!HOME_WIDGET_IDS.includes(item.id as HomeWidgetId)) return false
  if (![item.x, item.y, item.w, item.h].every((value) => Number.isInteger(value))) return false
  const candidate: HomeLayoutItem = {
    id: item.id as HomeWidgetId,
    x: item.x as number,
    y: item.y as number,
    w: item.w as number,
    h: item.h as number,
  }
  if (candidate.x < 0 || candidate.y < 0 || candidate.y + candidate.h > HOME_MAX_Y) return false
  const limits = HOME_WIDGET_CONSTRAINTS[candidate.id][breakpoint]
  return (
    candidate.x + candidate.w <= HOME_COLUMNS[breakpoint] &&
    candidate.w >= limits.minW &&
    candidate.w <= limits.maxW &&
    candidate.h >= limits.minH &&
    candidate.h <= limits.maxH
  )
}

function validBreakpointItems(items: HomeLayoutItem[]) {
  const ids = new Set<HomeWidgetId>()
  for (let index = 0; index < items.length; index += 1) {
    const item = items[index]
    if (ids.has(item.id)) return false
    ids.add(item.id)
    if (items.slice(index + 1).some((other) => rectanglesOverlap(item, other))) return false
  }
  return true
}

export function isHomeLayoutConfig(value: unknown): value is HomeLayoutConfig {
  if (!isRecord(value) || !exactKeys(value, ['schema_version', 'layouts']) || value.schema_version !== 2) return false
  if (!isRecord(value.layouts) || !exactKeys(value.layouts, ['desktop', 'mobile'])) return false
  const { desktop, mobile } = value.layouts
  if (!isRecord(desktop) || !isRecord(mobile)) return false
  if (!exactKeys(desktop, ['items']) || !exactKeys(mobile, ['items'])) return false
  if (!Array.isArray(desktop.items) || !Array.isArray(mobile.items)) return false
  if (desktop.items.length === 0 || desktop.items.length > HOME_WIDGET_IDS.length) return false
  if (mobile.items.length === 0 || mobile.items.length > HOME_WIDGET_IDS.length) return false
  if (!desktop.items.every((item) => validItem(item, 'desktop'))) return false
  if (!mobile.items.every((item) => validItem(item, 'mobile'))) return false
  const desktopValid = desktop.items as HomeLayoutItem[]
  const mobileValid = mobile.items as HomeLayoutItem[]
  if (!validBreakpointItems(desktopValid) || !validBreakpointItems(mobileValid)) return false
  const desktopIds = desktopValid.map((item) => item.id).sort()
  const mobileIds = mobileValid.map((item) => item.id).sort()
  return desktopIds.length === mobileIds.length && desktopIds.every((id, index) => id === mobileIds[index])
}

export function visibleHomeWidgetIds(config: HomeLayoutConfig): HomeWidgetId[] {
  return config.layouts.desktop.items.map((item) => item.id)
}

function constrainItem(item: HomeLayoutItem, breakpoint: HomeBreakpoint): HomeLayoutItem {
  const limits = HOME_WIDGET_CONSTRAINTS[item.id][breakpoint]
  const columns = HOME_COLUMNS[breakpoint]
  const w = Math.min(limits.maxW, Math.max(limits.minW, Math.round(item.w)))
  const h = Math.min(limits.maxH, Math.max(limits.minH, Math.round(item.h)))
  const x = Math.min(columns - w, Math.max(0, Math.round(item.x)))
  const y = Math.min(HOME_MAX_Y - h, Math.max(0, Math.round(item.y)))
  return { ...item, x, y, w, h }
}

function reconcileItems(items: HomeLayoutItem[], breakpoint: HomeBreakpoint, priorityId?: HomeWidgetId) {
  const priority = items.find((item) => item.id === priorityId)
  const ordered = priority
    ? [priority, ...items.filter((item) => item.id !== priorityId).sort((a, b) => a.y - b.y || a.x - b.x)]
    : [...items].sort((a, b) => a.y - b.y || a.x - b.x)
  const placed: HomeLayoutItem[] = []
  for (const raw of ordered) {
    const item = constrainItem(raw, breakpoint)
    let guard = 0
    while (guard <= HOME_MAX_Y) {
      const collisions = placed.filter((other) => rectanglesOverlap(item, other))
      if (!collisions.length) break
      item.y = Math.max(...collisions.map((other) => other.y + other.h))
      guard += 1
    }
    if (item.y + item.h > HOME_MAX_Y || placed.some((other) => rectanglesOverlap(item, other))) return null
    placed.push(item)
  }
  return items.map((item) => placed.find((placedItem) => placedItem.id === item.id)!)
}

function updateBreakpoint(
  config: HomeLayoutConfig,
  breakpoint: HomeBreakpoint,
  items: HomeLayoutItem[],
): HomeLayoutConfig {
  const next = cloneHomeLayout(config)
  next.layouts[breakpoint].items = copyItems(items)
  return isHomeLayoutConfig(next) ? next : config
}

export function applyBreakpointLayout(
  config: HomeLayoutConfig,
  breakpoint: HomeBreakpoint,
  items: ReadonlyArray<{ i: string; x: number; y: number; w: number; h: number }>,
) {
  const mapped = items.map((item) => ({ id: item.i as HomeWidgetId, x: item.x, y: item.y, w: item.w, h: item.h }))
  const current = config.layouts[breakpoint].items
  const unchanged =
    current.length === mapped.length &&
    current.every((item, index) => {
      const next = mapped[index]
      return item.id === next.id && item.x === next.x && item.y === next.y && item.w === next.w && item.h === next.h
    })
  return unchanged ? config : updateBreakpoint(config, breakpoint, mapped)
}

export function addHomeWidget(config: HomeLayoutConfig, id: HomeWidgetId): HomeLayoutConfig {
  if (visibleHomeWidgetIds(config).includes(id)) return config
  const next = cloneHomeLayout(config)
  for (const breakpoint of ['desktop', 'mobile'] as const) {
    const size = DEFAULT_SINGLE_SIZES[id][breakpoint]
    const items = next.layouts[breakpoint].items
    const cols = HOME_COLUMNS[breakpoint]
    const maxY = items.reduce((bottom, item) => Math.max(bottom, item.y + item.h), 0)
    // 智能找最近可并排的空槽，避免两个半宽卡片竖着堆叠留下右侧大块留白
    let placed: HomeLayoutItem | null = null
    const candidateYs = Array.from(new Set([...items.map((item) => item.y), maxY])).sort((a, b) => a - b)
    for (const cy of candidateYs) {
      for (let cx = 0; cx <= cols - size.w; cx += 1) {
        const probe: HomeLayoutItem = { id, x: cx, y: cy, w: size.w, h: size.h }
        if (!items.some((other) => rectanglesOverlap(probe, other))) {
          placed = probe
          break
        }
      }
      if (placed) break
    }
    items.push(placed ?? { id, x: 0, y: maxY, w: size.w, h: size.h })
  }
  return isHomeLayoutConfig(next) ? next : config
}

export function removeHomeWidget(config: HomeLayoutConfig, id: HomeWidgetId): HomeLayoutConfig {
  if (config.layouts.desktop.items.length <= 1) return config
  const next = cloneHomeLayout(config)
  next.layouts.desktop.items = next.layouts.desktop.items.filter((item) => item.id !== id)
  next.layouts.mobile.items = next.layouts.mobile.items.filter((item) => item.id !== id)
  return isHomeLayoutConfig(next) ? next : config
}

export function moveHomeWidget(
  config: HomeLayoutConfig,
  breakpoint: HomeBreakpoint,
  id: HomeWidgetId,
  dx: number,
  dy: number,
): HomeLayoutConfig {
  const items = copyItems(config.layouts[breakpoint].items)
  const target = items.find((item) => item.id === id)
  if (!target) return config
  target.x += dx
  target.y += dy
  const resolved = reconcileItems(items, breakpoint, id)
  return resolved ? updateBreakpoint(config, breakpoint, resolved) : config
}

export function resizeHomeWidget(
  config: HomeLayoutConfig,
  breakpoint: HomeBreakpoint,
  id: HomeWidgetId,
  action: 'wider' | 'narrower' | 'taller' | 'shorter' | 'half' | 'full',
): HomeLayoutConfig {
  const items = copyItems(config.layouts[breakpoint].items)
  const target = items.find((item) => item.id === id)
  if (!target) return config
  const limits = HOME_WIDGET_CONSTRAINTS[id][breakpoint]
  if (action === 'wider') target.w += 1
  if (action === 'narrower') target.w -= 1
  if (action === 'taller') target.h += 1
  if (action === 'shorter') target.h -= 1
  if (action === 'half') {
    target.w = Math.max(limits.minW, Math.min(limits.maxW, 6))
    if (id === 'market_snapshot' && target.h < 4) target.h = 4
  }
  if (action === 'full') {
    target.x = 0
    target.w = limits.maxW
    if (id === 'market_snapshot' && target.h > 2) target.h = 2
  }
  const resolved = reconcileItems(items, breakpoint, id)
  return resolved ? updateBreakpoint(config, breakpoint, resolved) : config
}

export function loadLocalHomeLayout(): { config: HomeLayoutConfig; isCustom: boolean } {
  try {
    const raw = window.localStorage.getItem(HOME_LAYOUT_STORAGE_KEY)
    if (!raw) return { config: createDefaultHomeLayout(), isCustom: false }
    const parsed = JSON.parse(raw)
    if (isHomeLayoutConfig(parsed)) {
      return { config: parsed, isCustom: true }
    }
  } catch {
    // 忽略损坏的本地配置，回退默认布局
  }
  return { config: createDefaultHomeLayout(), isCustom: false }
}

export function saveLocalHomeLayout(config: HomeLayoutConfig): boolean {
  if (!isHomeLayoutConfig(config)) return false
  try {
    window.localStorage.setItem(HOME_LAYOUT_STORAGE_KEY, JSON.stringify(config))
    return true
  } catch {
    return false
  }
}

export function resetLocalHomeLayout(): HomeLayoutConfig {
  try {
    window.localStorage.removeItem(HOME_LAYOUT_STORAGE_KEY)
  } catch {
    // 忽略存储异常
  }
  return createDefaultHomeLayout()
}
