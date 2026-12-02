import { describe, expect, it } from 'vitest'
import {
  addHomeWidget,
  applyBreakpointLayout,
  cloneHomeLayout,
  createDefaultHomeLayout,
  HOME_MAX_Y,
  isHomeLayoutConfig,
  moveHomeWidget,
  removeHomeWidget,
  resizeHomeWidget,
  visibleHomeWidgetIds,
} from './homeLayout'

describe('homeLayout', () => {
  it('creates a valid, independent default layout', () => {
    const first = createDefaultHomeLayout()
    const second = cloneHomeLayout(first)
    expect(isHomeLayoutConfig(first)).toBe(true)
    expect(visibleHomeWidgetIds(first)).toHaveLength(7)
    second.layouts.desktop.items[0].x = 1
    expect(first.layouts.desktop.items[0].x).toBe(0)
  })

  it('supports a deliberately empty dashboard', () => {
    const empty = createDefaultHomeLayout()
    empty.layouts.desktop.items = []
    empty.layouts.mobile.items = []
    expect(isHomeLayoutConfig(empty)).toBe(true)
  })

  it('rejects unsupported versions, unknown widgets and extra fields', () => {
    expect(isHomeLayoutConfig({ ...createDefaultHomeLayout(), schema_version: 2 })).toBe(false)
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

  it('removes and restores a widget in both breakpoints', () => {
    const initial = createDefaultHomeLayout()
    const removed = removeHomeWidget(initial, 'watchlist')
    expect(visibleHomeWidgetIds(removed)).not.toContain('watchlist')
    expect(removed.layouts.mobile.items.some((item) => item.id === 'watchlist')).toBe(false)
    const restored = addHomeWidget(removed, 'watchlist')
    expect(isHomeLayoutConfig(restored)).toBe(true)
    expect(visibleHomeWidgetIds(restored)).toContain('watchlist')
    expect(restored.layouts.mobile.items.some((item) => item.id === 'watchlist')).toBe(true)
  })

  it('resolves keyboard movement collisions without overlaps', () => {
    const initial = createDefaultHomeLayout()
    const moved = moveHomeWidget(initial, 'desktop', 'forecast_summary', 0, -7)
    expect(moved).not.toBe(initial)
    expect(isHomeLayoutConfig(moved)).toBe(true)
    const item = moved.layouts.desktop.items.find((row) => row.id === 'forecast_summary')!
    expect(item.y).toBe(4)
  })

  it('clamps resize actions to registered dimensions', () => {
    const initial = createDefaultHomeLayout()
    const narrower = resizeHomeWidget(initial, 'desktop', 'market_snapshot', 'narrower')
    expect(narrower.layouts.desktop.items[0].w).toBe(11)
    let current = narrower
    for (let index = 0; index < 20; index += 1) current = resizeHomeWidget(current, 'desktop', 'market_snapshot', 'narrower')
    expect(current.layouts.desktop.items[0].w).toBe(6)
    expect(isHomeLayoutConfig(current)).toBe(true)
  })

  it('accepts only valid grid-library payloads', () => {
    const initial = createDefaultHomeLayout()
    const items = initial.layouts.desktop.items.map((item) => ({
      i: item.id,
      x: item.x,
      y: item.y,
      w: item.id === 'market_snapshot' ? 11 : item.w,
      h: item.h,
      extra: 'not persisted',
    }))
    const applied = applyBreakpointLayout(initial, 'desktop', items)
    expect(applied).not.toBe(initial)
    expect(isHomeLayoutConfig(applied)).toBe(true)
    expect(Object.keys(applied.layouts.desktop.items[0])).toEqual(['id', 'x', 'y', 'w', 'h'])
  })
})
