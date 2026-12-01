import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import FactorDetailPanel from '../components/FactorDetailPanel'

/** 因子详情深链路由壳 */
export default function FactorDetailPage() {
  const { factorId } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const fromHome = searchParams.get('from') === 'home'
  const stateReturn = (location.state as { from?: string } | null)?.from
  const returnTo = fromHome ? '/home' : stateReturn || '/factors'
  const contextSearch = fromHome ? '?from=home' : ''
  return (
    <div className="detail-route-page">
      <FactorDetailPanel
        factorId={Number(factorId)}
        onClose={() => navigate(returnTo)}
        onNewsClick={(id) => navigate(`/news/${id}${contextSearch}`)}
        onFactorClick={(id) => navigate(`/factor/${id}${contextSearch}`, { state: { from: returnTo } })}
      />
    </div>
  )
}
