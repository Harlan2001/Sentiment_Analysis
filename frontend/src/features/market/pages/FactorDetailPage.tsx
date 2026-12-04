import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import FactorDetailPanel from '../components/FactorDetailPanel'
import ResearchFactorDetailPanel from '../components/ResearchFactorDetailPanel'
import { buildResearchUrl, contextFromParams, safeReturnTo, type ResearchContext } from '../utils/researchContext'

/** 因子详情深链路由壳 */
export default function FactorDetailPage() {
  const { factorId } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const fromHome = searchParams.get('from') === 'home'
  const stateReturn = (location.state as { from?: string } | null)?.from
  const returnTo = fromHome ? '/home' : safeReturnTo(searchParams.get('return_to'), stateReturn || '/factors')
  const contextSearch = fromHome ? '?from=home' : ''
  const context = contextFromParams(searchParams)
  const navigateWithContext = (pathname: string, nextContext: ResearchContext) => navigate(
    buildResearchUrl(pathname, { ...context, ...nextContext }, returnTo),
  )
  if (factorId?.startsWith('r-')) {
    return (
      <div className="detail-route-page">
        <ResearchFactorDetailPanel factorId={factorId} onClose={() => navigate(returnTo)} onNavigateContext={navigateWithContext} />
      </div>
    )
  }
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
