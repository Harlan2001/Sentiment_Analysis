import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { http, HttpResponse } from 'msw'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HomePage } from './HomePage'
import { createDefaultHomeLayout } from './homeLayout'
import { API_PREFIX } from '@/api/client'
import { server } from '@/test/server'
import { renderWithProviders } from '@/test/render'

const calls = {
  layoutGet: 0,
  market: 0,
  rankings: 0,
  watchlist: 0,
  portfolios: 0,
  tasks: 0,
}
const putBodies: Array<{ expected_revision: number }> = []

function json(data: unknown, status = 200) {
  return HttpResponse.json({ data }, { status })
}

function installHandlers() {
  server.use(
    http.get(`${API_PREFIX}/workbench/home/layout`, () => {
      calls.layoutGet += 1
      return json({ config: null, revision: 0, updated_at: null })
    }),
    http.put(`${API_PREFIX}/workbench/home/layout`, async ({ request }) => {
      const body = (await request.json()) as { expected_revision: number; config: unknown }
      putBodies.push(body)
      return json({ config: body.config, revision: body.expected_revision + 1, updated_at: '2026-12-01T01:00:00Z' })
    }),
    http.get(`${API_PREFIX}/discover/market-panel`, () => {
      calls.market += 1
      return json({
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
    }),
    http.get(`${API_PREFIX}/credit-spread/overview`, () =>
      json({
        latest: { date: '2026-11-20', credit: 2, gov: 1.8, spread_bp: 20 },
        series: [
          { date: '2026-11-19', credit: 2.01, gov: 1.82, spread_bp: 19 },
          { date: '2026-11-20', credit: 2, gov: 1.8, spread_bp: 20 },
        ],
        available_terms: ['10Y'],
      })
    ),
    http.get(`${API_PREFIX}/futures/overview`, () =>
      json({ trade_date: '2026-11-20', varieties: [], comparison: [{ variety: 'T', ratio: 1.1 }] })
    ),
    http.get(`${API_PREFIX}/futures/trend`, () =>
      json({
        variety: 'T',
        series: [
          { date: '2026-11-19', ratio: 1 },
          { date: '2026-11-20', ratio: 1.1 },
        ],
      })
    ),
    http.get(`${API_PREFIX}/treasury/overview`, () =>
      json({
        latest: { date: '2026-11-20', us: 4.2, cn: 1.8, spread_bp: -240 },
        series: [
          { date: '2026-11-19', us: 4.19 },
          { date: '2026-11-20', us: 4.2 },
        ],
      })
    ),
    http.get(`${API_PREFIX}/discover/news`, () =>
      json({
        items: [
          {
            id: 7,
            title: '央行开展公开市场操作',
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
          },
        ],
        total: 1,
        page: 1,
        page_size: 6,
        total_pages: 1,
      })
    ),
    http.get(`${API_PREFIX}/discover/recommend-rankings`, () => {
      calls.rankings += 1
      return json({
        days: 7,
        top_news: [],
        hot_factors: [{ id: 42, name: '资金面宽松', category: 'LIQUIDITY', news_count: 3, hit_rate: null }],
        direction_board: { positive: [], negative: [] },
        category_distribution: [],
      })
    }),
    http.get(`${API_PREFIX}/watchlist`, () => {
      calls.watchlist += 1
      return json({ items: [] })
    }),
    http.get(`${API_PREFIX}/portfolios`, () => {
      calls.portfolios += 1
      return json({ items: [], total: 0, page: 1, page_size: 3, total_pages: 0 })
    }),
    http.get(`${API_PREFIX}/workbench/computer/tasks`, () => {
      calls.tasks += 1
      return json({
        items: [],
        total: 0,
        page: 1,
        page_size: 5,
        total_pages: 0,
        totals: { total: 0 },
        status_counts: {},
      })
    })
  )
}

beforeEach(() => {
  Object.keys(calls).forEach((key) => {
    calls[key as keyof typeof calls] = 0
  })
  putBodies.length = 0
  localStorage.clear()
  localStorage.setItem('home-guide:v1:shared-admin', 'dismissed')
  localStorage.setItem('home-guide:v1:visitor', 'dismissed')
  vi.stubGlobal(
    'matchMedia',
    vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })
  )
  Element.prototype.scrollIntoView = vi.fn()
  installHandlers()
})

afterEach(() => vi.unstubAllGlobals())

describe('HomePage', () => {
  it('renders real public data, removes demo values and shares queries', async () => {
    renderWithProviders(<HomePage />, { route: '/home' })

    expect(await screen.findByText('央行开展公开市场操作')).toBeInTheDocument()
    expect(screen.getByText('1.800%')).toBeInTheDocument()
    expect(screen.getAllByText('数据截至 2026-11-20').length).toBeGreaterThan(0)
    expect(screen.queryByText('1.842%')).not.toBeInTheDocument()
    expect(screen.getByText('资金面宽松')).toBeInTheDocument()
    expect(await screen.findByText('还没有关注内容')).toBeInTheDocument()
    await waitFor(() => expect(calls.layoutGet).toBe(1))
    expect(calls.market).toBe(1)
    expect(calls.rankings).toBe(1)
    expect(calls.watchlist).toBe(1)
    expect(calls.portfolios).toBe(1)
    expect(calls.tasks).toBe(1)
  })

  it('does not issue account queries for visitors and opens login on customize', async () => {
    server.use(
      http.get(`${API_PREFIX}/auth/status`, () => HttpResponse.json({ auth_enabled: true, authenticated: false }))
    )
    const loginListener = vi.fn()
    window.addEventListener('bondsense-open-login', loginListener)
    const user = userEvent.setup()
    renderWithProviders(<HomePage />, { route: '/home' })

    expect(await screen.findByText('央行开展公开市场操作')).toBeInTheDocument()
    expect(screen.getAllByText('登录后查看个人研究内容')).toHaveLength(3)
    expect(calls.layoutGet).toBe(0)
    expect(calls.watchlist).toBe(0)
    expect(calls.portfolios).toBe(0)
    expect(calls.tasks).toBe(0)
    await user.click(screen.getByRole('button', { name: '登录后自定义' }))
    expect(loginListener).toHaveBeenCalledTimes(1)
    window.removeEventListener('bondsense-open-login', loginListener)
  })

  it('keeps public cards usable but disables saving when layout read fails', async () => {
    server.use(
      http.get(`${API_PREFIX}/workbench/home/layout`, () =>
        HttpResponse.json({ detail: 'unavailable' }, { status: 500 })
      )
    )
    renderWithProviders(<HomePage />, { route: '/home' })

    expect(await screen.findByText('央行开展公开市场操作', undefined, { timeout: 10000 })).toBeInTheDocument()
    expect(await screen.findByText(/个性化布局暂不可用/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '自定义工作台' })).toBeDisabled()
  })

  it('unmounts hidden widgets and skips their queries', async () => {
    const config = createDefaultHomeLayout()
    const keep = config.layouts.desktop.items.find((item) => item.id === 'top_news')!
    const mobileKeep = config.layouts.mobile.items.find((item) => item.id === 'top_news')!
    config.layouts.desktop.items = [keep]
    config.layouts.mobile.items = [mobileKeep]
    server.use(
      http.get(`${API_PREFIX}/workbench/home/layout`, () =>
        json({ config, revision: 4, updated_at: '2026-11-30T00:00:00Z' })
      )
    )

    renderWithProviders(<HomePage />, { route: '/home' })

    expect(await screen.findByText('央行开展公开市场操作')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('市场有什么变化？')).not.toBeInTheDocument())
    expect(calls.market).toBe(0)
    expect(calls.rankings).toBe(0)
    expect(calls.watchlist).toBe(0)
  })

  it('retains an edit draft after a failed save', async () => {
    server.use(
      http.put(`${API_PREFIX}/workbench/home/layout`, () =>
        HttpResponse.json({ detail: 'save failed' }, { status: 500 })
      )
    )
    const user = userEvent.setup()
    renderWithProviders(<HomePage />, { route: '/home' })
    await screen.findByText('央行开展公开市场操作')
    await waitFor(() => expect(screen.getByRole('button', { name: '自定义工作台' })).toBeEnabled())
    await user.click(screen.getByRole('button', { name: '自定义工作台' }))
    await user.click(screen.getByRole('button', { name: '隐藏市场有什么变化？' }))
    await user.click(screen.getByRole('button', { name: '保存布局' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('save failed')
    expect(screen.getByText('自定义工作台')).toBeInTheDocument()
    expect(screen.queryByText('市场有什么变化？')).not.toBeInTheDocument()
  })

  it('does not silently overwrite a newer layout after a conflict', async () => {
    const latest = createDefaultHomeLayout()
    server.use(
      http.put(`${API_PREFIX}/workbench/home/layout`, () => json({ detail: 'conflict' }, 409)),
      http.get(`${API_PREFIX}/workbench/home/layout`, () =>
        json({ config: latest, revision: 8, updated_at: '2026-12-01T00:00:00Z' })
      )
    )
    const user = userEvent.setup()
    renderWithProviders(<HomePage />, { route: '/home' })
    await screen.findByText('央行开展公开市场操作')
    await waitFor(() => expect(screen.getByRole('button', { name: '自定义工作台' })).toBeEnabled())
    await user.click(screen.getByRole('button', { name: '自定义工作台' }))
    await user.click(screen.getByRole('button', { name: '隐藏市场有什么变化？' }))
    await user.click(screen.getByRole('button', { name: '保存布局' }))

    expect(await screen.findByText('另一设备或标签页已更新布局')).toBeInTheDocument()
    expect(screen.queryByText('市场有什么变化？')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '加载最新并放弃草稿' }))
    await waitFor(() => expect(screen.getByText('市场有什么变化？')).toBeInTheDocument())
    expect(screen.queryByText('保存布局')).not.toBeInTheDocument()
  })

  it('overwrites with the preserved draft only after explicit confirmation', async () => {
    const latest = createDefaultHomeLayout()
    const bodies: Array<{ expected_revision: number; config: ReturnType<typeof createDefaultHomeLayout> }> = []
    server.use(
      http.get(`${API_PREFIX}/workbench/home/layout`, () =>
        json({ config: latest, revision: 8, updated_at: '2026-12-01T00:00:00Z' })
      ),
      http.put(`${API_PREFIX}/workbench/home/layout`, async ({ request }) => {
        const body = (await request.json()) as (typeof bodies)[number]
        bodies.push(body)
        if (bodies.length === 1) return HttpResponse.json({ detail: 'conflict' }, { status: 409 })
        return json({ config: body.config, revision: 9, updated_at: '2026-12-01T01:00:00Z' })
      })
    )
    const user = userEvent.setup()
    renderWithProviders(<HomePage />, { route: '/home' })
    await screen.findByText('央行开展公开市场操作')
    await waitFor(() => expect(screen.getByRole('button', { name: '自定义工作台' })).toBeEnabled())
    await user.click(screen.getByRole('button', { name: '自定义工作台' }))
    await user.click(screen.getByRole('button', { name: '隐藏市场有什么变化？' }))
    await user.click(screen.getByRole('button', { name: '保存布局' }))
    await screen.findByText('另一设备或标签页已更新布局')
    await user.click(screen.getByRole('button', { name: '确认用当前草稿覆盖' }))

    await waitFor(() => expect(screen.queryByRole('button', { name: '保存布局' })).not.toBeInTheDocument())
    expect(bodies).toHaveLength(2)
    expect(bodies[1].expected_revision).toBe(8)
    expect(bodies[1].config.layouts.desktop.items.some((item) => item.id === 'market_snapshot')).toBe(false)
    expect(screen.queryByText('市场有什么变化？')).not.toBeInTheDocument()
  })

  it('dismisses the guide locally without saving layout', async () => {
    localStorage.removeItem('home-guide:v1:shared-admin')
    const user = userEvent.setup()
    renderWithProviders(<HomePage />, { route: '/home' })
    await screen.findByText('央行开展公开市场操作')
    const skip = await screen.findByRole('button', { name: '跳过' })
    await user.click(skip)

    expect(localStorage.getItem('home-guide:v1:shared-admin')).toBe('dismissed')
    expect(putBodies).toHaveLength(0)
  })

  it('navigates guide steps with highlight tracking and closes cleanly on Escape', async () => {
    const user = userEvent.setup()
    const { container } = renderWithProviders(<HomePage />, { route: '/home' })
    await screen.findByText('央行开展公开市场操作')

    await user.click(screen.getByRole('button', { name: '使用引导' }))
    expect(await screen.findByText('三步递进研究路径')).toBeInTheDocument()
    expect(container.querySelector('.home-research-path')).toHaveClass('home-guide-highlight')

    await user.click(screen.getByRole('button', { name: '下一步' }))
    expect(await screen.findByText('先看四资产市场变化')).toBeInTheDocument()
    expect(container.querySelector('.home-research-path')).not.toHaveClass('home-guide-highlight')
    expect(container.querySelector('[data-home-widget="market_snapshot"]')).toHaveClass('home-guide-highlight')

    await user.click(screen.getByRole('button', { name: '上一步' }))
    expect(await screen.findByText('三步递进研究路径')).toBeInTheDocument()

    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('complementary', { name: '首页使用引导' })).not.toBeInTheDocument())
    expect(container.querySelector('.home-guide-highlight')).toBeNull()
  })
})
