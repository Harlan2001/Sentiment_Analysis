import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { API_PREFIX } from './client'
import { fetchResearchMarket, fetchResearchMarketOverview, fetchResearchMarketPerformance } from './researchMarket'
import { server } from '@/test/server'

const snapshot = {
  asset_scope: 'us_treasury' as const,
  display_name: '美债',
  default_instrument: 'UST_10Y',
  source: { code: 'us_treasury', name: '美国财政部日度国债收益率曲线' },
  observed_at: '2026-10-26',
  published_at: null,
  available_at: null,
  ingested_at: null,
  timezone: 'America/New_York',
  calendar: 'US_BOND',
  quality: { status: 'stale' as const, latest_observation: '2026-10-26', warnings: [], stale_after_days: 7 },
  instruments: [],
  details: {},
}

describe('research market API', () => {
  it('passes the asset selector and history limit to the unified endpoint', async () => {
    let query = ''
    server.use(http.get(`${API_PREFIX}/research/us_treasury/market`, ({ request }) => {
      query = new URL(request.url).search
      return HttpResponse.json({ data: snapshot })
    }))

    const result = await fetchResearchMarket('us_treasury', '10Y', 120)

    expect(query).toBe('?limit=120&selector=10Y')
    expect(result.asset_scope).toBe('us_treasury')
  })

  it('reads all four independently reported assets from the overview endpoint', async () => {
    const assets = {
      cn_gov_bond: { ...snapshot, asset_scope: 'cn_gov_bond' as const },
      credit_bond: { ...snapshot, asset_scope: 'credit_bond' as const },
      cn_treasury_futures: { ...snapshot, asset_scope: 'cn_treasury_futures' as const },
      us_treasury: snapshot,
    }
    server.use(http.get(`${API_PREFIX}/research/market/overview`, ({ request }) => {
      expect(new URL(request.url).searchParams.get('limit')).toBe('60')
      return HttpResponse.json({ data: { assets, generated_at: '2026-11-30T00:00:00Z' } })
    }))

    const result = await fetchResearchMarketOverview()

    expect(Object.keys(result.assets)).toHaveLength(4)
    expect(result.assets.us_treasury.source.code).toBe('us_treasury')
  })

  it('requests a versioned performance horizon without treating it as price return', async () => {
    let query = ''
    server.use(http.get(`${API_PREFIX}/research/credit_bond/performance`, ({ request }) => {
      query = new URL(request.url).search
      return HttpResponse.json({ data: { result_type: 'market_performance', items: [{ target_metric: 'credit_spread_change', unit: 'bp' }] } })
    }))

    const result = await fetchResearchMarketPerformance('credit_bond', '5Y', '20D')

    expect(query).toBe('?selector=5Y&horizon=20D')
    expect(result.result_type).toBe('market_performance')
    expect(result.items[0].target_metric).toBe('credit_spread_change')
  })
})
