import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import NewsDetailPanel from '../components/NewsDetailPanel'
import { isValidDateKey } from '../utils/returnsCalendar'

/** 新闻详情深链路由壳：保留策略、收益日历、预测与研究首页各自的返回上下文。 */
export default function NewsDetailPage() {
  const { newsId } = useParams()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const strategyId = Number(searchParams.get('strategyId'))
  const fromStrategy = Number.isFinite(strategyId) && strategyId > 0
  const sourceDate = searchParams.get('date')
  const fromReturns = !fromStrategy && searchParams.get('from') === 'returns' && isValidDateKey(sourceDate)
  const fromForecast = !fromStrategy && searchParams.get('from') === 'forecast' && isValidDateKey(sourceDate)
  const fromHome = !fromStrategy && !fromReturns && !fromForecast && searchParams.get('from') === 'home'

  let closePath = '/market'
  let closeLabel: string | undefined
  let newsSearch = ''
  if (fromStrategy) {
    closePath = `/strategy/prompt?id=${strategyId}&view=strategy-news`
    closeLabel = '返回策略生成'
    newsSearch = `?strategyId=${strategyId}`
  } else if (fromReturns) {
    closePath = `/info?asset=cgb&lowerTab=calendar&date=${sourceDate}`
    closeLabel = '返回收益日历'
    newsSearch = `?from=returns&date=${sourceDate}`
  } else if (fromForecast) {
    closePath = `/forecast?date=${sourceDate}`
    closeLabel = '返回预测'
    newsSearch = `?from=forecast&date=${sourceDate}`
  } else if (fromHome) {
    closePath = '/home'
    closeLabel = '返回研究首页'
    newsSearch = '?from=home'
  }

  return (
    <div className="detail-route-page">
      <NewsDetailPanel
        newsId={Number(newsId)}
        closeLabel={closeLabel}
        onClose={() => navigate(closePath)}
        onNewsClick={(id) => navigate(`/news/${id}${newsSearch}`)}
      />
    </div>
  )
}
