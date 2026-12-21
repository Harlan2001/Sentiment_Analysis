export type ResearchAsset = 'cgb' | 'credit' | 'futures' | 'ust'

export interface ResearchContext {
  asset?: ResearchAsset
  instrument?: string
  target_metric?: string
  horizon?: string
  as_of?: string
  data_cutoff?: string
  version?: string
  snapshot?: string
}

const ALLOWED_RETURN_ROUTES = [
  '/market', '/info', '/returns', '/factors', '/forecast', '/watchlist',
  '/portfolio', '/portfolio/', '/backtest', '/strategy', '/strategy/research', '/factor/', '/news/',
]

export function safeReturnTo(value: string | null | undefined, fallback = '/factors'): string {
  if (!value) return fallback
  let decoded: string
  try { decoded = decodeURIComponent(value) } catch { return fallback }
  if (!decoded.startsWith('/') || decoded.startsWith('//') || decoded.includes('\\')) return fallback
  try {
    const parsed = new URL(decoded, 'https://research.local')
    if (parsed.origin !== 'https://research.local') return fallback
    const allowed = ALLOWED_RETURN_ROUTES.some((path) => path.endsWith('/')
      ? parsed.pathname.startsWith(path)
      : parsed.pathname === path)
    return allowed ? `${parsed.pathname}${parsed.search}${parsed.hash}` : fallback
  } catch {
    return fallback
  }
}

export function buildResearchUrl(
  pathname: string,
  context: ResearchContext,
  returnTo?: string,
): string {
  const [base, existing = ''] = pathname.split('?')
  const params = new URLSearchParams(existing)
  Object.entries(context).forEach(([key, value]) => {
    if (value) params.set(key, value)
  })
  if (returnTo) params.set('return_to', safeReturnTo(returnTo))
  const query = params.toString()
  return query ? `${base}?${query}` : base
}

export function contextFromParams(params: URLSearchParams): ResearchContext {
  const asset = params.get('asset')
  return {
    asset: ['cgb', 'credit', 'futures', 'ust'].includes(asset || '') ? asset as ResearchAsset : undefined,
    instrument: params.get('instrument') || undefined,
    target_metric: params.get('target_metric') || undefined,
    horizon: params.get('horizon') || undefined,
    as_of: params.get('as_of') || undefined,
    data_cutoff: params.get('data_cutoff') || undefined,
    version: params.get('version') || undefined,
    snapshot: params.get('snapshot') || undefined,
  }
}
