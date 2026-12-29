import { beforeEach, describe, expect, it, vi } from 'vitest'
import { http, HttpResponse } from 'msw'
import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HomePage } from './HomePage'
import { API_PREFIX as api } from '@/api/client'
import { server } from '@/test/server'
import { renderWithProviders } from '@/test/render'

vi.mock('@/components/ECharts', () => ({
  default: ({ option }: { option: { series: { data: (number | null)[] }[] } }) => (
    <output data-testid="curve">{JSON.stringify(option.series.map((s) => s.data))}</output>
  ),
}))

const getLayout = vi.fn()
const personal = vi.fn()
const quotes = vi.fn()
const today = '2026-11-20'
const prior = '2026-11-19'
function json(data: unknown) {
  return HttpResponse.json({ data })
}
function mount() {
  renderWithProviders(<HomePage />, { route: '/home' })
}
beforeEach(() => {
  vi.clearAllMocks()
  window.localStorage.clear()
  Object.defineProperty(window, 'innerWidth', { writable: true, configurable: true, value: 1440 })
  server.use(
    http.all(api + '/workbench/home/layout', () => {
      getLayout()
      return json({ config: null })
    }),
    http.get(api + '/research/:asset/market', ({ request, params }) => {
      const selector = new URL(request.url).searchParams.get('selector')
      quotes(params.asset, selector)
      if (params.asset === 'cn_gov_bond') {
        return json({
          quality: { status: 'fresh', warnings: [] },
          observed_at: today,
          instruments: ['2Y', '10Y', '30Y'].map((selector, i) => {
            const latest = { observed_at: i === 2 ? prior : today, value: i === 1 ? 0 : i + 1 }
            return {
              selector,
              latest,
              change_value: 0,
              series: i === 2 ? [latest] : [{ observed_at: prior, value: i + 1.5 }, latest],
            }
          }),
        })
      }
      const stale = params.asset === 'us_treasury'
      const isCredit = params.asset === 'credit_bond'
      const isFutures = params.asset === 'cn_treasury_futures'
      return json({
        quality: { status: stale ? 'stale' : 'fresh', warnings: [] },
        instruments: [
          {
            selector,
            series: [],
            latest: {
              value: isFutures ? 0.8878 : stale ? 4.2 : 0,
              observed_at: stale ? prior : today,
              components: isCredit ? { credit_yield: 1.61, gov_yield: 1.52 } : stale ? { cn_us_spread_bp: -240.5 } : {},
            },
            change_value: isFutures ? -0.0009 : stale ? null : 0,
          },
        ],
        details: isFutures
          ? { comparison: [{ variety: 'T', long_total: 304842, short_total: 343377, ratio: 0.8878 }] }
          : {},
      })
    }),
    http.get(api + '/discover/news', () =>
      json({
        items: [
          {
            id: 7,
            title: '央行开展公开市场操作',
            pub_time: '2020-11-20T01:00:00Z',
            direction: 'positive',
            top_category: 'LIQUIDITY',
            factors: [{ id: 42, name: '资金面宽松' }],
          },
          { id: 8, title: '国债招标结果', pub_time: '2020-11-19 16:05:00', source_name: '数据源 2' },
        ],
      })
    ),
    http.get(api + '/discover/recommend-rankings', () =>
      json({
        hot_factors: [{ id: 42, name: '资金面宽松', category: 'LIQUIDITY', news_count: 3 }],
      })
    ),
    http.get(api + '/discover/market-panel', () =>
      json({ ai_summary: { direction: 'neutral', date: prior, text: '收益率小幅震荡' } })
    ),
    ...['/watchlist', '/portfolios', '/workbench/computer/tasks'].map((path) =>
      http.get(api + path, () => {
        personal()
        return json({ items: [] })
      })
    )
  )
})

describe('一页式首页', () => {
  it('keeps asset dates, zero values, precision and deep links without reading or saving layout', async () => {
    mount()
    const us = await screen.findByRole('link', { name: /美国.*4\.200%/ })
    expect(us).toHaveTextContent(prior)
    expect(us).toHaveTextContent('滞后')
    expect(us).toHaveTextContent('暂无前值')
    expect(await screen.findByText('0.000%')).toBeInTheDocument()
    expect(await screen.findByText('0.0bp', { selector: 'strong' })).toBeInTheDocument()
    const futures = await screen.findByRole('link', { name: /多空比.*0\.888/ })
    expect(futures).toHaveTextContent('-0.0009')
    expect(futures).toHaveAttribute('href', '/info?asset=futures&variety=T')
    expect(quotes).toHaveBeenCalledWith('cn_gov_bond', null)
    expect(getLayout).not.toHaveBeenCalled()
    expect(screen.queryByText('自定义工作台')).not.toBeInTheDocument()
  })

  it('shows Beijing timestamps, news, factor and report links with the correct context', async () => {
    mount()
    const news = await screen.findByRole('link', { name: /央行开展公开市场操作/ })
    expect(news).toHaveAttribute('href', '/news/7?from=home')
    expect(news).toHaveTextContent('11/20 09:00')
    expect(screen.getByText('11/19 16:05')).toBeInTheDocument()
    const factorsRegion = screen.getByRole('region', { name: '热门因子' })
    expect(await within(factorsRegion).findByRole('link', { name: /资金面宽松/ })).toHaveAttribute(
      'href',
      '/factor/42?from=home'
    )
    expect(await screen.findByRole('link', { name: '查看报告' })).toHaveAttribute(
      'href',
      '/forecast?asset=cgb&instrument=CN_GB_10Y&legacy=1&date=' + prior
    )
    expect(screen.getByText('收益率小幅震荡')).toBeInTheDocument()
  })

  it('shares one request for both chart modes and keeps different trading dates separate', async () => {
    const user = userEvent.setup()
    mount()
    expect(await screen.findByTestId('curve')).toHaveTextContent('[[1,0,null],[1.5,2.5,3]]')
    await user.click(screen.getByRole('button', { name: '10Y 走势' }))
    expect(screen.getByTestId('curve')).toHaveTextContent('[[2.5,0]]')
    expect(quotes.mock.calls.filter(([scope]) => scope === 'cn_gov_bond')).toHaveLength(1)
  })

  it('switches news sort without losing access to the original selection', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(api + '/discover/news', ({ request }) => {
        const params = new URL(request.url).searchParams
        return json({
          items: [
            { id: 1, title: params.get('sort') + ' ' + params.get('page_size'), pub_time: '2020-11-19 16:05:00' },
          ],
        })
      })
    )
    mount()
    await screen.findByText('recommend 5')
    await user.click(screen.getByRole('button', { name: '最新' }))
    await screen.findByText('latest 5')
    await user.click(screen.getByRole('button', { name: '推荐' }))
    await screen.findByText('recommend 5')
    expect(await screen.findByText('中性')).toBeInTheDocument()
  })

  it('shows nine research tools without fetching private lists', async () => {
    mount()
    await screen.findByText('央行开展公开市场操作')
    const tools = within(screen.getByRole('navigation', { name: '研究工具' }))
    expect(tools.getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual([
      '/backtest',
      '/strategy/research',
      '/watchlist',
      '/portfolio',
      '/computer/reports',
      '/computer/policy',
      '/computer/news',
      '/computer/reports/library',
      '/file-library',
    ])
    expect(screen.getByRole('link', { name: '工作流' })).toHaveAttribute('href', '/workflow')
    expect(personal).not.toHaveBeenCalled()
  })

  it('keeps missing observations distinct from zero and avoids linking to invalid report dates', async () => {
    server.use(
      http.get(api + '/research/credit_bond/market', () =>
        json({
          quality: { status: 'missing', warnings: [] },
          instruments: [],
        })
      ),
      http.get(api + '/discover/market-panel', () =>
        json({
          ai_summary: { date: '2026-02-30', text: '未标日期报告' },
        })
      )
    )
    mount()
    const missing = await screen.findByRole('link', { name: /信用利差.*暂无数据/ })
    expect(missing).toHaveTextContent('—')
    expect(missing).not.toHaveTextContent('0.0bp')
    await screen.findByText('未标日期报告')
    expect(screen.getByRole('link', { name: '进入预测' })).toHaveAttribute('href', '/forecast')
  })

  it('retries only a failing asset and keeps empty cards navigable', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(api + '/research/credit_bond/market', () => new HttpResponse(null, { status: 500 }), { once: true }),
      http.get(api + '/discover/news', () => json({ items: [] })),
      http.get(api + '/discover/market-panel', () => json({ ai_summary: null })),
      http.get(api + '/discover/recommend-rankings', () => json({ hot_factors: [] }))
    )
    mount()
    await screen.findByText('暂无预测报告')
    expect(screen.getByRole('link', { name: '进入预测' })).toHaveAttribute('href', '/forecast')
    await screen.findByText('近 7 天暂无资讯')
    const market = within(screen.getByRole('region', { name: '多资产看板' }))
    await user.click(await market.findByRole('button', { name: /重试/ }))
    await market.findByText('0.0bp', { selector: 'strong' })
    expect(quotes).toHaveBeenCalledTimes(4)
    expect(personal).not.toHaveBeenCalled()
  })

  it('renders same-date secondary metrics, semantic tags, factor category and AI forecast link', async () => {
    mount()
    const cgb = await screen.findByRole('link', { name: /中国国债 10Y.*10Y-2Y/ })
    expect(cgb).toHaveTextContent('10Y-2Y -100.0bp')
    const credit = await screen.findByRole('link', { name: /信用利差 10Y.*信用 1\.61%/ })
    expect(credit).toHaveTextContent('信用 1.61% / 国债 1.52%')
    const futures = await screen.findByRole('link', { name: /国债期货 T 多空比.*多 30\.5万/ })
    expect(futures).toHaveTextContent('多 30.5万 / 空 34.3万')
    const us = await screen.findByRole('link', { name: /美国国债 10Y.*中美利差/ })
    expect(us).toHaveTextContent('中美利差 -240.5bp')

    const news1 = await screen.findByRole('link', { name: /央行开展公开市场操作/ })
    expect(news1).toHaveTextContent('利多')
    expect(news1).toHaveTextContent('资金面宽松')
    const news2 = screen.getByRole('link', { name: /国债招标结果/ })
    expect(news2).toHaveTextContent('数据源 2')

    const factorsRegion = screen.getByRole('region', { name: '热门因子' })
    const factor = await within(factorsRegion).findByRole('link', { name: /资金面宽松.*资金/ })
    expect(factor).toHaveAttribute('href', '/factor/42?from=home')

    const askLink = await screen.findByRole('link', { name: /问 AI 解读/ })
    expect(askLink.getAttribute('href')).toContain('/chat?q=')
  })

  it('supports flexible board editing, preset switching, adding/removing modules, and local-only save', async () => {
    const user = userEvent.setup()
    mount()
    await screen.findByText('央行开展公开市场操作')

    // 默认锁定状态：不显示编辑句柄，且热门因子支持切换近 30 天
    expect(screen.queryByRole('button', { name: '保存布局' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '近30天' }))

    // 进入灵活屏编辑模式
    await user.click(screen.getByRole('button', { name: /自定义布局/ }))
    expect(screen.getByRole('button', { name: '保存布局' })).toBeInTheDocument()

    // 移除「研究工具」，打开添加模块抽屉并将其重新添加
    await user.click(screen.getByRole('button', { name: '移除研究工具' }))
    expect(screen.queryByRole('navigation', { name: '研究工具' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /\+ 添加模块/ }))
    const drawer = screen.getByLabelText('可添加模块列表')
    expect(within(drawer).getByText('研究工具')).toBeInTheDocument()
    expect(within(drawer).getByText('我的关注')).toBeInTheDocument()

    await user.click(within(drawer).getAllByRole('button', { name: '+ 添加' })[0])
    expect(screen.getByRole('navigation', { name: '研究工具' })).toBeInTheDocument()

    // 切换预设并保存到当前浏览器本地（绝不请求后端布局接口）
    await user.click(screen.getByRole('button', { name: /预设模板/ }))
    await user.click(screen.getByRole('menuitem', { name: /因子预测聚焦版/ }))

    // 测试工作台一键调整卡片宽度与高度（通栏 / 增加高度）
    await user.click(screen.getByRole('button', { name: '将热门因子切换为通栏' }))
    expect(screen.getByRole('button', { name: '将热门因子切换为半宽' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '增加热门因子高度' }))

    await user.click(screen.getByRole('button', { name: '保存布局' }))

    expect(await screen.findByText('已保存首页布局到当前浏览器')).toBeInTheDocument()
    expect(window.localStorage.getItem('bondsense.home.layout.v2')).toBeTruthy()
    expect(getLayout).not.toHaveBeenCalled()
  })
})
