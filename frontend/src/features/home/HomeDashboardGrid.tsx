import type { CSSProperties } from 'react'
import ReactGridLayout, { useContainerWidth, verticalCompactor, type Layout } from 'react-grid-layout'
import 'react-grid-layout/css/styles.css'
import 'react-resizable/css/styles.css'
import {
  HOME_COLUMNS,
  HOME_WIDGET_CONSTRAINTS,
  type HomeBreakpoint,
  type HomeLayoutConfig,
  type HomeLayoutItem,
  type HomeWidgetId,
} from './homeLayout'
import { HomeWidgetFrame } from './HomeWidgetFrame'

type MoveHandler = (id: HomeWidgetId, dx: number, dy: number) => void
type ResizeHandler = (id: HomeWidgetId, action: 'wider' | 'narrower' | 'taller' | 'shorter') => void

interface GridProps {
  config: HomeLayoutConfig
  breakpoint: HomeBreakpoint
  editing: boolean
  onMove: MoveHandler
  onResize: ResizeHandler
  onRemove: (id: HomeWidgetId) => void
  onApplyLayout: (items: Layout) => void
  onEmptyEdit: () => void
}

function Widget({
  item,
  breakpoint,
  editing,
  dragEnabled,
  onMove,
  onResize,
  onRemove,
}: {
  item: HomeLayoutItem
  breakpoint: HomeBreakpoint
  editing: boolean
  dragEnabled: boolean
  onMove: MoveHandler
  onResize: ResizeHandler
  onRemove: (id: HomeWidgetId) => void
}) {
  return (
    <section className="home-widget-card" data-home-widget={item.id} data-grid-id={item.id} tabIndex={-1}>
      <HomeWidgetFrame
        id={item.id}
        breakpoint={breakpoint}
        editing={editing}
        dragEnabled={dragEnabled}
        onMove={onMove}
        onResize={onResize}
        onRemove={onRemove}
      />
    </section>
  )
}

function CssFallbackGrid(props: GridProps) {
  const { config, breakpoint, editing, onMove, onResize, onRemove, onEmptyEdit } = props
  const items = [...config.layouts[breakpoint].items].sort((a, b) => a.y - b.y || a.x - b.x)
  return (
    <div className={`home-dashboard-grid is-${breakpoint} ${editing ? 'is-editing' : ''}`}>
      {items.map((item) => {
        const style: CSSProperties = { gridColumn: `span ${item.w}`, height: `${item.h * 88}px` }
        return (
          <div key={item.id} style={style} className="home-css-grid-item">
            <Widget
              item={item}
              breakpoint={breakpoint}
              editing={editing}
              dragEnabled={false}
              onMove={onMove}
              onResize={onResize}
              onRemove={onRemove}
            />
          </div>
        )
      })}
    </div>
  )
}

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

export function HomeDashboardGrid(props: GridProps) {
  const { config, breakpoint, editing, onMove, onResize, onRemove, onApplyLayout, onEmptyEdit } = props
  const { width, containerRef, mounted } = useContainerWidth({ initialWidth: 1280, measureBeforeMount: true })
  const supportsGrid = typeof ResizeObserver !== 'undefined'
  const items = config.layouts[breakpoint].items

  if (!items.length) {
    return (
      <div className="home-empty-dashboard">
        <h2>工作台还没有卡片</h2>
        <p>进入自定义模式，从七类真实研究卡片中选择需要的内容。</p>
        <button type="button" onClick={onEmptyEdit}>
          添加卡片
        </button>
      </div>
    )
  }

  return (
    <div ref={containerRef} className="home-grid-measure">
      {!supportsGrid ? (
        <CssFallbackGrid {...props} />
      ) : !mounted ? (
        <div className="home-grid-loading" role="status">
          正在测量工作台宽度…
        </div>
      ) : (
        <ReactGridLayout
          key={breakpoint}
          className={`home-rgl-grid is-${breakpoint} ${editing ? 'is-editing' : ''}`}
          width={width}
          layout={toGridLayout(items, breakpoint)}
          gridConfig={{
            cols: HOME_COLUMNS[breakpoint],
            rowHeight: 72,
            margin: [14, 14],
            containerPadding: [0, 0],
            maxRows: 1000,
          }}
          dragConfig={{
            enabled: editing,
            handle: '.home-drag-handle',
            cancel: '.home-widget-edit-controls, a, button, input, textarea',
            allowMobileScroll: !editing,
          }}
          resizeConfig={{ enabled: editing, handles: ['se'] }}
          compactor={verticalCompactor}
          autoSize
          onLayoutChange={(layout) => {
            if (editing) onApplyLayout(layout)
          }}
        >
          {items.map((item) => (
            <div key={item.id} className="home-rgl-item" data-rgl-item={item.id}>
              <Widget
                item={item}
                breakpoint={breakpoint}
                editing={editing}
                dragEnabled={editing}
                onMove={onMove}
                onResize={onResize}
                onRemove={onRemove}
              />
            </div>
          ))}
        </ReactGridLayout>
      )}
    </div>
  )
}
