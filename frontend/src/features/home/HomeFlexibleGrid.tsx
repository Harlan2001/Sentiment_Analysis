import type { CSSProperties, ReactNode } from 'react'
import ReactGridLayout, { useContainerWidth, verticalCompactor, type Layout } from 'react-grid-layout'
import 'react-grid-layout/css/styles.css'
import 'react-resizable/css/styles.css'
import { useAppearance } from '@/contexts/AppearanceContext'
import {
  HOME_COLUMNS,
  HOME_WIDGET_CATALOG,
  HOME_WIDGET_CONSTRAINTS,
  type HomeBreakpoint,
  type HomeLayoutConfig,
  type HomeLayoutItem,
  type HomeWidgetId,
} from './homeLayout'

interface FlexibleGridProps {
  config: HomeLayoutConfig
  breakpoint: HomeBreakpoint
  editing: boolean
  renderWidget: (item: HomeLayoutItem) => ReactNode
  onApplyLayout: (items: Layout) => void
  onRemove: (id: HomeWidgetId) => void
  onQuickResize?: (id: HomeWidgetId, action: 'taller' | 'shorter' | 'half' | 'full') => void
}

const GRID_MARGIN: [number, number] = [12, 12]

function toGridLayout(items: HomeLayoutItem[], breakpoint: HomeBreakpoint): Layout {
  return items.map((item) => {
    const limits = HOME_WIDGET_CONSTRAINTS[item.id][breakpoint]
    return {
      i: item.id,
      x: item.x,
      y: item.y,
      w: item.w,
      h: item.h,
      minW: limits.minW,
      maxW: limits.maxW,
      minH: limits.minH,
      maxH: limits.maxH,
    }
  })
}

function GridItemShell({
  item,
  breakpoint,
  editing,
  canRemove,
  onRemove,
  onQuickResize,
  children,
}: {
  item: HomeLayoutItem
  breakpoint: HomeBreakpoint
  editing: boolean
  canRemove: boolean
  onRemove: (id: HomeWidgetId) => void
  onQuickResize?: (id: HomeWidgetId, action: 'taller' | 'shorter' | 'half' | 'full') => void
  children: ReactNode
}) {
  const meta = HOME_WIDGET_CATALOG[item.id]
  const limits = HOME_WIDGET_CONSTRAINTS[item.id][breakpoint]
  const canToggleSpan = breakpoint === 'desktop' && limits.minW <= 6 && limits.maxW === 12
  const isFullWidth = item.w >= 12
  return (
    <div
      className={`home-flexible-item${editing ? ' is-editing' : ''}`}
      data-home-widget={item.id}
      data-widget-w={item.w}
      data-widget-h={item.h}
    >
      {editing && (
        <div className="home-drag-handle" aria-label={`拖动调整${meta.title}`}>
          <span className="home-drag-grip" aria-hidden="true">⋮⋮</span>
          <span className="home-drag-label">{meta.title}</span>
          <span className="home-drag-size">{item.w}×{item.h}</span>
          {onQuickResize && (
            <span className="home-drag-quick-actions" onMouseDown={(e) => e.stopPropagation()}>
              {canToggleSpan && (
                <button
                  type="button"
                  className="home-widget-step-btn"
                  title={isFullWidth ? '切换为半宽 (6列)' : '切换为通栏 (12列)'}
                  aria-label={isFullWidth ? `将${meta.title}切换为半宽` : `将${meta.title}切换为通栏`}
                  onClick={(e) => {
                    e.stopPropagation()
                    onQuickResize(item.id, isFullWidth ? 'half' : 'full')
                  }}
                >
                  {isFullWidth ? '半宽' : '通栏'}
                </button>
              )}
              <button
                type="button"
                className="home-widget-step-btn"
                disabled={item.h <= limits.minH}
                title="降低高度"
                aria-label={`降低${meta.title}高度`}
                onClick={(e) => {
                  e.stopPropagation()
                  onQuickResize(item.id, 'shorter')
                }}
              >
                −
              </button>
              <button
                type="button"
                className="home-widget-step-btn"
                disabled={item.h >= limits.maxH}
                title="增加高度"
                aria-label={`增加${meta.title}高度`}
                onClick={(e) => {
                  e.stopPropagation()
                  onQuickResize(item.id, 'taller')
                }}
              >
                +
              </button>
            </span>
          )}
          <button
            type="button"
            className="home-widget-remove-btn"
            disabled={!canRemove}
            title={canRemove ? `移除${meta.title}` : '至少保留 1 个模块'}
            aria-label={`移除${meta.title}`}
            onMouseDown={(e) => e.stopPropagation()}
            onClick={(e) => {
              e.stopPropagation()
              onRemove(item.id)
            }}
          >
            ×
          </button>
        </div>
      )}
      <div className="home-flexible-content">{children}</div>
    </div>
  )
}

function CssFallbackGrid({
  config,
  breakpoint,
  editing,
  renderWidget,
  onRemove,
  onQuickResize,
  rowHeight,
}: FlexibleGridProps & { rowHeight: number }) {
  const items = [...config.layouts[breakpoint].items].sort((a, b) => a.y - b.y || a.x - b.x)
  const canRemove = items.length > 1
  return (
    <div className={`home-fallback-grid is-${breakpoint}${editing ? ' is-editing' : ''}`}>
      {items.map((item) => {
        const minHeight = item.h * rowHeight + Math.max(0, item.h - 1) * GRID_MARGIN[1]
        const style: CSSProperties = {
          gridColumn: `span ${item.w}`,
          minHeight: `${minHeight}px`,
        }
        return (
          <div key={item.id} style={style} className="home-fallback-cell" data-rgl-item={item.id}>
            <GridItemShell
              item={item}
              breakpoint={breakpoint}
              editing={editing}
              canRemove={canRemove}
              onRemove={onRemove}
              onQuickResize={onQuickResize}
            >
              {renderWidget(item)}
            </GridItemShell>
          </div>
        )
      })}
    </div>
  )
}

export function HomeFlexibleGrid(props: FlexibleGridProps) {
  const { config, breakpoint, editing, renderWidget, onApplyLayout, onRemove, onQuickResize } = props
  const { fontScale } = useAppearance()
  const rowHeight = fontScale === 'large' ? 54 : 48
  const { width, containerRef, mounted } = useContainerWidth({ initialWidth: 1280, measureBeforeMount: true })
  const supportsGrid = typeof ResizeObserver !== 'undefined'
  const items = config.layouts[breakpoint].items
  const canRemove = items.length > 1

  return (
    <div ref={containerRef} className={`home-grid-measure${editing ? ' is-editing' : ''}`}>
      {!supportsGrid || !mounted ? (
        <CssFallbackGrid {...props} rowHeight={rowHeight} />
      ) : (
        <ReactGridLayout
          key={`${breakpoint}-${rowHeight}`}
          className={`home-rgl-grid is-${breakpoint}${editing ? ' is-editing' : ''}`}
          width={width}
          layout={toGridLayout(items, breakpoint)}
          gridConfig={{
            cols: HOME_COLUMNS[breakpoint],
            rowHeight,
            margin: GRID_MARGIN,
            containerPadding: [0, 0],
            maxRows: 1000,
          }}
          dragConfig={{
            enabled: editing,
            handle: '.home-drag-handle',
            cancel: '.home-widget-remove-btn, .home-widget-step-btn, .home-drag-quick-actions, a, button, input, textarea',
            allowMobileScroll: !editing,
          }}
          resizeConfig={{ enabled: editing, handles: ['e', 's', 'se'] }}
          compactor={verticalCompactor}
          autoSize
          onLayoutChange={(layout) => {
            if (editing) onApplyLayout(layout)
          }}
        >
          {items.map((item) => (
            <div key={item.id} className="home-rgl-item" data-rgl-item={item.id}>
              <GridItemShell
                item={item}
                breakpoint={breakpoint}
                editing={editing}
                canRemove={canRemove}
                onRemove={onRemove}
                onQuickResize={onQuickResize}
              >
                {renderWidget(item)}
              </GridItemShell>
            </div>
          ))}
        </ReactGridLayout>
      )}
    </div>
  )
}
