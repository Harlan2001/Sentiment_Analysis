import type { HomeBreakpoint, HomeWidgetId } from './homeLayout'
import { HOME_WIDGET_REGISTRY } from './homeWidgets'

export function HomeWidgetFrame({ id, breakpoint, editing, dragEnabled = false, onMove, onResize, onRemove }: {
  id: HomeWidgetId
  breakpoint: HomeBreakpoint
  editing: boolean
  dragEnabled?: boolean
  onMove: (id: HomeWidgetId, dx: number, dy: number) => void
  onResize: (id: HomeWidgetId, action: 'wider' | 'narrower' | 'taller' | 'shorter') => void
  onRemove: (id: HomeWidgetId) => void
}) {
  const { title, description, Component } = HOME_WIDGET_REGISTRY[id]
  return (
    <>
      <header className="home-widget-header">
        <div className="home-widget-heading">
          {editing && dragEnabled && <span className="home-drag-handle" aria-label="拖拽移动卡片" title="拖拽移动卡片">⠿</span>}
          <div><h2>{title}</h2><p>{description}</p></div>
        </div>
        {editing && (
          <div className="home-widget-edit-controls" aria-label={`${title}布局操作`}>
            <button type="button" onClick={() => onMove(id, 0, -1)} title="上移" aria-label={`${title}上移`}>↑</button>
            <button type="button" onClick={() => onMove(id, 0, 1)} title="下移" aria-label={`${title}下移`}>↓</button>
            {breakpoint === 'desktop' && <>
              <button type="button" onClick={() => onMove(id, -1, 0)} title="左移" aria-label={`${title}左移`}>←</button>
              <button type="button" onClick={() => onMove(id, 1, 0)} title="右移" aria-label={`${title}右移`}>→</button>
            </>}
            <button type="button" onClick={() => onResize(id, 'narrower')} title="缩窄" aria-label={`${title}缩窄`}>↤</button>
            <button type="button" onClick={() => onResize(id, 'wider')} title="加宽" aria-label={`${title}加宽`}>↦</button>
            <button type="button" onClick={() => onResize(id, 'shorter')} title="降低高度" aria-label={`${title}降低高度`}>−</button>
            <button type="button" onClick={() => onResize(id, 'taller')} title="增加高度" aria-label={`${title}增加高度`}>＋</button>
            <button type="button" className="danger" onClick={() => onRemove(id)} aria-label={`隐藏${title}`}>隐藏</button>
          </div>
        )}
      </header>
      <div className="home-widget-content" inert={editing}>
        <Component />
      </div>
    </>
  )
}
