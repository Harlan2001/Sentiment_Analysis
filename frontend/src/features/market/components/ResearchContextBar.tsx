import { Link, useSearchParams } from 'react-router-dom'
import { safeReturnTo } from '../utils/researchContext'

const ASSET_LABELS: Record<string, string> = {
  cgb: '中国国债', cn_gov_bond: '中国国债',
  credit: '信用债', credit_bond: '信用债',
  futures: '国债期货', cn_treasury_futures: '国债期货',
  ust: '美债', us_treasury: '美债',
}

/** Refresh-safe, read-only summary of research context carried between P8 pages. */
export function ResearchContextBar() {
  const [params] = useSearchParams()
  const asset = params.get('asset')
  const instrument = params.get('instrument')
  const metric = params.get('target_metric') || params.get('metric')
  const horizon = params.get('horizon')
  const asOf = params.get('as_of') || params.get('date')
  const cutoff = params.get('data_cutoff')
  const version = params.get('version')
  const snapshot = params.get('snapshot')
  const returnRaw = params.get('return_to')
  const hasDeepContext = Boolean(instrument || metric || horizon || asOf || cutoff || version || snapshot || returnRaw)
  if (!hasDeepContext) return null
  const values = [
    asset && (ASSET_LABELS[asset] || asset),
    instrument,
    metric,
    horizon,
    asOf && `时点 ${asOf}`,
    cutoff && `截止 ${cutoff}`,
    version && `版本 ${version}`,
    snapshot && `快照 ${snapshot}`,
  ].filter(Boolean)
  if (!values.length && !returnRaw) return null
  return <aside className="research-context-bar flex flex-none flex-wrap items-center gap-2 rounded-lg border border-[#28344c] bg-[#131824] px-3 py-2 text-xs text-gray-500" aria-label="研究上下文">
    <strong className="text-gray-300">研究上下文</strong>
    {values.map((value) => <span key={value} className="rounded border border-[#32415d] px-2 py-0.5">{value}</span>)}
    {returnRaw && <Link className="ml-auto text-[#9fb3e7]" to={safeReturnTo(returnRaw)}>返回来源研究 →</Link>}
  </aside>
}
