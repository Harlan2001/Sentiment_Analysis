import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

export function Card({
  title,
  to,
  action = '全部',
  controls,
  children,
}: {
  title: string
  to: string
  action?: string
  controls?: ReactNode
  children: ReactNode
}) {
  return (
    <section className="home-widget-card" aria-label={title}>
      <header className="home-widget-header">
        <div className="home-widget-heading">
          <h2>{title}</h2>
        </div>
        {controls}
        <Link className="overview-more" to={to}>
          {action}
          <span aria-hidden="true"> →</span>
        </Link>
      </header>
      {children}
    </section>
  )
}

export function Switch({
  label,
  options,
  second,
  onChange,
}: {
  label: string
  options: [string, string]
  second: boolean
  onChange: (value: boolean) => void
}) {
  return (
    <div role="group" aria-label={label} className="overview-switch">
      {options.map((option, i) => (
        <button key={option} aria-pressed={second === (i === 1)} onClick={() => onChange(i === 1)}>
          {option}
        </button>
      ))}
    </div>
  )
}

type QueryState = { isError: boolean; isPending: boolean; refetch: () => unknown }

export function SummaryState({ query, empty }: { query: QueryState; empty: string }) {
  if (query.isError) {
    return (
      <div className="summary-state" role="alert">
        读取失败<button onClick={() => void query.refetch()}>重试</button>
      </div>
    )
  }
  return (
    <div className="summary-state" role="status">
      {query.isPending ? '加载中…' : empty}
    </div>
  )
}
