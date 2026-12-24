import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { http, HttpResponse } from 'msw'
import { useLocation } from 'react-router-dom'
import InfoPage from './InfoPage'
import { API_PREFIX } from '@/api/client'
import { renderWithProviders } from '@/test/render'
import { server } from '@/test/server'

vi.mock('@/components/ECharts', () => ({
  default: () => <div data-testid="mock-echarts" />,
}))

function LocationProbe() {
  const location = useLocation()
  return <output data-testid="location">{`${location.pathname}${location.search}`}</output>
}

describe('InfoPage unified multi-asset terminal', () => {
  it('maps P8 UST instrument deep link directly into unified terminal and keeps ResearchContextBar', async () => {
    const requestedTerms: string[] = []
    server.use(
      http.get(`${API_PREFIX}/treasury/overview`, ({ request }) => {
        const term = new URL(request.url).searchParams.get('term') ?? ''
        requestedTerms.push(term)
        return HttpResponse.json({
          data: {
            term,
            latest: { date: '2026-12-05', cn: 1.51, us: 4.35, spread_bp: -284 },
            available_terms: ['2Y', '5Y', '10Y', '30Y'],
            series: [
              { date: '2026-12-04', cn: 1.5, us: 4.32, spread_bp: -282 },
              { date: '2026-12-05', cn: 1.51, us: 4.35, spread_bp: -284 },
            ],
            curve: [
              { term: '2Y', value: 4.1 },
              { term: '10Y', value: 4.25 },
              { term: '30Y', value: 4.35 },
            ],
          },
        })
      })
    )

    renderWithProviders(<InfoPage />, {
      route: '/info?asset=ust&instrument=UST_30Y&target_metric=yield&horizon=5D',
      withAuth: false,
    })

    const selectorGroup = await screen.findByRole('group', { name: '期限或品种切换' })
    expect(within(selectorGroup).getByRole('button', { name: '30Y' })).toHaveClass('active')
    expect(screen.getByLabelText('研究上下文')).toHaveTextContent('UST_30Y')
    expect(screen.queryByRole('link', { name: /完整数据/ })).not.toBeInTheDocument()
    await waitFor(() => expect(requestedTerms).toContain('30Y'))
  })

  it('opens legacy view=classic directly in unified terminal with calendar & performance tabs and strips view=classic', async () => {
    server.use(
      http.get(`${API_PREFIX}/market/panel`, () =>
        HttpResponse.json({
          data: {
            yields: {
              data_as_of: '2026-12-05',
              spread_10y2y: { value: 0.42 },
              items: [
                {
                  period: '10Y',
                  label: '10年',
                  value: 1.51,
                  diff_bp: -1.5,
                  latest_trade_date: '2026-12-05',
                  sparkline: { dates: ['2026-12-04', '2026-12-05'], values: [1.525, 1.51] },
                },
              ],
            },
            factors: [],
            ai_summary: null,
          },
        })
      ),
      http.get(`${API_PREFIX}/research/cn_gov_bond/market`, () =>
        HttpResponse.json({ data: { instruments: [] } })
      ),
      http.get(`${API_PREFIX}/returns/calendar`, () =>
        HttpResponse.json({
          data: {
            days: [],
            yields_by_date: {},
            news_by_date: {},
          },
        })
      )
    )

    renderWithProviders(
      <>
        <InfoPage />
        <LocationProbe />
      </>,
      { route: '/info?asset=cgb&view=classic', withAuth: false }
    )

    expect(await screen.findByRole('tab', { name: '收益日历' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: '近期表现' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /完整数据/ })).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('location')).not.toHaveTextContent('view=classic'))
  })

  it('switches futures varieties TS / TF / T / TL without stale URL parameter overwrite', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(`${API_PREFIX}/futures/overview`, () =>
        HttpResponse.json({
          data: {
            trade_date: '2026-12-05',
            varieties: [
              { variety: 'TS', label: '2年期' },
              { variety: 'TF', label: '5年期' },
              { variety: 'T', label: '10年期' },
              { variety: 'TL', label: '30年期' },
            ],
            contracts: [
              { contract: 'TS2603', variety: 'TS' },
              { contract: 'TF2603', variety: 'TF' },
              { contract: 'T2603', variety: 'T' },
              { contract: 'TL2603', variety: 'TL' },
            ],
            comparison: [
              { variety: 'TS', label: '2年期', ratio: 1.02, long_total: 1020, short_total: 1000 },
              { variety: 'TF', label: '5年期', ratio: 0.98, long_total: 980, short_total: 1000 },
              { variety: 'T', label: '10年期', ratio: 0.95, long_total: 950, short_total: 1000 },
              { variety: 'TL', label: '30年期', ratio: 1.05, long_total: 1050, short_total: 1000 },
            ],
          },
        })
      ),
      http.get(`${API_PREFIX}/futures/trend`, () =>
        HttpResponse.json({
          data: {
            series: [
              { date: '2026-12-04', ratio: 0.95, long_total: 950, short_total: 1000 },
              { date: '2026-12-05', ratio: 0.97, long_total: 970, short_total: 1000 },
            ],
          },
        })
      )
    )

    renderWithProviders(
      <>
        <InfoPage />
        <LocationProbe />
      </>,
      { route: '/info?asset=futures&variety=T', withAuth: false }
    )

    const selectorGroup = await screen.findByRole('group', { name: '期限或品种切换' })
    expect(within(selectorGroup).getByRole('button', { name: 'T' })).toHaveClass('active')

    await user.click(within(selectorGroup).getByRole('button', { name: 'TS' }))
    await waitFor(() => expect(within(selectorGroup).getByRole('button', { name: 'TS' })).toHaveClass('active'))
    expect(screen.getByTestId('location')).toHaveTextContent('variety=TS')

    await user.click(within(selectorGroup).getByRole('button', { name: 'TL' }))
    await waitFor(() => expect(within(selectorGroup).getByRole('button', { name: 'TL' })).toHaveClass('active'))
    expect(screen.getByTestId('location')).toHaveTextContent('variety=TL')
  })

  it('opens lowerTab=performance with URL horizon and syncs horizon switches back to URL', async () => {
    const user = userEvent.setup()
    const horizons: string[] = []
    server.use(
      http.get(`${API_PREFIX}/treasury/overview`, () =>
        HttpResponse.json({
          data: {
            term: '5Y',
            latest: { date: '2026-12-05', cn: 1.25, us: 4.05, spread_bp: -280 },
            available_terms: ['2Y', '5Y', '10Y', '30Y'],
            series: [
              { date: '2026-12-04', cn: 1.24, us: 4.02, spread_bp: -278 },
              { date: '2026-12-05', cn: 1.25, us: 4.05, spread_bp: -280 },
            ],
            curve: [{ term: '5Y', value: 4.05 }],
          },
        })
      ),
      http.get(`${API_PREFIX}/research/us_treasury/performance`, ({ request }) => {
        horizons.push(new URL(request.url).searchParams.get('horizon') ?? '')
        return HttpResponse.json({
          data: {
            result_type: 'market_performance',
            items: [
              {
                target_metric: 'us_yield_change',
                change_value: 3.0,
                unit: 'bp',
                quality_status: 'available',
                start_at: '2026-11-28',
                end_at: '2026-12-05',
              },
            ],
          },
        })
      })
    )

    renderWithProviders(
      <>
        <InfoPage />
        <LocationProbe />
      </>,
      { route: '/info?asset=ust&instrument=UST_5Y&lowerTab=performance&horizon=5D', withAuth: false }
    )

    await waitFor(() => expect(horizons).toContain('5D'))
    expect(screen.getByRole('button', { name: /^5D$/ })).toHaveClass('active')
    expect(screen.getByText('2026-11-28 → 2026-12-05')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /^20D$/ }))
    await waitFor(() => expect(horizons).toContain('20D'))
    expect(screen.getByTestId('location')).toHaveTextContent('horizon=20D')
  })

  it('opens lowerTab=calendar on requested date with 9-tenor snapshot and no legacy /returns link', async () => {
    server.use(
      http.get(`${API_PREFIX}/market/panel`, () =>
        HttpResponse.json({
          data: {
            yields: {
              data_as_of: '2026-11-10',
              spread_10y2y: { value: 0.42 },
              items: [
                {
                  period: '10Y',
                  label: '10年',
                  value: 1.51,
                  diff_bp: -1.5,
                  latest_trade_date: '2026-11-10',
                  sparkline: { dates: ['2026-11-09', '2026-11-10'], values: [1.525, 1.51] },
                },
              ],
            },
            factors: [],
            ai_summary: null,
          },
        })
      ),
      http.get(`${API_PREFIX}/research/cn_gov_bond/market`, () =>
        HttpResponse.json({ data: { instruments: [] } })
      ),
      http.get(`${API_PREFIX}/returns/calendar`, () =>
        HttpResponse.json({
          data: {
            days: [
              {
                date: '2026-11-10',
                bullish_count: 4,
                bearish_count: 2,
                neutral_count: 1,
                active_factors: [{ id: 7, name: '资金面宽松', category: 'LIQUIDITY', news_count: 3 }],
              },
            ],
            yields_by_date: {
              '2026-11-10': {
                '10Y': { value: 1.51, diff_bp: -1.5, direction: 'down', previous_date: '2026-11-09' },
              },
            },
            news_by_date: {
              '2026-11-10': [
                {
                  id: 101,
                  title: '央行开展逆回购呵护流动性',
                  source: '央行官网',
                  direction: 'positive',
                  market_alignment: 'supporting',
                },
              ],
            },
          },
        })
      )
    )

    renderWithProviders(<InfoPage />, {
      route: '/info?asset=cgb&lowerTab=calendar&date=2026-11-10',
      withAuth: false,
    })

    expect(await screen.findByText(/2026-11-10 当日复盘/)).toBeInTheDocument()
    expect(screen.getByText('央行开展逆回购呵护流动性')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '回到今天' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /完整市场表现/ })).not.toBeInTheDocument()
  })

  it('places four asset cards first on /info overview, collapses commentary below, moves connection panel into drawer, and removes mixed-unit anomaly strip', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(`${API_PREFIX}/research/:asset/market`, ({ params }) => {
        const isFut = params.asset === 'cn_treasury_futures'
        return HttpResponse.json({
          data: {
            observed_at: '2026-12-05',
            source: { name: isFut ? '中金所' : '中债' },
            quality: { status: 'fresh', warnings: [] },
            instruments: [
              {
                selector: isFut ? 'T' : '10Y',
                latest: { value: isFut ? 0.96 : 1.51 },
                change_value: isFut ? -0.01 : -1.5,
                series: [
                  { observed_at: '2026-12-04', value: isFut ? 0.97 : 1.525 },
                  { observed_at: '2026-12-05', value: isFut ? 0.96 : 1.51 },
                ],
              },
            ],
            details: { contracts: [{ contract: 'T2603', variety: 'T' }] },
          },
        })
      }),
      http.get(`${API_PREFIX}/research/market-data/commentary`, () =>
        HttpResponse.json({
          data: {
            state: 'available',
            commentary: {
              model: 'glm-test',
              data_cutoff_at: '2026-12-05T08:00:00Z',
              sections: [
                {
                  asset_scope: 'cn_gov_bond',
                  headline: 'test',
                  explanation: '长端利率小幅下行。',
                  watch: '关注流动性变化',
                  evidence_refs: [],
                },
              ],
              curve_checks: { cn_gov_bond: { shape: 'non_decreasing', long_above_short: true, same_date: true } },
              facts: [],
            },
          },
        })
      ),
      http.get(`${API_PREFIX}/research/market-data/status`, () =>
        HttpResponse.json({ data: { configured: false, message: '客户数据接口暂未配置' } })
      )
    )

    const { container } = renderWithProviders(
      <>
        <InfoPage />
        <LocationProbe />
      </>,
      { route: '/info', withAuth: false }
    )

    // 4 张卡底部均有清晰「进入投研看板 →」按钮，且混排异动条已移除
    const ctaButtons = await screen.findAllByRole('button', { name: '进入投研看板 →' })
    expect(ctaButtons).toHaveLength(4)
    expect(screen.queryByLabelText('最新重点异动与快捷切换')).not.toBeInTheDocument()
    expect(screen.queryByText('最新变动排行')).not.toBeInTheDocument()

    // 行情解读位于四卡之后，且默认折叠
    const commentaryDisclosure = (await screen.findByText('四资产行情解读')).closest('details')
    expect(commentaryDisclosure).not.toBeNull()
    expect(commentaryDisclosure).not.toHaveAttribute('open')
    const gridEl = container.querySelector('.market-data-overview-grid')
    expect(gridEl && commentaryDisclosure && (gridEl.compareDocumentPosition(commentaryDisclosure) & Node.DOCUMENT_POSITION_FOLLOWING)).toBeTruthy()

    // 数据接入面板默认不占首屏，点击页头「数据状态与接入」打开抽屉
    expect(screen.queryByRole('dialog', { name: '数据状态与接入' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /数据状态与接入/ }))
    const drawer = await screen.findByRole('dialog', { name: '数据状态与接入' })
    expect(within(drawer).getByText('客户 HTTP 数据接口（可选）')).toBeInTheDocument()
    expect(within(drawer).getByRole('button', { name: '查看固定验收快照' })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: '数据状态与接入' })).not.toBeInTheDocument()

    // 点击卡片底部「进入投研看板 →」进入对应资产看板
    await user.click(ctaButtons[0])
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/info?asset=cgb'))
  })
})
