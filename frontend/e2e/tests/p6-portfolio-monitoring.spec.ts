import { expect, test, type Page, type Route } from '@playwright/test'

function json(route: Route, data: unknown, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify({ data }) })
}

async function mockPortfolio(page: Page) {
  const detail = {
    id: 1, name: 'P6 多资产模拟组合', description: '仅用于研究验收', size_amount: 10_000_000,
    as_of_date: '2026-12-03', target_duration: null, status: 'active', version: 2,
    created_at: '2026-12-03T08:00:00Z', updated_at: '2026-12-03T08:00:00Z', holdings_count: 1,
    invested_weight: 0, cash_weight: 0, portfolio_mode: 'simulated_position', base_currency: 'CNY',
    holdings: [], metrics: { invested_weight: null, cash_weight: null, weighted_duration: null, duration_coverage: null,
      weighted_yield: null, yield_coverage: null, asset_allocations: [], max_holding_weight: null,
      max_holding_share_of_invested: null, risk_items: [] },
  }
  const contract = {
    portfolio: { id: '1', mode: 'simulated_position', name: detail.name, base_currency: 'CNY',
      hypothetical_capital: 10_000_000, as_of: '2026-12-03T00:00:00+08:00', input_source: 'manual', version: 2 },
    positions: [{ id: 'p1', asset_scope: 'china_government_bond', instrument_id: '240004',
      position_direction: 'long', original_currency: 'CNY', face_value: 1_000_000, market_value: null,
      contract_count: null, input_source: 'manual', data_quality: 'insufficient', version: 2 }],
  }
  await page.route('**/sapi/portfolios/1', route => json(route, detail))
  await page.route('**/sapi/research/portfolios/1', route => json(route, contract))
  await page.route('**/sapi/research/portfolios/1/runs', route => json(route, {
    risk_runs: [{ id: 'old-risk', portfolio_version: 1, valuation_as_of: '2026-12-02T00:00:00Z', status: 'not_calculable', calculation_version: 'p6-risk-v1', created_at: '2026-12-02T00:00:00Z' }],
    scenario_runs: [],
  }))
  await page.route('**/sapi/research/portfolios/1/risk-calculations', route => json(route, {
    run_id: 'risk-2', portfolio_id: '1', portfolio_version: 2, valuation_as_of: '2026-12-03T08:00:00Z', calculation_version: 'p6-risk-v1',
    results: [], summaries: [{ portfolio_id: '1', portfolio_version: 2, position_id: null,
      asset_scope: 'china_government_bond', instrument_id: null, risk_type: 'DV01', risk_factor: 'cny.government_yield',
      risk_direction: 'net_exposure', value: null, unit: 'CNY/bp', original_currency: 'CNY', market: 'CN', data_as_of: null,
      parameter_source: null, parameter_version: null, calculation_method: 'parameter_gated', calculation_version: 'p6-risk-v1',
      result_state: 'not_calculable', data_quality: 'insufficient', coverage: { numerator: null, denominator: 1_000_000,
        basis: 'face_value', covered_instrument_count: 0, total_instrument_count: 1, missing_reasons: ['缺少合格 DV01 参数'] },
      missing_reason: '缺少合格 DV01 参数', assumptions: [], limitations: [] }],
    limitations: ['缺失风险不按零处理'],
  }, 201))
}

test('模拟持仓组合保留专业字段并明示风险不可计算', async ({ page }) => {
  await mockPortfolio(page)
  await page.goto('/portfolio/1')
  await expect(page.getByRole('heading', { name: 'P6 多资产模拟组合' })).toBeVisible()
  await expect(page.getByText('模拟持仓明细')).toBeVisible()
  await expect(page.getByText('240004', { exact: true })).toBeVisible()
  await expect(page.getByText('面值 1,000,000')).toBeVisible()
  await expect(page.getByText('最近运行记录（可追溯组合版本）')).toBeVisible()
  await page.getByRole('button', { name: '检查风险覆盖' }).click()
  await expect(page.getByText('缺少合格 DV01 参数')).toBeVisible()
  await expect(page.getByText('暂不可计算', { exact: true })).toBeVisible()
})

test('关注中心分离监测规则与研究提醒', async ({ page }) => {
  const item = { id: 'w1', object_type: 'instrument', object_id: '240004', title: '240004 国债', source_url: null,
    metadata: {}, created_at: '2026-12-03T00:00:00Z', updated_at: '2026-12-03T00:00:00Z', asset_type: 'cn_gov_bond', instrument_id: '240004' }
  await page.route('**/sapi/watchlist**', route => json(route, { items: [item] }))
  await page.route('**/sapi/watchlist/monitoring-rules', route => json(route, { items: [{ id: 'r1', watchlist_item_id: 'w1', current_version: 2,
    asset_type: 'cn_gov_bond', instrument_id: '240004', metric_key: 'yield', condition_type: 'threshold', operator: 'gte',
    threshold_value: 2.2, threshold_unit: 'percent', data_source: 'market_data', source_frequency_seconds: 86400,
    check_frequency_seconds: 86400, maximum_data_age_seconds: 172800, user_timezone: 'Asia/Shanghai', cooldown_seconds: 86400, enabled: true }] }))
  await page.route('**/sapi/watchlist/alerts', route => json(route, { items: [{ id: 'a1', rule_id: 'r1', rule_version: 2,
    asset_type: 'cn_gov_bond', instrument_id: '240004', observed_value: 2.3, comparison_value: 2.2,
    data_at: '2026-12-03T00:00:00Z', acquired_at: '2026-12-03T01:00:00Z', evaluated_at: '2026-12-03T01:05:00Z',
    triggered_at: '2026-12-03T01:05:00Z', source_record_id: 'obs-1', status: 'new', detail_url: null,
    message: '收益率达到监测阈值', read_at: null }] }))
  await page.goto('/watchlist')
  await page.getByRole('button', { name: '监测规则' }).click()
  await expect(page.getByText('yield gte 2.2 percent')).toBeVisible()
  await expect(page.getByText('Asia/Shanghai')).toBeVisible()
  await expect(page.getByText('每 1 天')).toBeVisible()
  await page.getByRole('button', { name: '研究提醒' }).click()
  await expect(page.getByText('收益率达到监测阈值')).toBeVisible()
  await expect(page.getByText('规则 v2')).toBeVisible()
  await expect(page.getByText('提醒只用于提示进一步研究，不触发预测、策略、回测或交易')).toBeVisible()
})
