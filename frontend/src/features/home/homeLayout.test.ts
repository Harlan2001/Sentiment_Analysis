import { beforeEach, describe, expect, it } from 'vitest'
import {
  HOME_LAYOUT_STORAGE_KEY,
  HOME_MAX_Y,
  addHomeWidget,
  applyBreakpointLayout,
  cloneHomeLayout,
  createDefaultHomeLayout,
  createPresetHomeLayout,
  isHomeLayoutConfig,
  loadLocalHomeLayout,
  moveHomeWidget,
  removeHomeWidget,
  resetLocalHomeLayout,
  resizeHomeWidget,
  saveLocalHomeLayout,
  visibleHomeWidgetIds,
} from './homeLayout'

describe('homeLayout', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  it('creates a valid balanced default layout that enlarges factors and forecast over market and news', () => {
    const first = createDefaultHomeLayout()
    const second = cloneHomeLayout(first)
    expect(isHomeLayoutConfig(first)).toBe(true)
    expect(visibleHomeWidgetIds(first)).toEqual([
      'market_snapshot',
      'yield_chart',
      'top_news',
      'hot_factors',
      'forecast_summary',
      'research_tools',
    ])
    const desktop = Object.fromEntries(first.layouts.desktop.items.map((item) => [item.id, item]))
    expect(desktop.hot_factors.h).toBeGreaterThan(desktop.yield_chart.h)
    expect(desktop.forecast_summary.h).toBeGreaterThan(desktop.top_news.h)
    expect(desktop.hot_factors.w + desktop.forecast_summary.w).toBe(12)
    expect(desktop.research_tools).toMatchObject({ w: 12, h: 2 })
    second.layouts.desktop.items[0].x = 1
    expect(first.layouts.desktop.items[0].x).toBe(0)
  })

  it('supports presets and rejects unsupported versions, empty boards, unknown widgets and extra fields', () => {
    expect(isHomeLayoutConfig(createPresetHomeLayout('factors_forecast'))).toBe(true)
    expect(isHomeLayoutConfig(createPresetHomeLayout('rates_trading'))).toBe(true)
    expect(isHomeLayoutConfig(createPresetHomeLayout('workbench_full'))).toBe(true)

    expect(isHomeLayoutConfig({ ...createDefaultHomeLayout(), schema_version: 1 })).toBe(false)

    const empty = createDefaultHomeLayout()
    empty.layouts.desktop.items = []
    empty.layouts.mobile.items = []
    expect(isHomeLayoutConfig(empty)).toBe(false)

    const unknown = createDefaultHomeLayout()
    unknown.layouts.desktop.items[0].id = 'injected' as never
    unknown.layouts.mobile.items[0].id = 'injected' as never
    expect(isHomeLayoutConfig(unknown)).toBe(false)

    const extra = createDefaultHomeLayout() as unknown as Record<string, unknown>
    extra.script = '<script>'
    expect(isHomeLayoutConfig(extra)).toBe(false)
  })

  it('rejects overlap, out-of-range coordinates and mismatched visibility', () => {
    const overlap = createDefaultHomeLayout()
    overlap.layouts.desktop.items[1].x = 0
    overlap.layouts.desktop.items[1].y = 0
    expect(isHomeLayoutConfig(overlap)).toBe(false)

    const outside = createDefaultHomeLayout()
    outside.layouts.mobile.items[0].x = 1
    expect(isHomeLayoutConfig(outside)).toBe(false)

    const mismatch = createDefaultHomeLayout()
    mismatch.layouts.mobile.items.pop()
    expect(isHomeLayoutConfig(mismatch)).toBe(false)
  })

  it('rejects non-integer geometry and excessive page height', () => {
    const fractional = createDefaultHomeLayout()
    fractional.layouts.desktop.items[0].x = 0.5
    expect(isHomeLayoutConfig(fractional)).toBe(false)

    const excessive = createDefaultHomeLayout()
    excessive.layouts.desktop.items[0].y = HOME_MAX_Y
    expect(isHomeLayoutConfig(excessive)).toBe(false)
  })

  it('adds optional personal widgets and removes/restores widgets across both breakpoints', () => {
    const initial = createDefaultHomeLayout()
    const withWatch = addHomeWidget(initial, 'watchlist')
    expect(isHomeLayoutConfig(withWatch)).toBe(true)
    expect(visibleHomeWidgetIds(withWatch)).toContain('watchlist')
    expect(withWatch.layouts.mobile.items.some((item) => item.id === 'watchlist')).toBe(true)

    const removed = removeHomeWidget(withWatch, 'watchlist')
    expect(visibleHomeWidgetIds(removed)).not.toContain('watchlist')
    expect(removed.layouts.mobile.items.some((item) => item.id === 'watchlist')).toBe(false)
  })

  it('resolves movement collisions, clamps resizes, and persists locally', () => {
    const initial = createDefaultHomeLayout()
    const moved = moveHomeWidget(initial, 'desktop', 'forecast_summary', 0, -4)
    expect(moved).not.toBe(initial)
    expect(isHomeLayoutConfig(moved)).toBe(true)

    let current = initial
    for (let index = 0; index < 20; index += 1) {
      current = resizeHomeWidget(current, 'desktop', 'market_snapshot', 'narrower')
    }
    expect(current.layouts.desktop.items[0].w).toBe(6)
    expect(isHomeLayoutConfig(current)).toBe(true)

    const items = initial.layouts.desktop.items.map((item) => ({
      i: item.id,
      x: item.x,
      y: item.y,
      w: item.id === 'market_snapshot' ? 11 : item.w,
      h: item.h,
      extra: 'not persisted',
    }))
    const applied = applyBreakpointLayout(initial, 'desktop', items)
    expect(isHomeLayoutConfig(applied)).toBe(true)
    expect(Object.keys(applied.layouts.desktop.items[0])).toEqual(['id', 'x', 'y', 'w', 'h'])

    expect(saveLocalHomeLayout(applied)).toBe(true)
    expect(window.localStorage.getItem(HOME_LAYOUT_STORAGE_KEY)).toBeTruthy()
    expect(loadLocalHomeLayout().isCustom).toBe(true)
    expect(loadLocalHomeLayout().config.layouts.desktop.items[0].w).toBe(11)

    const reset = resetLocalHomeLayout()
    expect(reset.layouts.desktop.items[0].w).toBe(12)
    expect(loadLocalHomeLayout().isCustom).toBe(false)
  })
})
