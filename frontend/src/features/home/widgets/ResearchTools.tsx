import { Link } from 'react-router-dom'
import { Card } from './SummaryState'

const tools = [
  ['事件研究', '/backtest', 'M3 5h18v15H3z M7 3v4m10-4v4M3 10h18M7 16l3-3 3 3 4-3'],
  ['策略研究', '/strategy/research', 'M3 19h18M5 15l5-5 4 3 6-8m-5 0h5v5'],
  ['关注列表', '/watchlist', 'M12 3l2.8 5.9 6.4.9-4.6 4.6 1.1 6.3-5.7-3-5.7 3 1.1-6.3-4.6-4.6 6.4-.9z'],
  ['投资组合', '/portfolio', 'M10 3a9 9 0 1 0 11 11H10z M14 3v7h7a9 9 0 0 0-7-7Z'],
  ['研报分析', '/computer/reports', 'M5 3h10l4 4v14H5z M14 3v5h5M9 16v-2m3 2v-5m3 5v-3'],
  ['政策解读', '/computer/policy', 'M2 9l10-6 10 6H2Zm4 3v6m6-6v6m6-6v6M3 21h18'],
  ['新闻总结', '/computer/news', 'M4 4h13v16H5a2 2 0 0 1-2-2V4z M17 9h4v9a2 2 0 0 1-2 2h-2M7 8h6M7 12h6m-6 4h3'],
  ['研报库', '/computer/reports/library', 'M4 4h4v16H4z M11 4v16m3-15 4-1 3 15-4 1z'],
  ['文件库', '/file-library', 'M3 5h7l2 2h9v12H3z M3 10h18'],
] as const

export function ResearchTools({ compactBar = false }: { compactBar?: boolean }) {
  if (compactBar) {
    return (
      <section className="home-widget-card summary-tools-bar-card" aria-label="研究工具">
        <div className="summary-tools-bar-head">
          <span className="summary-tools-bar-label">研究工具</span>
          <Link className="overview-more summary-tools-bar-more" to="/workflow">
            工作流<span aria-hidden="true"> →</span>
          </Link>
        </div>
        <nav className="summary-tools-bar-nav" aria-label="研究工具">
          {tools.map(([title, to, path]) => (
            <Link key={to} to={to} className="summary-tool-chip">
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d={path} />
              </svg>
              <span>{title}</span>
            </Link>
          ))}
        </nav>
      </section>
    )
  }

  return (
    <Card title="研究工具" to="/workflow" action="工作流">
      <nav className="summary-tools" aria-label="研究工具">
        {tools.map(([title, to, path]) => (
          <Link key={to} to={to}>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d={path} />
            </svg>
            {title}
          </Link>
        ))}
      </nav>
    </Card>
  )
}
