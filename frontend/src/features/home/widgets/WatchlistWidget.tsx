import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { getWatchlistItems, type WatchlistObjectType } from '@/api/watchlist'
import { PersonalGate, WidgetEmpty, WidgetError, WidgetLoading, usePersonalQueryScope } from './common'

const TYPE_LABELS: Record<WatchlistObjectType, string> = { news: '新闻', event: '事件', factor: '因子', asset: '资产', instrument: '标的', macro_signal: '宏观指标' }

export function WatchlistWidget() {
  const scope = usePersonalQueryScope()
  const query = useQuery({
    queryKey: ['home', 'watchlist', scope.key],
    queryFn: getWatchlistItems,
    enabled: scope.enabled,
    staleTime: 60 * 1000,
  })
  return (
    <PersonalGate scope={scope}>
      {query.isLoading ? <WidgetLoading label="正在读取我的关注" /> : query.isError ? (
        <WidgetError label="关注列表加载失败" onRetry={() => query.refetch()} />
      ) : !query.data?.items.length ? (
        <WidgetEmpty
          title="还没有关注内容"
          detail="从重点新闻或因子详情添加关注，之后可在这里继续研究。"
          action={<Link className="home-widget-action" to="/market">去看重点新闻</Link>}
        />
      ) : (
        <div className="home-personal-widget">
          <div className="home-personal-list">
            {query.data.items.slice(0, 5).map((item) => (
              <Link to="/watchlist" key={item.id}>
                <span>{TYPE_LABELS[item.object_type]}</span>
                <strong>{item.title}</strong>
                <small>{item.updated_at.slice(0, 10)}</small>
              </Link>
            ))}
          </div>
          <footer className="home-widget-footer"><span>共 {query.data.items.length} 项关注</span><Link to="/watchlist">管理关注 →</Link></footer>
        </div>
      )}
    </PersonalGate>
  )
}
