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
    if (path === '/sapi/credit-spread/overview') return respond({
      latest: { date: '2026-11-20', credit: 2, gov: 1.8, spread_bp: 20 },
      series: [{ date: '2026-11-19', spread_bp: 19 }, { date: '2026-11-20', spread_bp: 20 }],
    })
    if (path === '/sapi/futures/overview') return respond({ trade_date: '2026-11-20', varieties: [], comparison: [{ variety: 'T', ratio: 1.1 }] })
    if (path === '/sapi/futures/trend') return respond({ series: [{ date: '2026-11-19', ratio: 1 }, { date: '2026-11-20', ratio: 1.1 }] })
    if (path === '/sapi/treasury/overview') return respond({
      latest: { date: '2026-11-20', us: 4.2, cn: 1.8, spread_bp: -240 },
      series: [{ date: '2026-11-19', us: 4.19 }, { date: '2026-11-20', us: 4.2 }],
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
