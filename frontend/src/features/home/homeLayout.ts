export const HOME_WIDGET_IDS = [
  'market_snapshot',
  'top_news',
  'research_rankings',
  'forecast_summary',
  'watchlist',
  'portfolio',
  'tasks',
] as const

export type HomeWidgetId = typeof HOME_WIDGET_IDS[number]
export type HomeBreakpoint = 'desktop' | 'mobile'

export interface HomeLayoutItem {
  id: HomeWidgetId
  x: number
  y: number
  w: number
  h: number
}

export interface HomeLayoutConfig {
  schema_version: 1
  layouts: Record<HomeBreakpoint, { items: HomeLayoutItem[] }>
}

interface SizeConstraint { minW: number; maxW: number; minH: number; maxH: number }

export const HOME_COLUMNS: Record<HomeBreakpoint, number> = { desktop: 12, mobile: 4 }
export const HOME_MAX_Y = 1000

const wide = { minW: 6, maxW: 12, minH: 3, maxH: 6 }
const content = { minW: 4, maxW: 12, minH: 4, maxH: 10 }
const summary = { minW: 4, maxW: 12, minH: 3, maxH: 8 }
const personal = { minW: 3, maxW: 12, minH: 3, maxH: 8 }
const mobileMarket = { minW: 2, maxW: 4, minH: 3, maxH: 6 }
const mobileContent = { minW: 2, maxW: 4, minH: 4, maxH: 10 }
const mobileSummary = { minW: 2, maxW: 4, minH: 3, maxH: 8 }

export const HOME_WIDGET_CONSTRAINTS: Record<HomeWidgetId, Record<HomeBreakpoint, SizeConstraint>> = {
  market_snapshot: { desktop: wide, mobile: mobileMarket },
  top_news: { desktop: content, mobile: mobileContent },
  research_rankings: { desktop: content, mobile: mobileContent },
  forecast_summary: { desktop: summary, mobile: mobileSummary },
  watchlist: { desktop: personal, mobile: mobileSummary },
  portfolio: { desktop: personal, mobile: mobileSummary },
  tasks: { desktop: personal, mobile: mobileSummary },
}

const desktopItems: HomeLayoutItem[] = [
  { id: 'market_snapshot', x: 0, y: 0, w: 12, h: 4 },
  { id: 'top_news', x: 0, y: 4, w: 8, h: 7 },
  { id: 'research_rankings', x: 8, y: 4, w: 4, h: 7 },
  { id: 'forecast_summary', x: 0, y: 11, w: 6, h: 5 },
  { id: 'watchlist', x: 6, y: 11, w: 6, h: 5 },
  { id: 'portfolio', x: 0, y: 16, w: 6, h: 5 },
  { id: 'tasks', x: 6, y: 16, w: 6, h: 5 },
]

const mobileItems: HomeLayoutItem[] = [
  { id: 'market_snapshot', x: 0, y: 0, w: 4, h: 4 },
  { id: 'top_news', x: 0, y: 4, w: 4, h: 7 },
  { id: 'research_rankings', x: 0, y: 11, w: 4, h: 7 },
  { id: 'forecast_summary', x: 0, y: 18, w: 4, h: 5 },
  { id: 'watchlist', x: 0, y: 23, w: 4, h: 5 },
  { id: 'portfolio', x: 0, y: 28, w: 4, h: 5 },
  { id: 'tasks', x: 0, y: 33, w: 4, h: 5 },
]

function copyItems(items: HomeLayoutItem[]) {
  return items.map((item) => ({ ...item }))
}

export function cloneHomeLayout(config: HomeLayoutConfig): HomeLayoutConfig {
  return {
    schema_version: 1,
    layouts: {
      desktop: { items: copyItems(config.layouts.desktop.items) },
      mobile: { items: copyItems(config.layouts.mobile.items) },
    },
  }
}

export function createDefaultHomeLayout(): HomeLayoutConfig {
  return {
    schema_version: 1,
    layouts: {
      desktop: { items: copyItems(desktopItems) },
      mobile: { items: copyItems(mobileItems) },
    },
  }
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
  return candidate.x + candidate.w <= HOME_COLUMNS[breakpoint]
    && candidate.w >= limits.minW && candidate.w <= limits.maxW
    && candidate.h >= limits.minH && candidate.h <= limits.maxH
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
  if (!isRecord(value) || !exactKeys(value, ['schema_version', 'layouts']) || value.schema_version !== 1) return false
  if (!isRecord(value.layouts) || !exactKeys(value.layouts, ['desktop', 'mobile'])) return false
  const { desktop, mobile } = value.layouts
  if (!isRecord(desktop) || !isRecord(mobile)) return false
  if (!exactKeys(desktop, ['items']) || !exactKeys(mobile, ['items'])) return false
  if (!Array.isArray(desktop.items) || !Array.isArray(mobile.items)) return false
  if (desktop.items.length > HOME_WIDGET_IDS.length || mobile.items.length > HOME_WIDGET_IDS.length) return false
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

/** Apply the grid library's already collision-resolved layout without trusting extra fields. */
export function applyBreakpointLayout(
  config: HomeLayoutConfig,
  breakpoint: HomeBreakpoint,
  items: ReadonlyArray<{ i: string; x: number; y: number; w: number; h: number }>,
) {
  const mapped = items.map((item) => ({ id: item.i as HomeWidgetId, x: item.x, y: item.y, w: item.w, h: item.h }))
  const current = config.layouts[breakpoint].items
  const unchanged = current.length === mapped.length && current.every((item, index) => {
    const next = mapped[index]
    return item.id === next.id && item.x === next.x && item.y === next.y && item.w === next.w && item.h === next.h
  })
  return unchanged ? config : updateBreakpoint(config, breakpoint, mapped)
}

export function addHomeWidget(config: HomeLayoutConfig, id: HomeWidgetId): HomeLayoutConfig {
  if (visibleHomeWidgetIds(config).includes(id)) return config
  const next = cloneHomeLayout(config)
  for (const breakpoint of ['desktop', 'mobile'] as const) {
    const defaults = breakpoint === 'desktop' ? desktopItems : mobileItems
    const defaultItem = defaults.find((item) => item.id === id)!
    const items = next.layouts[breakpoint].items
    const y = items.reduce((bottom, item) => Math.max(bottom, item.y + item.h), 0)
    items.push({ ...defaultItem, x: 0, y })
  }
  return isHomeLayoutConfig(next) ? next : config
}

export function removeHomeWidget(config: HomeLayoutConfig, id: HomeWidgetId): HomeLayoutConfig {
  const next = cloneHomeLayout(config)
  next.layouts.desktop.items = next.layouts.desktop.items.filter((item) => item.id !== id)
  next.layouts.mobile.items = next.layouts.mobile.items.filter((item) => item.id !== id)
  return next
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
  action: 'wider' | 'narrower' | 'taller' | 'shorter',
): HomeLayoutConfig {
  const items = copyItems(config.layouts[breakpoint].items)
  const target = items.find((item) => item.id === id)
  if (!target) return config
  if (action === 'wider') target.w += 1
  if (action === 'narrower') target.w -= 1
  if (action === 'taller') target.h += 1
  if (action === 'shorter') target.h -= 1
  const resolved = reconcileItems(items, breakpoint, id)
  return resolved ? updateBreakpoint(config, breakpoint, resolved) : config
}
