import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { API_PREFIX } from './client'
import {
  addResearchPosition,
  calculatePortfolioRisk,
  runPortfolioScenario,
  type PortfolioPositionsContract,
} from './portfolio'
import { server } from '@/test/server'

const contract: PortfolioPositionsContract = {
  portfolio: {
    id: 'p6-1',
    mode: 'simulated_position',
    name: '跨资产模拟组合',
    base_currency: 'CNY',
    as_of: '2026-12-03T00:00:00+08:00',
    input_source: 'manual',
    version: 4,
  },
  positions: [],
}

describe('P6 portfolio API', () => {
  it('persists typed simulated positions with optimistic locking', async () => {
    let body: any
    server.use(http.post(`${API_PREFIX}/research/portfolios/p6-1/positions`, async ({ request }) => {
      body = await request.json()
      return HttpResponse.json({ data: contract })
    }))

    await addResearchPosition('p6-1', {
      asset_scope: 'china_government_bond_futures',
      instrument_id: 'T2612',
      position_direction: 'short',
      original_currency: 'CNY',
      contract_count: 2,
      input_source: 'manual',
      data_quality: 'insufficient',
    }, 4)

    expect(body.expected_version).toBe(4)
    expect(body.position).toMatchObject({ instrument_id: 'T2612', contract_count: 2, position_direction: 'short' })
  })

  it('labels an empty qualified-parameter set instead of inventing values', async () => {
    let body: any
    server.use(http.post(`${API_PREFIX}/research/portfolios/p6-1/risk-calculations`, async ({ request }) => {
      body = await request.json()
      return HttpResponse.json({ data: { run_id: 'risk-1', results: [], summaries: [] } })
    }))

    await calculatePortfolioRisk('p6-1', contract, '2026-12-03T08:00:00Z')

    expect(body.risk_parameters).toEqual([])
    expect(body.parameter_snapshot_id).toBe('no-qualified-parameters:4')
  })

  it('runs scenarios from the immutable persisted risk run, not client sensitivities', async () => {
    let body: any
    server.use(http.post(`${API_PREFIX}/research/portfolios/p6-1/scenario-runs`, async ({ request }) => {
      body = await request.json()
      return HttpResponse.json({ data: { run_id: 'scenario-1', results: [], totals_by_currency: {} } })
    }))

    await runPortfolioScenario('p6-1', {
      portfolio_version: 4,
      valuation_as_of: '2026-12-03T08:00:00Z',
      risk_run_id: 'risk-1',
      risk_parameter_snapshot_id: 'no-qualified-parameters:4',
      scenario: {
        scenario_type: 'user_defined',
        name: '利率上行',
        version: 1,
        shocks: [{ risk_factor: 'cny.government_yield', shock_value: 10, shock_unit: 'bp' }],
        parameter_source: 'user_assumption',
        validation_state: 'confirmed',
        effective_from: '2026-12-03',
      },
    })

    expect(body.risk_run_id).toBe('risk-1')
    expect(body).not.toHaveProperty('risk_results')
  })
})
