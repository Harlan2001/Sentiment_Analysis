import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { fetchDiscoverNews } from '@/api/market'
import { WidgetEmpty, WidgetError, WidgetLoading, formatHomeDateTime } from './common'

function directionLabel(direction: string | null) {
  if (direction === 'positive') return '国债：收益率下行'
  if (direction === 'negative') return '国债：收益率上行'
  if (direction === 'neutral') return '国债：中性'
  return '国债：未分析'
}

export function TopNewsWidget() {
  const navigate = useNavigate()
  const query = useQuery({
    queryKey: ['home', 'top-news', 7],
    queryFn: () => fetchDiscoverNews({ page: 1, page_size: 6, days: 7, sort: 'recommend' }),
    staleTime: 60 * 1000,
  })

  if (query.isLoading) return <WidgetLoading label="正在读取近 7 天重点新闻" />
  if (query.isError) return <WidgetError label="重点新闻加载失败" onRetry={() => query.refetch()} />
  if (!query.data?.items.length) {
    return <WidgetEmpty
      title="近 7 天暂无推荐新闻"
      detail="不会用更早的数据冒充今日新闻，可进入完整新闻流调整时间范围。"
      action={<Link className="home-widget-action" to="/market">查看全部新闻</Link>}
    />
  }

  function askAi(newsId: number, title: string) {
    const prefill = `请基于库内新闻 ID ${newsId}《${title}》分析其对中国国债收益率的潜在影响。请区分事实与推断，列出需要核查的原始证据，不要自行补造行情。`
    navigate(`/chat?prefill=${encodeURIComponent(prefill)}`)
  }

  return (
    <div className="home-news-widget">
      <div className="home-news-list">
        {query.data.items.map((news) => (
          <article key={news.id} className="home-news-row">
            <Link to={`/news/${news.id}?from=home`} className="home-news-main">
              <strong>{news.title}</strong>
              <span>{news.source_name || news.source} · {formatHomeDateTime(news.pub_time)}</span>
              <small className={news.direction ? `is-${news.direction}` : 'is-unanalyzed'}>
                {directionLabel(news.direction)}
                {news.final_score !== null ? ` · 推荐分 ${news.final_score.toFixed(0)}` : ''}
              </small>
            </Link>
            <button type="button" className="home-news-ai" onClick={() => askAi(news.id, news.title)} aria-label={`预填问题：${news.title}`}>
              问 AI
            </button>
          </article>
        ))}
      </div>
      <footer className="home-widget-footer">
        <span>按近 7 天重要度与读时衰减排序</span>
        <Link to="/market">完整新闻流 →</Link>
      </footer>
    </div>
  )
}
