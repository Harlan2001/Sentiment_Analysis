import { Link } from 'react-router-dom'
import { useRecommendRankings } from '@/features/market/hooks/useRecommendRankings'
import { WidgetEmpty, WidgetError, WidgetLoading } from './common'

export function ResearchRankingsWidget() {
  const query = useRecommendRankings(7)
  if (query.isLoading) return <WidgetLoading label="正在读取近 7 天热因子与证据榜" />
  if (query.isError) return <WidgetError label="研究排行榜加载失败" onRetry={() => query.refetch()} />
  const data = query.data
  const empty = data && !data.hot_factors.length && !data.direction_board.positive.length && !data.direction_board.negative.length
  if (!data || empty) {
    return <WidgetEmpty title="当前窗口暂无排行榜数据" detail="因子活跃度和新闻方向均由已入库分析生成，不会用模拟结果补齐。" />
  }

  return (
    <div className="home-rankings-widget">
      <section>
        <header><h3>活跃因子</h3><span>近 7 天 · 去重关联新闻</span></header>
        <div className="home-factor-list">
          {data.hot_factors.slice(0, 5).map((factor) => (
            <Link key={factor.id} to={`/factor/${factor.id}?from=home`}>
              <span><strong>{factor.name}</strong><small>{factor.category}</small></span>
              <em>{factor.news_count} 篇</em>
            </Link>
          ))}
          {!data.hot_factors.length && <p className="home-inline-empty">暂无活跃因子</p>}
        </div>
      </section>
      <section>
        <header><h3>多空证据</h3><span>中国国债口径</span></header>
        <div className="home-direction-board">
          {(['positive', 'negative'] as const).map((direction) => (
            <div key={direction}>
              <strong>{direction === 'positive' ? '收益率下行证据' : '收益率上行证据'}</strong>
              {data.direction_board[direction].slice(0, 2).map((news) => (
                <Link key={news.id} to={`/news/${news.id}?from=home`}>{news.title}</Link>
              ))}
              {!data.direction_board[direction].length && <small>暂无</small>}
            </div>
          ))}
        </div>
      </section>
      <footer className="home-widget-footer"><span>活跃度不等于历史有效性</span><Link to="/factors">进入因子研究 →</Link></footer>
    </div>
  )
}
