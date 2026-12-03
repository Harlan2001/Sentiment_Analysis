import { expect, test } from '@playwright/test'

test('筛选公共因子、查看多资产应用、下钻证据并返回原上下文', async ({ page }) => {
  await page.route('**/sapi/research-factors', route => route.fulfill({ json: { data: { factors: [{
    id: 'r-1', code: 'public.fed_rate_cut', stable_key: 'public.fed_rate_cut', name: '美联储政策利率下调',
    standard_name: '美联储政策利率下调', category: 'POLICY', factor_type: 'conceptual', namespace: 'public',
    scope_type: 'public', asset_scopes: ['cgb', 'credit', 'futures', 'ust'], status: 'active', version: 2, source: 'p3',
    activity_7d: 1, activity_30d: 1, activity_365d: 1, latest_event_at: '2024-09-18T14:00:00',
    historical_effectiveness: { status: 'insufficient_evidence', sample_count: 0 },
  }] } } }))
  await page.route('**/sapi/research-factors/r-1', route => route.fulfill({ json: { data: {
    id: 'r-1', stable_key: 'public.fed_rate_cut', namespace: 'public', standard_name: '美联储政策利率下调',
    category: 'POLICY', factor_type: 'conceptual', description: '公共货币政策因子，不绑定固定方向。', version: 2,
    status: 'active', scope_type: 'public', aliases: [{ id: 1, alias_text: '美联储降息', mapping_basis: '官方证据', fact_state_scope: 'fact', version: 2 }],
    applications: [
      { id: 1, asset_scope: 'ust', instrument_id: 'UST_10Y', target_metric: 'yield', horizon: '1D-1W', application_status: 'eligible', research_eligible: true, validation_eligible: false, forecast_eligible: false, strategy_eligible: false, limitations_json: [] },
      { id: 2, asset_scope: 'credit', instrument_id: 'CREDIT_ALL_3Y', target_metric: 'credit_spread', horizon: '1M-3M', application_status: 'insufficient_evidence', research_eligible: true, validation_eligible: false, forecast_eligible: false, strategy_eligible: false, limitations_json: ['尚未完成历史验证'] },
    ],
    events: [{ id: 10, event_id: 9, canonical_title: 'FOMC下调政策利率50个基点', event_summary: '已确认的利率决定', fact_state: 'fact', asset_scope: 'ust', instrument_id: 'UST_10Y', target_metric: 'yield', target_direction: 'down', market_effect: 'bullish', horizon: '1D-1W', driver: '政策路径下修', available_at: '2024-09-18T14:00:00', evidence: [{ id: 7, title: 'FOMC statement', excerpt: '委员会决定将目标区间下调50个基点。', source_name: 'Federal Reserve', source_url: null, source_version: 'abc123456789', available_at: '2024-09-18T14:00:00', authorization_scope: 'public' }] }],
    lifecycle: [], historical_effectiveness: [], transmissions: [], direct_conflicts: [],
  } } }))

  await page.goto('/factors?asset=ust&scope=public')
  await expect(page.getByText('美联储政策利率下调').first()).toBeVisible()
  await page.getByText('美联储政策利率下调').first().click()
  await expect(page.getByRole('heading', { name: '资产应用' })).toBeVisible()
  await expect(page.getByText('UST_10Y', { exact: true })).toBeVisible()
  await expect(page.getByText('CREDIT_ALL_3Y', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '查看证据 E7' }).click()
  await expect(page.getByText('委员会决定将目标区间下调50个基点。')).toBeVisible()
  await page.getByRole('button', { name: /返回因子详情/ }).click()
  await page.getByRole('button', { name: /返回因子/ }).click()
  await expect(page).toHaveURL(/\/factors\?asset=ust&scope=public/)
})
