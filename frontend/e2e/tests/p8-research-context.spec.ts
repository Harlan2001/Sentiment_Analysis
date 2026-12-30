import { expect, test, type Page, type Route } from '@playwright/test'

function json(route: Route, data: unknown) {
  return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ data }) })
}

async function mockWorkspace(page: Page) {
  await page.route('**/sapi/auth/status', route => route.fulfill({
    contentType: 'application/json',
    body: JSON.stringify({ auth_enabled: false, user_id: 1, is_admin: true, role: 'admin' }),
  }))
  await page.route('**/sapi/workbench/sidebar', route => json(route, { projects: [], recent_conversations: [] }))
  await page.route('**/sapi/research/platform/readiness', route => json(route, {
    liveness: 'ok', readiness: 'ready', stage: 'P8', acceptance_state: 'conditional_engineering_only',
    deterministic_research: { status: 'available' },
    external_llm: { allowed: false, business_status: 'operationally_disabled', reasons: ['LLM审批未完成'] },
    dream_strategy_execution: { allowed: false, business_status: 'operationally_disabled', reasons: ['外部授权未完成'] },
    formal_backtest_instruments: 0, blockers: [], external_probe_performed: false,
  }))
  await page.route('**/sapi/research-factors', route => json(route, { factors: [{
    id: 'r-7', code: 'UST_INFLATION', name: '美债通胀传导', category: 'MACRO', factor_type: 'qualitative',
    news_count: 8, recent_news_count: 2, activity_7d: 1, activity_30d: 2, activity_365d: 8,
    positive_count: 1, negative_count: 1, neutral_count: 0, current_direction: '中性', heat_level: '低',
    trend_7d: [0, 1, 0, 1], latest_event_at: '2026-12-04 08:00', namespace: 'ust',
    scope_type: 'asset_specific', asset_scopes: ['ust'], status: 'active', version: 3, source: 'p3',
  }] }))
  await page.route('**/sapi/research-factors/r-7', route => json(route, {
    id: 'r-7', stable_key: 'UST_INFLATION', namespace: 'ust', standard_name: '美债通胀传导',
    category: 'MACRO', factor_type: 'qualitative', description: '通胀证据与美债收益率的研究关系。',
    version: 3, status: 'active', scope_type: 'asset_specific', aliases: [], lifecycle: [], events: [],
    historical_effectiveness: [], transmissions: [], direct_conflicts: [],
    applications: [{ id: 71, asset_scope: 'ust', instrument_id: 'UST_10Y', target_metric: 'yield', horizon: '5D',
      application_status: 'restricted', research_eligible: true, validation_eligible: false,
      forecast_eligible: false, strategy_eligible: false, limitations_json: ['正式样本资格不足'] }],
  }))
  await page.route('**/sapi/discover/news**', route => json(route, { items: [], total: 0, page: 1, page_size: 20 }))
  await page.route('**/sapi/discover/market-panel', route => json(route, {
    yields: { items: [], date: null }, factors: [], ai_summary: null,
  }))
  await page.route('**/sapi/credit-spread/overview**', route => json(route, { latest: null }))
  await page.route('**/sapi/futures/overview', route => json(route, { trade_date: null, varieties: [], contracts: [], comparison: [] }))
  await page.route('**/sapi/treasury/overview**', route => json(route, { term: '10Y', latest: null, available_terms: [], series: [], curve: [] }))
  await page.route('**/sapi/portfolios**', route => json(route, { items: [], total: 0, page: 1, page_size: 20, total_pages: 1 }))
}

test('因子研究上下文可跨页、刷新并返回原筛选，平台边界如实展示', async ({ page }) => {
  await mockWorkspace(page)
  await page.goto('/factors?asset=ust&scope=asset_specific')
  await page.getByText('美债通胀传导').first().click()

  await expect(page).toHaveURL(/\/factor\/r-7\?.*asset=ust/)
  await expect(page).toHaveURL(/version=3/)
  await expect(page).toHaveURL(/return_to=/)
  await page.reload()
  await expect(page.getByText('UST_10Y')).toBeVisible()

  await page.getByRole('button', { name: '事件研究' }).click()
  await expect(page).toHaveURL(/\/backtest\?.*asset=ust/)
  await expect(page.getByRole('heading', { name: '美债 · 样本资格不足' })).toBeVisible()
  await expect(page.getByLabel('研究上下文')).toContainText('UST_10Y')
  await page.goBack()

  await page.getByRole('button', { name: '组合研究' }).click()
  await expect(page).toHaveURL(/\/portfolio\?.*instrument=UST_10Y/)
  await expect(page.getByLabel('研究上下文')).toContainText('yield')
  await page.goBack()

  await page.getByRole('button', { name: '近期表现' }).click()
  await expect(page).toHaveURL(/\/info\?.*asset=ust/)
  await expect(page).toHaveURL(/lowerTab=performance/)
  await expect(page).toHaveURL(/instrument=UST_10Y/)
  await expect(page).toHaveURL(/target_metric=yield/)
  await expect(page).toHaveURL(/horizon=5D/)

  await page.goBack()
  await page.getByRole('button', { name: /返回因子/ }).click()
  await expect(page).toHaveURL(/\/factors\?asset=ust&scope=asset_specific/)

  await page.goto('/market')
  await expect(page.locator('.market-workspace')).toBeVisible()
})

test('研究接口失败时显示错误且读取页面不提交业务写请求', async ({ page }) => {
  await mockWorkspace(page)
  const writes: string[] = []
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('request', request => {
    const path = new URL(request.url()).pathname
    if (path.startsWith('/sapi/') && request.method() !== 'GET'
      && path !== '/sapi/dashboard/behavior/batch') writes.push(path)
  })
  await page.route('**/sapi/research-factors**', route => route.fulfill({
    status: 503, json: { detail: 'development_test unavailable' },
  }))
  await page.goto('/factors?asset=ust')
  await expect(page.getByText(/失败|重试|不可用/).first()).toBeVisible()
  expect(writes).toEqual([])
  expect(errors).toEqual([])
})
