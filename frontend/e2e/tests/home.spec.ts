import { expect, test, type Page } from '@playwright/test'

async function mockApis(page: Page) {
  await page.route('**/sapi/**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    const respond = (data: unknown, status = 200) =>
      route.fulfill({
        status,
        contentType: 'application/json',
        body: JSON.stringify({ data }),
      })
    const respondRaw = (data: unknown) =>
      route.fulfill({
        contentType: 'application/json',
        body: JSON.stringify(data),
      })
    if (path === '/sapi/auth/status') {
      return route.fulfill({
        contentType: 'application/json',
        body: JSON.stringify({ auth_enabled: false, user_id: 1, is_admin: true, role: 'admin' }),
      })
    }
    if (path === '/sapi/workbench/sidebar') return respond({ projects: [], recent_conversations: [] })
    if (path === '/sapi/discover/market-panel')
      return respond({
        generated_at: '2026-12-01T00:00:00Z',
        yields: {
          data_as_of: '2026-11-20',
          update_date: '2026-11-20',
          spread_10y2y: null,
          items: [
            {
              period: '10Y',
              label: '10年',
              value: 1.8,
              diff_bp: -2,
              direction: 'down',
              latest_trade_date: '2026-11-20',
              sparkline: { dates: ['11-19', '11-20'], values: [1.82, 1.8] },
            },
          ],
        },
        factors: [],
        ai_summary: null,
      })
    const researchMarketMatch = path.match(
      /^\/sapi\/research\/(cn_gov_bond|credit_bond|cn_treasury_futures|us_treasury)\/market$/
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
        instruments: [
          {
            instrument_id: `${selector}_E2E`,
            label: selector,
            selector,
            metric: 'yield',
            unit,
            latest: observation('2026-11-20', latestValue),
            previous: observation('2026-11-19', latestValue + 0.02),
            change_value: -2,
            change_unit: 'bp',
            series: [observation('2026-11-19', latestValue + 0.02), observation('2026-11-20', latestValue)],
            metadata: {},
          },
        ],
        details: {
          contracts: asset === 'cn_treasury_futures' ? [{ contract: 'T2512', variety: 'T' }] : [],
        },
      })
    }
    if (path === '/sapi/discover/news')
      return respond({
        items: Array.from({ length: 5 }, (_, i) => ({
          id: 7 + i,
          title: i ? '公开市场操作'.repeat(12) : '央行开展公开市场操作',
          summary: '',
          pub_time: '2026-11-20T09:00:00+08:00',
          source: 'test',
          source_name: '测试来源',
          thumbnail: null,
          direction: 'positive',
          reason: '',
          factors: [],
          importance_score: 80,
          final_score: 78,
          score_signals: null,
          top_category: null,
        })),
        total: 5,
        page: 1,
        page_size: 5,
        total_pages: 1,
      })
    if (path === '/sapi/discover/recommend-rankings')
      return respond({
        days: 7,
        top_news: [],
        hot_factors: [{ id: 42, name: '资金面宽松', category: 'LIQUIDITY', news_count: 3, hit_rate: null }],
        direction_board: { positive: [], negative: [] },
        category_distribution: [],
      })
    if (path === '/sapi/dashboard/core')
      return respondRaw({
        generated_at: '2026-12-01T00:00:00Z',
        service_status: { mysql: { status: 'ok' } },
        top_cards: { news_total: 0, analyzed: 0, pending: 0, factor_total: 0, yield_days: 0 },
        news: { total: 0, trend_7d: [], source_distribution: [], latest_per_source: [] },
        analysis: {
          analyzed: 0,
          pending: 0,
          coverage_pct: 0,
          model_distribution: [],
          direction_7d: [],
          valid_analysis_pct: 0,
          timeliness_diff_hours: null,
        },
        factor: {
          total: 0,
          category_distribution: [],
          type_distribution: [],
          new_factors_7d: 0,
          new_factors_trend_7d: [],
          association_coverage_pct: 0,
          update_timeliness_diff_minutes: null,
        },
        vector: { indexed_count: 0, pending_count: 0, coverage_pct: 0 },
        yield: { date_min: null, date_max: null, coverage_days: 0, period_completeness: [], latest_yields: [] },
        forecast: { total_reports: 0, latest_date: null, coverage_30d: [] },
        research: { total: 0, analyzed: 0, bullish: 0, bearish: 0, neutral: 0 },
      })
    if (path === '/sapi/dashboard/behavior-stats') {
      return route.fulfill({
        contentType: 'application/json',
        body: JSON.stringify({
          active_users_today: 1,
          sessions_today: 2,
          avg_duration_7d: 120,
          top_page: '/home',
          activity_trend: [
            { date: '2026-11-19', dau: 1, sessions: 1 },
            { date: '2026-11-20', dau: 1, sessions: 2 },
          ],
          hourly_heatmap: [
            { hour: 9, day_of_week: 1, count: 2 },
            { hour: 10, day_of_week: 1, count: 1 },
          ],
          page_distribution: [{ page_route: '/home', page_title: '首页', count: 3 }],
          page_avg_duration: [{ page_route: '/home', avg_sec: 120 }],
        }),
      })
    }
    if (path === '/sapi/dashboard/behavior-logs') {
      return route.fulfill({
        contentType: 'application/json',
        body: JSON.stringify({ items: [], total: 0, limit: 100, offset: 0, total_pages: 0 }),
      })
    }
    return respond({ items: [] })
  })
}

for (const [width, height] of [
  [1280, 720],
  [1440, 900],
]) {
  test(`home at ${width}×${height} keeps the full overview visible and the original AI dock usable`, async ({
    page,
  }) => {
    await mockApis(page)
    await page.setViewportSize({ width, height })
    await page.goto('/home')
    await expect(page.locator('.topbar-title')).toHaveText('首页')
    await expect(page.getByRole('button', { name: '切换主题与字号' })).toBeVisible()
    await expect(page.getByText('央行开展公开市场操作')).toBeVisible()
    await expect(page.locator('.home-overview .home-widget-card')).toHaveCount(6)
    await expect(page.locator('.home-overview a[href^="/news/"]:visible')).toHaveCount(5)
    await expect(page.locator('.home-overview .quote-spark')).toHaveCount(4)
    await expect(page.locator('.yield-plot svg')).toBeVisible()
    await page.getByRole('button', { name: '10Y 走势' }).click()
    await expect(page.getByRole('button', { name: '10Y 走势' })).toHaveAttribute('aria-pressed', 'true')
    await expect(page.getByRole('navigation', { name: '研究工具' }).getByRole('link')).toHaveCount(9)
    const scroll = page.locator('.home-chat-scroll')
    expect(await scroll.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
    // 滚到底部验证底部研究工具与可视区内链接均未被浮动 ✦ 问 AI 按钮遮挡
    await scroll.evaluate((el) => {
      el.scrollTop = el.scrollHeight
    })
    const covered = await page.locator('.home-overview a:visible').evaluateAll((links) => {
      const scrollEl = document.querySelector('.home-chat-scroll')
      const scrollRect = scrollEl?.getBoundingClientRect() ?? { top: 0, bottom: window.innerHeight, left: 0, right: window.innerWidth }
      return links
        .filter((el) => {
          const box = el.getBoundingClientRect()
          if (box.width === 0 || box.height === 0) return false
          const cardRect = el.closest('.home-widget-card')?.getBoundingClientRect()
          const clipTop = Math.max(scrollRect.top, cardRect?.top ?? 0)
          const clipBottom = Math.min(scrollRect.bottom, cardRect?.bottom ?? window.innerHeight)
          const cx = box.x + box.width / 2
          const cy = box.y + box.height / 2
          if (cx < scrollRect.left || cx > scrollRect.right || cy < clipTop + 2 || cy > clipBottom - 2) return false
          const topEl = document.elementFromPoint(cx, cy)
          return !topEl || !el.contains(topEl)
        })
        .map((el) => el.textContent)
    })
    expect(covered).toEqual([])
    // 同时明确验证底部「研究工具」的 9 个链接滚到底部后全部暴露在可视区内且未被遮挡
    const toolsCovered = await page.getByRole('navigation', { name: '研究工具' }).getByRole('link').evaluateAll((links) =>
      links
        .filter((el) => {
          const box = el.getBoundingClientRect()
          const topEl = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2)
          return !topEl || !el.contains(topEl)
        })
        .map((el) => el.textContent)
    )
    expect(toolsCovered).toEqual([])
    await page.locator('.home-chat-fab button').first().click()
    await expect(page.locator('.home-chat-popover')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.locator('.home-chat-popover')).toBeHidden()
    await page.getByRole('link', { name: '政策解读' }).click()
    await expect(page).toHaveURL(/\/computer\/policy$/)
  })
}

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
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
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
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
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
