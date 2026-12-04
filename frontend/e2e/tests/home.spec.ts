import { expect, test, type Page } from '@playwright/test'
import { createDefaultHomeLayout, type HomeLayoutConfig } from '../../src/features/home/homeLayout'

async function mockApis(page: Page) {
  const state: { saved: HomeLayoutConfig | null; revision: number; puts: HomeLayoutConfig[] } = {
    saved: null,
    revision: 0,
    puts: [],
  }
  await page.addInitScript(() => localStorage.setItem('home-guide:v1:shared-admin', 'dismissed'))
  await page.route('**/sapi/**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    const respond = (data: unknown, status = 200) => route.fulfill({
      status,
      contentType: 'application/json',
      body: JSON.stringify({ data }),
    })
    const respondRaw = (data: unknown) => route.fulfill({
      contentType: 'application/json', body: JSON.stringify(data),
    })
    if (path === '/sapi/auth/status') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ auth_enabled: false, user_id: 1, is_admin: true, role: 'admin' }) })
    }
    if (path === '/sapi/workbench/home/layout') {
      if (request.method() === 'PUT') {
        const body = request.postDataJSON() as { expected_revision: number; config: HomeLayoutConfig }
        if (body.expected_revision !== state.revision) return respond({ detail: 'conflict' }, 409)
        state.saved = body.config
        state.revision += 1
        state.puts.push(body.config)
        return respond({ config: state.saved, revision: state.revision, updated_at: '2026-12-01T01:00:00Z' })
      }
      return respond({ config: state.saved, revision: state.revision, updated_at: state.revision ? '2026-12-01T01:00:00Z' : null })
    }
    if (path === '/sapi/workbench/sidebar') return respond({ projects: [], recent_conversations: [] })
    if (path === '/sapi/discover/market-panel') return respond({
      generated_at: '2026-12-01T00:00:00Z',
      yields: {
        data_as_of: '2026-11-20', update_date: '2026-11-20', spread_10y2y: null,
        items: [{ period: '10Y', label: '10年', value: 1.8, diff_bp: -2, direction: 'down', latest_trade_date: '2026-11-20', sparkline: { dates: ['11-19', '11-20'], values: [1.82, 1.8] } }],
      },
      factors: [], ai_summary: null,
    })
    const researchMarketMatch = path.match(
      /^\/sapi\/research\/(cn_gov_bond|credit_bond|cn_treasury_futures|us_treasury)\/market$/,
    )
    if (researchMarketMatch) {
      const asset = researchMarketMatch[1]
      const selector = asset === 'cn_treasury_futures' ? 'T' : '10Y'
      const unit = asset === 'credit_bond' ? 'bp' : '%'
      const latestValue = asset === 'credit_bond' ? 20 : 1.8
      const observation = (date: string, value: number) => ({
        observed_at: date,
        value,
        unit,
        components: {},
      })
      return respond({
        asset_scope: asset,
        display_name: asset,
        default_instrument: selector,
        source: { code: asset, name: 'E2E 数据源' },
        observed_at: '2026-11-20',
        published_at: '2026-11-20',
        available_at: '2026-11-20',
        ingested_at: '2026-11-20',
        timezone: 'Asia/Shanghai',
        calendar: 'CN_BOND',
        quality: {
          status: 'fresh',
          latest_observation: '2026-11-20',
          warnings: [],
          stale_after_days: null,
        },
        instruments: [{
          instrument_id: `${selector}_E2E`,
          label: selector,
          selector,
          metric: 'yield',
          unit,
          latest: observation('2026-11-20', latestValue),
          previous: observation('2026-11-19', latestValue + 0.02),
          change_value: -2,
          change_unit: 'bp',
          series: [
            observation('2026-11-19', latestValue + 0.02),
            observation('2026-11-20', latestValue),
          ],
          metadata: {},
        }],
        details: {
          contracts: asset === 'cn_treasury_futures'
            ? [{ contract: 'T2512', variety: 'T' }]
            : [],
        },
      })
    }
    if (path === '/sapi/credit-spread/overview') return respond({
      latest: { date: '2026-11-20', credit: 2, gov: 1.8, spread_bp: 20 },
      series: [{ date: '2026-11-19', spread_bp: 19 }, { date: '2026-11-20', spread_bp: 20 }],
      available_terms: ['10Y'],
    })
    if (path === '/sapi/futures/overview') return respond({ trade_date: '2026-11-20', varieties: [], comparison: [{ variety: 'T', ratio: 1.1 }] })
    if (path === '/sapi/futures/trend') return respond({ series: [{ date: '2026-11-19', ratio: 1 }, { date: '2026-11-20', ratio: 1.1 }] })
    if (path === '/sapi/treasury/overview') return respond({
      latest: { date: '2026-11-20', us: 4.2, cn: 1.8, spread_bp: -240 },
      series: [{ date: '2026-11-19', us: 4.19 }, { date: '2026-11-20', us: 4.2 }],
      available_terms: ['10Y'],
    })
    if (path === '/sapi/discover/news') return respond({
      items: [{
        id: 7, title: '央行开展公开市场操作', summary: '', pub_time: '2026-11-20T09:00:00+08:00', source: 'test', source_name: '测试来源', thumbnail: null,
        direction: 'positive', reason: '', factors: [], importance_score: 80, final_score: 78, score_signals: null, top_category: null,
      }], total: 1, page: 1, page_size: 6, total_pages: 1,
    })
    if (path === '/sapi/discover/recommend-rankings') return respond({
      days: 7, top_news: [], hot_factors: [{ id: 42, name: '资金面宽松', category: 'LIQUIDITY', news_count: 3, hit_rate: null }],
      direction_board: { positive: [], negative: [] }, category_distribution: [],
    })
    if (path === '/sapi/watchlist') return respond({ items: [] })
    if (path === '/sapi/portfolios') return respond({ items: [], total: 0, page: 1, page_size: 3, total_pages: 0 })
    if (path === '/sapi/workbench/computer/tasks') return respond({ items: [], total: 0, page: 1, page_size: 5, total_pages: 0, totals: { total: 0 }, status_counts: {} })
    if (path === '/sapi/dashboard/core') return respondRaw({
      generated_at: '2026-12-01T00:00:00Z', service_status: { mysql: { status: 'ok' } },
      top_cards: { news_total: 0, analyzed: 0, pending: 0, factor_total: 0, yield_days: 0 },
      news: { total: 0, trend_7d: [], source_distribution: [], latest_per_source: [] },
      analysis: { analyzed: 0, pending: 0, coverage_pct: 0, model_distribution: [], direction_7d: [], valid_analysis_pct: 0, timeliness_diff_hours: null },
      factor: { total: 0, category_distribution: [], type_distribution: [], new_factors_7d: 0, new_factors_trend_7d: [], association_coverage_pct: 0, update_timeliness_diff_minutes: null },
      vector: { indexed_count: 0, pending_count: 0, coverage_pct: 0 },
      yield: { date_min: null, date_max: null, coverage_days: 0, period_completeness: [], latest_yields: [] },
      forecast: { total_reports: 0, latest_date: null, coverage_30d: [] },
      research: { total: 0, analyzed: 0, bullish: 0, bearish: 0, neutral: 0 },
    })
    if (path === '/sapi/dashboard/behavior-stats') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({
        active_users_today: 1, sessions_today: 2, avg_duration_7d: 120, top_page: '/home',
        activity_trend: [{ date: '2026-11-19', dau: 1, sessions: 1 }, { date: '2026-11-20', dau: 1, sessions: 2 }],
        hourly_heatmap: [{ hour: 9, day_of_week: 1, count: 2 }, { hour: 10, day_of_week: 1, count: 1 }],
        page_distribution: [{ page_route: '/home', page_title: '首页', count: 3 }],
        page_avg_duration: [{ page_route: '/home', avg_sec: 120 }],
      }) })
    }
    if (path === '/sapi/dashboard/behavior-logs') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ items: [], total: 0, limit: 100, offset: 0, total_pages: 0 }) })
    }
    return respond({ items: [] })
  })
  return state
}

test('real mouse drag and resize persist geometry through reload', async ({ page }) => {
  const state = await mockApis(page)
  const pageErrors: string[] = []
  page.on('pageerror', (error) => pageErrors.push(error.message))
  await page.goto('/home')
  await expect(page.getByText('央行开展公开市场操作')).toBeVisible()
  await expect(page.locator('.home-rgl-grid')).toBeVisible()
  const customize = page.getByRole('button', { name: '自定义工作台' })
  await expect(customize).toBeEnabled()
  const original = createDefaultHomeLayout()
  await customize.click()

  const item = page.locator('[data-rgl-item="top_news"]')
  const dragHandle = item.locator('.home-drag-handle')
  await dragHandle.evaluate((element) => element.scrollIntoView({ block: 'center' }))
  const dragBox = await dragHandle.boundingBox()
  expect(dragBox).not.toBeNull()
  await page.mouse.move(dragBox!.x + dragBox!.width / 2, dragBox!.y + dragBox!.height / 2)
  await page.mouse.down()
  await page.mouse.move(dragBox!.x + 90, dragBox!.y + 180, { steps: 12 })
  await page.mouse.up()
  await expect(page.getByRole('button', { name: '保存布局' })).toBeEnabled()

  const resizeHandle = item.locator('.react-resizable-handle-se')
  await resizeHandle.evaluate((element) => element.scrollIntoView({ block: 'center' }))
  const resizeBox = await resizeHandle.boundingBox()
  expect(resizeBox).not.toBeNull()
  await page.mouse.move(resizeBox!.x + resizeBox!.width / 2, resizeBox!.y + resizeBox!.height / 2)
  await page.mouse.down()
  await page.mouse.move(resizeBox!.x + 60, resizeBox!.y + 70, { steps: 8 })
  await page.mouse.up()
  await expect(page.getByRole('button', { name: '保存布局' })).toBeEnabled()

  const savedResponse = page.waitForResponse((response) => response.url().includes('/sapi/workbench/home/layout') && response.request().method() === 'PUT')
  await page.getByRole('button', { name: '保存布局' }).click()
  await savedResponse
  await expect(page.locator('.home-editor')).toHaveCount(0)
  expect(state.puts).toHaveLength(1)
  expect(state.puts[0]).not.toEqual(original)

  const grid = page.locator('.home-rgl-grid')
  const beforeGrid = await grid.boundingBox()
  const beforeItem = await item.boundingBox()
  await page.reload()
  await expect(page.getByText('央行开展公开市场操作')).toBeVisible()
  const reloadedItem = page.locator('[data-rgl-item="top_news"]')
  await expect(reloadedItem).toBeVisible()
  const afterGrid = await page.locator('.home-rgl-grid').boundingBox()
  const afterItem = await reloadedItem.boundingBox()
  expect(beforeGrid && beforeItem && afterGrid && afterItem).toBeTruthy()
  expect(afterItem!.x - afterGrid!.x).toBeCloseTo(beforeItem!.x - beforeGrid!.x, 0)
  expect(afterItem!.y - afterGrid!.y).toBeCloseTo(beforeItem!.y - beforeGrid!.y, 0)
  expect(afterItem!.width).toBeCloseTo(beforeItem!.width, 0)
  expect(afterItem!.height).toBeCloseTo(beforeItem!.height, 0)
  expect(pageErrors).toEqual([])
})

test('root route opens the research home', async ({ page }) => {
  await mockApis(page)
  await page.goto('/')
  await expect(page).toHaveURL(/\/home$/)
  await expect(page.locator('.research-home')).toBeVisible()
  await expect(page.getByText('央行开展公开市场操作')).toBeVisible()
})

test('modular ECharts renders market SVG charts without runtime errors', async ({ page }) => {
  await mockApis(page)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()) })
  await page.goto('/info')
  await expect(page.locator('.market-data-overview-card')).toHaveCount(4)
  expect(errors).toEqual([])
  await expect(page.locator('.market-data-overview-card svg').first()).toBeVisible()
  expect(errors).toEqual([])
})

test('monitor-only heatmap and sunburst charts load on demand', async ({ page }) => {
  await mockApis(page)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()) })
  await page.goto('/home')
  await page.locator('.account-button').click()
  await page.getByRole('button', { name: /监控看板/ }).click()
  expect(errors).toEqual([])
  await expect(page.getByRole('dialog', { name: '监控看板' })).toBeVisible()
  await page.getByRole('button', { name: '用户与使用' }).click()
  await expect(page.getByText('时段热力分布')).toBeVisible()
  await expect(page.locator('.monitor-drawer svg').first()).toBeVisible()
  expect(errors).toEqual([])
})

test('390px mobile grid stays within the viewport', async ({ page }) => {
  await mockApis(page)
  await page.setViewportSize({ width: 390, height: 800 })
  await page.goto('/home')
  await expect(page.getByText('央行开展公开市场操作')).toBeVisible()
  await expect(page.locator('.home-rgl-grid.is-mobile')).toBeVisible()
  const overflow = await page.evaluate(() => {
    const items = [...document.querySelectorAll('.home-rgl-item')].map((element) => {
      const rect = element.getBoundingClientRect()
      return { left: rect.left, right: rect.right }
    })
    return {
      page: document.documentElement.scrollWidth - window.innerWidth,
      items: items.filter((item) => item.left < -1 || item.right > window.innerWidth + 1),
    }
  })
  expect(overflow.page).toBeLessThanOrEqual(0)
  expect(overflow.items).toEqual([])
})
