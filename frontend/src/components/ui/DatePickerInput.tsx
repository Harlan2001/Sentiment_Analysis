import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

export interface DatePickerInputProps {
  value: string
  onChange: (value: string) => void
  label?: string
  placeholder?: string
  min?: string
  max?: string
  required?: boolean
  disabled?: boolean
  className?: string
  inputClassName?: string
  'aria-label'?: string
}

const WEEKDAYS = ['一', '二', '三', '四', '五', '六', '日']

function formatIso(year: number, monthIndex: number, day: number): string {
  return `${year}-${String(monthIndex + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`
}

function getTodayIso(): string {
  const now = new Date()
  return formatIso(now.getFullYear(), now.getMonth(), now.getDate())
}

function parseIso(value: string): { year: number; month: number; day: number } | null {
  const m = value.trim().match(/^(\d{4})-(\d{2})-(\d{2})$/)
  if (!m) return null
  const year = Number(m[1])
  const month = Number(m[2]) - 1
  const day = Number(m[3])
  const d = new Date(year, month, day)
  if (d.getFullYear() !== year || d.getMonth() !== month || d.getDate() !== day) return null
  return { year, month, day }
}

interface DayCell {
  iso: string
  day: number
  inMonth: boolean
  disabled: boolean
}

function buildMonthGrid(year: number, month: number, min?: string, max?: string): DayCell[] {
  const firstWeekday = (new Date(year, month, 1).getDay() + 6) % 7 // Monday = 0
  const daysInMonth = new Date(year, month + 1, 0).getDate()
  const prevMonthDays = new Date(year, month, 0).getDate()
  const cells: DayCell[] = []

  const isDisabled = (iso: string) => Boolean((min && iso < min) || (max && iso > max))

  for (let i = firstWeekday - 1; i >= 0; i -= 1) {
    const d = new Date(year, month - 1, prevMonthDays - i)
    const iso = formatIso(d.getFullYear(), d.getMonth(), d.getDate())
    cells.push({ iso, day: d.getDate(), inMonth: false, disabled: isDisabled(iso) })
  }

  for (let day = 1; day <= daysInMonth; day += 1) {
    const iso = formatIso(year, month, day)
    cells.push({ iso, day, inMonth: true, disabled: isDisabled(iso) })
  }

  const remaining = 42 - cells.length
  for (let day = 1; day <= remaining; day += 1) {
    const d = new Date(year, month + 1, day)
    const iso = formatIso(d.getFullYear(), d.getMonth(), d.getDate())
    cells.push({ iso, day: d.getDate(), inMonth: false, disabled: isDisabled(iso) })
  }

  return cells
}

export const DatePickerInput: React.FC<DatePickerInputProps> = ({
  value,
  onChange,
  label,
  placeholder = 'YYYY-MM-DD',
  min,
  max,
  required,
  disabled,
  className = '',
  inputClassName = '',
  'aria-label': ariaLabel,
}) => {
  const todayIso = useMemo(() => getTodayIso(), [])
  const initial = parseIso(value) ?? parseIso(todayIso)!
  const [open, setOpen] = useState(false)
  const [viewYear, setViewYear] = useState(initial.year)
  const [viewMonth, setViewMonth] = useState(initial.month)
  const [coords, setCoords] = useState<{ top: number; left: number }>({ top: 0, left: 0 })

  const anchorRef = useRef<HTMLDivElement>(null)
  const popoverRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const parsed = parseIso(value)
    if (parsed) {
      setViewYear(parsed.year)
      setViewMonth(parsed.month)
    }
  }, [value])

  const updatePosition = () => {
    const rect = anchorRef.current?.getBoundingClientRect()
    if (!rect) return
    const popoverWidth = 276
    const popoverHeight = 326
    const spaceBelow = window.innerHeight - rect.bottom
    const openUpward = spaceBelow < popoverHeight + 12 && rect.top > popoverHeight + 12
    const top = openUpward ? Math.max(8, rect.top - popoverHeight - 6) : Math.min(window.innerHeight - popoverHeight - 8, rect.bottom + 6)
    const left = Math.max(8, Math.min(rect.left, window.innerWidth - popoverWidth - 8))
    setCoords({ top, left })
  }

  useLayoutEffect(() => {
    if (!open) return
    updatePosition()
    const onResizeOrScroll = () => updatePosition()
    window.addEventListener('resize', onResizeOrScroll)
    window.addEventListener('scroll', onResizeOrScroll, true)
    return () => {
      window.removeEventListener('resize', onResizeOrScroll)
      window.removeEventListener('scroll', onResizeOrScroll, true)
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    const onMouseDown = (event: MouseEvent) => {
      const target = event.target as Node
      if (anchorRef.current?.contains(target) || popoverRef.current?.contains(target)) return
      setOpen(false)
    }
    const onFocusIn = (event: FocusEvent) => {
      const target = event.target as Node
      if (anchorRef.current?.contains(target) || popoverRef.current?.contains(target)) return
      setOpen(false)
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onMouseDown, true)
    document.addEventListener('focusin', onFocusIn, true)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onMouseDown, true)
      document.removeEventListener('focusin', onFocusIn, true)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  const cells = useMemo(() => buildMonthGrid(viewYear, viewMonth, min, max), [viewYear, viewMonth, min, max])

  const shiftMonth = (delta: number) => {
    const next = new Date(viewYear, viewMonth + delta, 1)
    setViewYear(next.getFullYear())
    setViewMonth(next.getMonth())
  }

  const pickDate = (iso: string) => {
    onChange(iso)
    setOpen(false)
  }

  const todayDisabled = Boolean((min && todayIso < min) || (max && todayIso > max))
  const portalTarget =
    typeof document !== 'undefined'
      ? (anchorRef.current?.closest('[role="dialog"]') ?? document.body)
      : null

  const control = (
    <div ref={anchorRef} className={`gc-date-picker ${className}`}>
      <input
        type="text"
        inputMode="numeric"
        aria-label={ariaLabel ?? label}
        value={value}
        placeholder={placeholder}
        required={required}
        disabled={disabled}
        onFocus={() => {
          if (!disabled) setOpen(true)
        }}
        onClick={() => {
          if (!disabled) setOpen(true)
        }}
        onChange={(event) => onChange(event.target.value)}
        className={`gc-date-input ${inputClassName}`}
      />
      <button
        type="button"
        tabIndex={-1}
        disabled={disabled}
        aria-label="打开日历"
        title="打开日历"
        className="gc-date-trigger"
        onClick={() => {
          if (!disabled) setOpen((prev) => !prev)
        }}
      >
        <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden="true">
          <rect x="2" y="3" width="12" height="11" rx="2" />
          <path d="M5 1.8v2.4M11 1.8v2.4M2 6.5h12" strokeLinecap="round" />
        </svg>
      </button>

      {open &&
        portalTarget &&
        createPortal(
          <div
            ref={popoverRef}
            className="gc-date-popover"
            role="dialog"
            aria-label="选择日期"
            style={{ top: coords.top, left: coords.left }}
            onMouseDown={(event) => event.stopPropagation()}
            onPointerDown={(event) => event.stopPropagation()}
          >
            <div className="gc-date-head">
              <div className="gc-date-nav">
                <button type="button" onClick={() => setViewYear((y) => y - 1)} aria-label="上一年" title="上一年">
                  «
                </button>
                <button type="button" onClick={() => shiftMonth(-1)} aria-label="上个月" title="上个月">
                  ‹
                </button>
              </div>
              <strong className="gc-date-title">
                {viewYear}年 {viewMonth + 1}月
              </strong>
              <div className="gc-date-nav">
                <button type="button" onClick={() => shiftMonth(1)} aria-label="下个月" title="下个月">
                  ›
                </button>
                <button type="button" onClick={() => setViewYear((y) => y + 1)} aria-label="下一年" title="下一年">
                  »
                </button>
              </div>
            </div>

            <div className="gc-date-weekdays">
              {WEEKDAYS.map((w) => (
                <span key={w}>{w}</span>
              ))}
            </div>

            <div className="gc-date-grid">
              {cells.map((cell) => {
                const isSelected = value === cell.iso
                const isToday = todayIso === cell.iso
                return (
                  <button
                    key={cell.iso}
                    type="button"
                    disabled={cell.disabled}
                    onClick={() => pickDate(cell.iso)}
                    className={`gc-date-cell${cell.inMonth ? '' : ' is-outside'}${isToday ? ' is-today' : ''}${isSelected ? ' is-selected' : ''}`}
                  >
                    {cell.day}
                  </button>
                )
              })}
            </div>

            <div className="gc-date-foot">
              <button
                type="button"
                className="gc-date-foot-btn"
                onClick={() => {
                  onChange('')
                  setOpen(false)
                }}
              >
                清除
              </button>
              <button
                type="button"
                className="gc-date-foot-btn is-today-btn"
                disabled={todayDisabled}
                onClick={() => pickDate(todayIso)}
              >
                今天
              </button>
            </div>
          </div>,
          portalTarget,
        )}
    </div>
  )

  if (!label) return control

  return (
    <div className="space-y-1">
      <label className="block text-sm font-medium text-gray-300">{label}</label>
      {control}
    </div>
  )
}
