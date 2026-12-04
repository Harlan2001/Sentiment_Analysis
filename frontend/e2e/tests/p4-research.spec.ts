import { expect, test } from '@playwright/test'

test('切换信用债区间表现，并保持事件研究与策略PnL边界', async ({ page }) => {
  await page.route('**/sapi/credit-spread/overview?**', route => route.fulfill({ json: { data: {
    term: '10Y', available_terms: ['5Y', '10Y'], term_structure: [],
    latest: { date: '2026-12-01', credit: 2.5, gov: 1.9, spread_bp: 60 },
    series: [
      { date: '2026-11-28', credit: 2.45, gov: 1.9, spread_bp: 55 },
      { date: '2026-12-01', credit: 2.5, gov: 1.9, spread_bp: 60 },
    ],
  } } }))
  await page.route('**/sapi/research/credit_bond/performance?**', route => {
    const url = new URL(route.request().url())
    const horizon = url.searchParams.get('horizon') || '1D'
    return route.fulfill({ json: { data: { result_type: 'market_performance', items: [
      { asset_scope: 'credit_bond', instrument_id: 'CREDIT_CURVE_ALL_10Y', target_metric: 'credit_yield_change', start_value: 2.4, end_value: 2.5, change_value: 10, unit: 'bp', start_at: '2026-11-01', end_at: '2026-12-01', horizon, calculation_method: 'matched', benchmark_id: null, source_references: ['chinabond'], data_snapshot_id: 'market:test', quality_status: 'available', calculator_version: 'p4-market-performance-v1', components: {}, limitations: [] },
      { asset_scope: 'credit_bond', instrument_id: 'CREDIT_CURVE_ALL_10Y', target_metric: 'government_yield_change', start_value: 1.85, end_value: 1.9, change_value: 5, unit: 'bp', start_at: '2026-11-01', end_at: '2026-12-01', horizon, calculation_method: 'matched', benchmark_id: 'CN_GB_10Y', source_references: ['chinabond'], data_snapshot_id: 'market:test', quality_status: 'available', calculator_version: 'p4-market-performance-v1', components: {}, limitations: [] },
      { asset_scope: 'credit_bond', instrument_id: 'CREDIT_CURVE_ALL_10Y', target_metric: 'credit_spread_change', start_value: 55, end_value: 60, change_value: horizon === '20D' ? 5 : 1, unit: 'bp', start_at: '2026-11-01', end_at: '2026-12-01', horizon, calculation_method: 'matched', benchmark_id: 'CN_GB_10Y', source_references: ['chinabond'], data_snapshot_id: 'market:test', quality_status: 'available', calculator_version: 'p4-market-performance-v1', components: {}, limitations: [] },
    ] } } })
  })
  await page.route('**/sapi/factors/backtest-overview?**', route => route.fulfill({ json: { data: { items: [], min_samples: 20, summary: { factors: 0, total_samples: 0, avg_hit_rate: 0, avg_base: 0, sufficient: 0, above_base: 0 } } } }))

  await page.goto('/returns?asset=credit')
  await expect(page.getByRole('heading', { name: '区间市场表现' })).toBeVisible()
  await page.getByRole('button', { name: '20D', exact: true }).click()
  await expect(page.getByText('信用利差变化').locator('..').getByText('+5.0bp')).toBeVisible()
  await expect(page.getByText(/结果不是策略PnL/)).toBeVisible()

  await page.goto('/backtest')
  await page.getByRole('button', { name: '国债期货', exact: true }).click()
  await expect(page.getByText('国债期货 · 样本资格不足')).toBeVisible()
  await expect(page.getByText(/不能生成价格反应、收益或策略PnL事件研究/)).toBeVisible()
})
