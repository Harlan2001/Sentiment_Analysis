import { useState } from 'react'
import { Link } from 'react-router-dom'
import { HomeDashboardGrid } from './HomeDashboardGrid'
import { HomeGuide } from './HomeGuide'
import { HOME_WIDGET_REGISTRY } from './homeWidgets'
import {
  HOME_WIDGET_IDS,
  addHomeWidget,
  applyBreakpointLayout,
  moveHomeWidget,
  removeHomeWidget,
  resizeHomeWidget,
  visibleHomeWidgetIds,
  type HomeWidgetId,
} from './homeLayout'
import { useHomeBreakpoint } from './useHomeBreakpoint'
import { useHomeLayout } from './useHomeLayout'
import './home.css'

type ResizeAction = 'wider' | 'narrower' | 'taller' | 'shorter'

const PATH_STEPS: Array<{ id: HomeWidgetId; label: string; detail: string }> = [
  { id: 'market_snapshot', label: '发现变化', detail: '看最近有效市场快照' },
  { id: 'top_news', label: '查看证据', detail: '读重点新闻与原始影响' },
  { id: 'research_rankings', label: '深入研究', detail: '下钻因子、证据或个人任务' },
]

export function HomePage() {
  const layout = useHomeLayout()
  const breakpoint = useHomeBreakpoint()
  const [guideRequest, setGuideRequest] = useState(0)
  const visibleIds = visibleHomeWidgetIds(layout.config)
  const missingIds = HOME_WIDGET_IDS.filter((id) => !visibleIds.includes(id))

  function focusWidget(id: HomeWidgetId) {
    const element = document.querySelector(`[data-home-widget="${id}"]`)
    if (element instanceof HTMLElement) {
      const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
      element.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'center' })
      element.focus({ preventScroll: true })
    }
  }

  return (
    <section className="home-page research-home">
      <header className="home-hero">
        <div>
          <p className="home-hero-kicker">研究工作台</p>
          <h1>今天，从哪里开始研究？</h1>
          <p>从真实市场与新闻出发，逐步进入证据、因子和个人研究。</p>
        </div>
        <div className="home-hero-actions">
          <Link to="/market" className="home-secondary-action">完整新闻流</Link>
          <button type="button" className="home-secondary-action" disabled={layout.editing} onClick={() => setGuideRequest((value) => value + 1)}>使用引导</button>
          {!layout.editing && <button
            type="button"
            className="home-primary-action"
            onClick={layout.beginEdit}
            disabled={!layout.requiresLogin && (!layout.canEdit || layout.isLoading)}
          >
            {layout.requiresLogin ? '登录后自定义' : '自定义工作台'}
          </button>}
        </div>
      </header>

      <ol className="home-research-path" aria-label="递进研究路径">
        {PATH_STEPS.map((step, index) => {
          const visible = visibleIds.includes(step.id)
          return (
            <li key={step.id}>
              <button type="button" disabled={!visible || layout.editing} onClick={() => focusWidget(step.id)} title={visible ? step.detail : '卡片已隐藏，可在自定义模式添加'}>
                <span>0{index + 1}</span>
                <strong>{step.label}</strong>
                <small>{step.detail}</small>
              </button>
            </li>
          )
        })}
      </ol>

      {layout.isLoading && <div className="home-layout-notice" role="status">正在读取账号布局，公共研究卡片已可先浏览。</div>}
      {layout.loadFailed && (
        <div className="home-layout-notice is-error" role="alert">
          <span>{layout.unsupported ? '检测到较新或不支持的布局版本，当前为只读默认布局。' : '个性化布局暂不可用，当前为临时默认布局；保存已禁用。'}</span>
          {!layout.unsupported && <button type="button" onClick={() => void layout.retryLoad()}>重试读取</button>}
        </div>
      )}
      {layout.actionError && <div className="home-layout-notice is-error" role="alert">{layout.actionError}，编辑草稿仍保留。</div>}
      {layout.conflict && (
        <div className="home-conflict-banner" role="alert">
          <strong>另一设备或标签页已更新布局</strong>
          <p>当前草稿没有丢失。请选择加载最新版本，或确认用当前草稿覆盖最新版本。</p>
          <div>
            <button type="button" disabled={layout.isSaving} onClick={() => void layout.reloadLatest()}>加载最新并放弃草稿</button>
            <button type="button" className="danger" disabled={layout.isSaving} onClick={() => void layout.overwriteWithDraft()}>确认用当前草稿覆盖</button>
          </div>
        </div>
      )}

      {layout.editing && (
        <section className="home-editor" aria-label="工作台编辑工具">
          <div className="home-editor-toolbar">
            <div><strong>自定义工作台</strong><span>{breakpoint === 'desktop' ? '桌面 12 列' : '移动 4 列'} · 修改仅进入草稿</span></div>
            <div>
              <button type="button" disabled={layout.isSaving} onClick={layout.resetDraft}>恢复默认</button>
              <button type="button" disabled={layout.isSaving} onClick={layout.cancelEdit}>取消</button>
              <button type="button" className="save" disabled={!layout.dirty || layout.isSaving || layout.conflict} onClick={layout.save}>
                {layout.isSaving ? '保存中…' : '保存布局'}
              </button>
            </div>
          </div>
          <div className="home-widget-palette">
            <span>添加卡片</span>
            {missingIds.map((id) => (
              <button type="button" key={id} onClick={() => layout.updateDraft((current) => addHomeWidget(current, id))}>
                ＋ {HOME_WIDGET_REGISTRY[id].title}
              </button>
            ))}
            {!missingIds.length && <small>全部卡片已显示</small>}
          </div>
        </section>
      )}

      {layout.isLoading ? (
        <div className="home-grid-loading" role="status"><span className="home-widget-spinner" aria-hidden="true" />正在准备研究卡片…</div>
      ) : (
        <HomeDashboardGrid
          config={layout.config}
          breakpoint={breakpoint}
          editing={layout.editing}
          onMove={(id, dx, dy) => layout.updateDraft((current) => moveHomeWidget(current, breakpoint, id, dx, dy))}
          onResize={(id, action: ResizeAction) => layout.updateDraft((current) => resizeHomeWidget(current, breakpoint, id, action))}
          onRemove={(id) => layout.updateDraft((current) => removeHomeWidget(current, id))}
          onApplyLayout={(items) => layout.updateDraft((current) => applyBreakpointLayout(current, breakpoint, items))}
          onEmptyEdit={layout.beginEdit}
        />
      )}

      <HomeGuide
        visibleIds={visibleIds}
        editing={layout.editing}
        requestId={guideRequest}
        onCustomize={layout.beginEdit}
      />
    </section>
  )
}
