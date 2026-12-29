import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { THEME_LIST, useAppearance } from '@/contexts/AppearanceContext'

export function AppearanceMenu() {
  const { theme, themeMeta, fontScale, setTheme, setFontScale } = useAppearance()
  const [open, setOpen] = useState(false)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const popoverRef = useRef<HTMLDivElement>(null)
  const [coords, setCoords] = useState<{ top: number; right: number }>({ top: 54, right: 16 })
  const popoverId = useId()

  useLayoutEffect(() => {
    if (!open) return
    const updatePosition = () => {
      const rect = triggerRef.current?.getBoundingClientRect()
      if (!rect) return
      const right = Math.max(12, window.innerWidth - rect.right)
      const top = Math.min(window.innerHeight - 120, Math.max(8, rect.bottom + 8))
      setCoords({ top, right })
    }
    updatePosition()
    window.addEventListener('resize', updatePosition)
    window.addEventListener('scroll', updatePosition, true)
    return () => {
      window.removeEventListener('resize', updatePosition)
      window.removeEventListener('scroll', updatePosition, true)
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    const handlePointerDown = (event: MouseEvent) => {
      const target = event.target as Node
      if (triggerRef.current?.contains(target) || popoverRef.current?.contains(target)) {
        return
      }
      setOpen(false)
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false)
        triggerRef.current?.focus()
      }
    }
    document.addEventListener('mousedown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [open])

  const popover = open ? (
    <div
      ref={popoverRef}
      id={popoverId}
      className="appearance-popover"
      style={{ top: `${coords.top}px`, right: `${coords.right}px` }}
      role="dialog"
      aria-label="外观与字号设置"
    >
      <div className="appearance-section">
        <div className="appearance-section-head">
          <strong>颜色主题</strong>
          <span>当前：{themeMeta.name}</span>
        </div>
        <div className="appearance-theme-grid" role="group" aria-label="颜色主题选择">
          {THEME_LIST.map((item) => {
            const active = item.id === theme
            return (
              <button
                key={item.id}
                type="button"
                className={`appearance-theme-card${active ? ' is-active' : ''}`}
                aria-pressed={active}
                onClick={() => setTheme(item.id)}
              >
                <span className="appearance-swatch-preview" style={{ background: item.swatches[0] }} aria-hidden="true">
                  <i style={{ background: item.swatches[1] }} />
                  <b style={{ background: item.swatches[2] }} />
                </span>
                <span className="appearance-theme-copy">
                  <span className="appearance-theme-row">
                    <strong>{item.name}</strong>
                  </span>
                  <small>{item.description}</small>
                </span>
              </button>
            )
          })}
        </div>
      </div>

      <div className="appearance-section appearance-font-section">
        <div className="appearance-section-head">
          <strong>界面字号</strong>
          <span>{fontScale === 'large' ? '舒适大字' : '清晰标准'}</span>
        </div>
        <div className="appearance-font-switch" role="group" aria-label="界面字号选择">
          <button
            type="button"
            className={fontScale === 'standard' ? 'is-active' : ''}
            aria-pressed={fontScale === 'standard'}
            onClick={() => setFontScale('standard')}
          >
            标准
          </button>
          <button
            type="button"
            className={fontScale === 'large' ? 'is-active' : ''}
            aria-pressed={fontScale === 'large'}
            onClick={() => setFontScale('large')}
          >
            大字
          </button>
        </div>
      </div>
    </div>
  ) : null

  return (
    <div className="appearance-control">
      <button
        ref={triggerRef}
        type="button"
        className={`topbar-appearance-btn${open ? ' is-open' : ''}`}
        aria-expanded={open}
        aria-controls={popoverId}
        aria-haspopup="dialog"
        aria-label="切换主题与字号"
        onClick={() => setOpen((prev) => !prev)}
        title={`当前主题：${themeMeta.name} · 字号：${fontScale === 'large' ? '大字' : '标准'}`}
      >
        <span className="appearance-btn-dot" style={{ background: themeMeta.swatches[2] }} aria-hidden="true" />
        <span>外观</span>
      </button>
      {popover && typeof document !== 'undefined' ? createPortal(popover, document.body) : popover}
    </div>
  )
}
