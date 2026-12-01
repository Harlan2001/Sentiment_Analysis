import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { listPortfolios, portfolioKeys } from '@/api/portfolio'
import { PersonalGate, WidgetEmpty, WidgetError, WidgetLoading, usePersonalQueryScope } from './common'

export function PortfolioWidget() {
  const scope = usePersonalQueryScope()
  const query = useQuery({
    queryKey: [...portfolioKeys.all, 'home', scope.key, { page: 1, pageSize: 3, includeArchived: false }],
    queryFn: () => listPortfolios({ page: 1, pageSize: 3, includeArchived: false }),
    enabled: scope.enabled,
    staleTime: 60 * 1000,
  })
  return (
    <PersonalGate scope={scope}>
      {query.isLoading ? <WidgetLoading label="正在读取研究组合" /> : query.isError ? (
        <WidgetError label="研究组合加载失败" onRetry={() => query.refetch()} />
      ) : !query.data?.items.length ? (
        <WidgetEmpty
          title="还没有研究组合"
          detail="组合用于维护研究配置，不包含实时估值、真实收益或交易。"
          action={<Link className="home-widget-action" to="/portfolio">新建研究组合</Link>}
        />
      ) : (
        <div className="home-personal-widget">
          <div className="home-portfolio-list">
            {query.data.items.map((portfolio) => (
              <Link to={`/portfolio/${portfolio.id}`} key={portfolio.id}>
                <span><strong>{portfolio.name}</strong><small>{portfolio.holdings_count} 项持仓 · 截至 {portfolio.as_of_date}</small></span>
                <em>已配置权重 {portfolio.invested_weight.toFixed(1)}%</em>
              </Link>
            ))}
          </div>
          <footer className="home-widget-footer"><span>研究配置 · 非真实账户</span><Link to="/portfolio">全部 {query.data.total} 个组合 →</Link></footer>
        </div>
      )}
    </PersonalGate>
  )
}
