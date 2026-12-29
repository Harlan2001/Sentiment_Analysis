import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { useAuth } from '@/contexts/AuthContext'
import { getWatchlistItems, type WatchlistObjectType } from '@/api/watchlist'
import { listPortfolios, portfolioKeys } from '@/api/portfolio'
import { getWorkflowTasks } from '@/api/tasks'
import { Card, SummaryState } from './SummaryState'

const WATCH_TYPE_LABELS: Record<WatchlistObjectType, string> = {
  news: '新闻',
  event: '事件',
  factor: '因子',
  asset: '资产',
  instrument: '标的',
  macro_signal: '宏观',
}

const TASK_STATUS_LABELS: Record<string, string> = {
  completed: '已完成',
  running: '运行中',
  pending: '排队中',
  failed: '失败',
}

function usePersonalScope() {
  const { isAuthenticated, username, role } = useAuth()
  const enabled = Boolean(isAuthenticated && role !== 'visitor')
  return { enabled, key: username || 'anon' }
}

function PersonalLoginNotice({ label }: { label: string }) {
  return (
    <div className="summary-state">
      <span>请先登录后查看{label}</span>
    </div>
  )
}

export function WatchlistHomeWidget({ maxItems = 6 }: { maxItems?: number }) {
  const scope = usePersonalScope()
  const query = useQuery({
    queryKey: ['home', 'watchlist', scope.key],
    queryFn: getWatchlistItems,
    enabled: scope.enabled,
    staleTime: 60_000,
  })
  const items = query.data?.items.slice(0, maxItems) ?? []
  return (
    <Card title="我的关注" to="/watchlist" action="全部关注">
      {!scope.enabled ? (
        <PersonalLoginNotice label="我的关注" />
      ) : items.length ? (
        <div className="summary-personal-list">
          {items.map((item) => (
            <Link key={item.id} to="/watchlist" title={item.title}>
              <em className="summary-pill is-tag">{WATCH_TYPE_LABELS[item.object_type] ?? '关注'}</em>
              <span className="summary-personal-title">{item.title}</span>
              <time>{item.updated_at.slice(0, 10)}</time>
            </Link>
          ))}
        </div>
      ) : (
        <SummaryState query={query} empty="暂无关注项，可在资讯或因子页添加" />
      )}
    </Card>
  )
}

export function PortfolioHomeWidget({ maxItems = 5 }: { maxItems?: number }) {
  const scope = usePersonalScope()
  const query = useQuery({
    queryKey: [...portfolioKeys.all, 'home', scope.key, { page: 1, pageSize: maxItems, includeArchived: false }],
    queryFn: () => listPortfolios({ page: 1, pageSize: maxItems, includeArchived: false }),
    enabled: scope.enabled,
    staleTime: 60_000,
  })
  const items = query.data?.items.slice(0, maxItems) ?? []
  return (
    <Card title="投资组合" to="/portfolio" action="全部组合">
      {!scope.enabled ? (
        <PersonalLoginNotice label="投资组合" />
      ) : items.length ? (
        <div className="summary-personal-list">
          {items.map((portfolio) => (
            <Link key={portfolio.id} to={`/portfolio/${portfolio.id}`} title={portfolio.name}>
              <span className="summary-personal-title">{portfolio.name}</span>
              <small className="summary-personal-meta">
                {portfolio.holdings_count} 项 · 权重 {portfolio.invested_weight.toFixed(1)}%
              </small>
            </Link>
          ))}
        </div>
      ) : (
        <SummaryState query={query} empty="暂无组合，可前往投资组合页创建" />
      )}
    </Card>
  )
}

export function TasksHomeWidget({ maxItems = 6 }: { maxItems?: number }) {
  const scope = usePersonalScope()
  const query = useQuery({
    queryKey: ['home', 'tasks', scope.key, { page: 1, pageSize: maxItems }],
    queryFn: () => getWorkflowTasks({ page: 1, page_size: maxItems }),
    enabled: scope.enabled,
    staleTime: 30_000,
  })
  const items = query.data?.items.slice(0, maxItems) ?? []
  return (
    <Card title="任务进度" to="/workflow" action="工作流">
      {!scope.enabled ? (
        <PersonalLoginNotice label="任务进度" />
      ) : items.length ? (
        <div className="summary-personal-list">
          {items.map((task) => {
            const href = task.result_url && task.result_url.startsWith('/') ? task.result_url : '/workflow'
            return (
              <Link key={task.task_id} to={href} title={task.title || task.task_type}>
                <em className="summary-pill is-tag">{task.status_label || TASK_STATUS_LABELS[task.status] || task.status}</em>
                <span className="summary-personal-title">{task.title || task.task_type}</span>
                {task.updated_at && <time>{task.updated_at.slice(5, 16).replace('T', ' ')}</time>}
              </Link>
            )
          })}
        </div>
      ) : (
        <SummaryState query={query} empty="暂无近期工作流任务" />
      )}
    </Card>
  )
}
