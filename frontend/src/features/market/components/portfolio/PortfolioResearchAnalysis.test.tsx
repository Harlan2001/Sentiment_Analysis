import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import * as api from '@/api/portfolio'
import type { PortfolioDetail, PortfolioPositionsContract, RiskCalculationResponse } from '@/api/portfolio'
import { renderWithProviders } from '@/test/render'
import { PortfolioResearchAnalysis } from './PortfolioResearchAnalysis'

describe('P6 research risk qualification', () => {
  it('keeps missing inputs explicit and never labels research as real holdings', async () => {
    vi.spyOn(api, 'getPortfolioRunHistory').mockResolvedValue({ risk_runs: [], scenario_runs: [] })
    const response: RiskCalculationResponse = {
      run_id: 'test-run', portfolio_id: 'test-portfolio', portfolio_version: 3,
      usage: 'research_only', formal_eligible: false, test_only: true,
      valuation_as_of: '2026-12-15T00:00:00Z', calculation_version: 'p6-risk-v2-qualified',
      summaries: [], limitations: ['research_only', 'not_formally_eligible'],
      results: [{
        portfolio_id: 'test-portfolio', portfolio_version: 3, position_id: 'test-position',
        asset_scope: 'china_government_bond', instrument_id: 'TEST-ONLY',
        risk_type: 'interest_rate', risk_factor: 'cny.government_yield',
        risk_direction: 'value_change_for_positive_factor_shock', value: null,
        unit: 'CNY/bp', original_currency: 'CNY', market: 'CN_INTERBANK',
        data_as_of: null, parameter_source: null, parameter_version: null,
        calculation_method: 'market_value_x_modified_duration_x_1bp',
        calculation_version: 'p6-risk-v2-qualified', result_state: 'missing_data',
        data_quality: 'insufficient', coverage: null,
        missing_reason: 'missing_complete_cashflows,missing_convexity',
        assumptions: [], limitations: ['research_only'],
      }],
    }
    const calculate = vi.spyOn(api, 'calculatePortfolioRisk').mockResolvedValue(response)
    const portfolio = { id: 'test-portfolio', version: 3, portfolio_mode: 'simulated_position' } as PortfolioDetail
    const contract: PortfolioPositionsContract = {
      portfolio: { id: 'test-portfolio', name: 'TEST ONLY', mode: 'simulated_position',
        base_currency: 'CNY', version: 3, as_of: '2026-12-15T00:00:00Z', input_source: 'manual' },
      positions: [],
    }
    renderWithProviders(<PortfolioResearchAnalysis portfolio={portfolio} contract={contract} />)
    expect(screen.getByText(/仅供研究，不代表真实持仓/)).toBeInTheDocument()
    expect(screen.getByText(/missing_data/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: '检查风险覆盖' }))
    expect(await screen.findByText('缺少合格数据')).toBeInTheDocument()
    expect(screen.getByText('missing_complete_cashflows,missing_convexity')).toBeInTheDocument()
    expect(screen.getAllByText('—')).toHaveLength(2)
    expect(calculate).toHaveBeenCalledWith('test-portfolio', contract, expect.any(String))
    expect(screen.queryByText('已计算')).not.toBeInTheDocument()
    vi.restoreAllMocks()
  })
})
