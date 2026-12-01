import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import YieldDetailPanel from '../components/YieldDetailPanel'

/** 收益率详情深链路由壳 */
export default function YieldDetailPage() {
  const { period } = useParams()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const fromHome = searchParams.get('from') === 'home'
  const returnPath = fromHome ? '/home' : '/market'
  return (
    <div className="detail-route-page">
      <YieldDetailPanel
        period={period || '10年'}
        onClose={() => navigate(returnPath)}
        onNewsClick={(id) => navigate(`/news/${id}${fromHome ? '?from=home' : ''}`)}
      />
    </div>
  )
}
