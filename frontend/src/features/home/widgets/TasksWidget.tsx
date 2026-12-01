import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { getWorkflowTasks } from '@/api/tasks'
import { PersonalGate, WidgetEmpty, WidgetError, WidgetLoading, internalTaskUrl, usePersonalQueryScope } from './common'

export function TasksWidget() {
  const scope = usePersonalQueryScope()
  const query = useQuery({
    queryKey: ['home', 'tasks', scope.key, { page: 1, pageSize: 5 }],
    queryFn: () => getWorkflowTasks({ page: 1, page_size: 5 }),
    enabled: scope.enabled,
    staleTime: 30 * 1000,
  })
  return (
    <PersonalGate scope={scope}>
      {query.isLoading ? <WidgetLoading label="正在读取研究任务" /> : query.isError ? (
        <WidgetError label="研究任务加载失败" onRetry={() => query.refetch()} />
      ) : !query.data?.items.length ? (
        <WidgetEmpty
          title="暂无研究任务"
          detail="可从每日新闻总结开始；首页不会自动创建或重试任何 AI 任务。"
          action={<Link className="home-widget-action" to="/computer/news">生成新闻总结</Link>}
        />
      ) : (
        <div className="home-personal-widget">
          <div className="home-task-list">
            {query.data.items.map((task) => (
              <Link to={internalTaskUrl(task.result_url)} key={`${task.task_type}-${task.domain_id}`}>
                <span><strong>{task.title}</strong><small>{task.module} · {task.updated_at.slice(0, 10)}</small></span>
                <em className={task.needs_action ? 'needs-action' : ''}>{task.needs_action ? '需处理' : task.stage_label || task.status_label}</em>
              </Link>
            ))}
          </div>
          <footer className="home-widget-footer"><span>统一任务中心 · 不另建轮询</span><Link to="/workflow">全部 {query.data.total} 项 →</Link></footer>
        </div>
      )}
    </PersonalGate>
  )
}
