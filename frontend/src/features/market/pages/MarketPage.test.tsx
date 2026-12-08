import { describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router-dom'
import { renderWithProviders } from '@/test/render'
import MarketPage from './MarketPage'
import InfoPage from './InfoPage'

vi.mock('@/components/ECharts', () => ({
  default: ({ option }: { option: unknown }) => (
    <div data-testid="mock-market-echarts">{JSON.stringify(Boolean(option))}</div>
  ),
}))

vi.mock('../components/DiscoverNewsPanel', () => ({
  default: () => <div data-testid="mock-discover-news">公共新闻流</div>,
}))

vi.mock('../components/MarketSidePanel', () => ({
  default: () => <div data-testid="mock-market-side">默认右侧面板</div>,
}))

vi.mock('@/api/market', async () => {
  const actual = await vi.importActual<typeof import('@/api/market')>('@/api/market')
  return {
    ...actual,
    fetchMarketPanel: vi.fn().mockResolvedValue({
      yields: {
        data_as_of: '2026-12-02',
        spread_10y2y: { value: 0.38 },
        items: [
          {
            period: '10Y',
            label: '10年国债',
            value: 1.55,
            diff_bp: -4.0,
            latest_trade_date: '2026-12-02',
            sparkline: { dates: ['2026-11-25', '2026-12-02'], values: [1.59, 1.55] },
          },
          {
            period: '2Y',
            label: '2年国债',
            value: 1.17,
            diff_bp: -5.0,
            latest_trade_date: '2026-12-02',
            sparkline: { dates: ['2026-11-25', '2026-12-02'], values: [1.22, 1.17] },
          },
        ],
      },
      factors: [],
      ai_summary: null,
    }),
    fetchDiscoverNews: vi.fn().mockResolvedValue({
      items: [
        {
          id: 88,
          title: '央行开展逆回购维护流动性充裕',
          source: '财联社',
          pub_time: '2026-12-02 09:30:00',
          direction: 'positive',
        },
      ],
      total: 1,
    }),
    fetchMacroIndicators: vi.fn().mockResolvedValue({
      indicators: [{ code: 'CPI_YOY', name: 'CPI同比(%)', domain: 'inflation' }],
    }),
    fetchResearchFactors: vi.fn().mockResolvedValue({
      factors: [],
    }),
    fetchForecastCapabilities: vi.fn().mockResolvedValue({
      registry_version: 'v1',
      targets: [],
      limitations: [],
    }),
    fetchForecastReport: vi.fn().mockResolvedValue({
      count: 1,
      reports: [
        {
          trade_date: '2026-12-02',
          model_name: 'glm',
          prompt_version: 'v1',
          forecast_type: 'week',
          prediction: { direction: '利多', confidence: 0.72, summary: '资金面宽松支撑长端利率下行' },
          created_at: '2026-12-02T09:00:00',
        },
      ],
    }),
    fetchForecastDiagnosis: vi.fn().mockResolvedValue({
      period: '10年',
      report_count: 20,
      generated_at: '2026-12-02',
      horizons: [
        {
          horizon: 'week',
          holding_days: 5,
          sample_size: 20,
          hit_count: 13,
          hit_rate: 0.65,
          majority_base: 0.5,
          delta: 0.15,
          avg_abs_error_bp: 3.1,
          predicted_up_share: 0.5,
          actual_up_share: 0.5,
          confidence_interval: null,
          quality: 'good',
          confidence_buckets: [],
        },
      ],
    }),
    fetchReturnsCalendar: vi.fn().mockResolvedValue({
      days: [],
      yields_by_date: {},
      news_by_date: {},
      macro_by_month: {},
      query: { start: '2026-11-25', end: '2026-12-02' },
    }),
    fetchBacktestOverview: vi.fn().mockResolvedValue({
      holding_days: 5,
      min_samples: 20,
      summary: { factors: 1, total_samples: 35, avg_hit_rate: 0.63, avg_base: 0.5, sufficient: 1, above_base: 1 },
      items: [
        {
          factor_code: 'RRR_CUT',
          factor_id: 1,
          factor_name: '全面降准',
          sample_size: 35,
          hit_rate: 0.63,
          majority_base: 0.5,
          avg_move_bp: -3.2,
          median_move_bp: -2.8,
          sufficient: true,
          delta: 0.13,
        },
      ],
    }),
  }
})

vi.mock('@/api/watchlist', async () => {
  const actual = await vi.importActual<typeof import('@/api/watchlist')>('@/api/watchlist')
  return {
    ...actual,
    getWatchlistItems: vi.fn().mockResolvedValue({
      items: [
        {
          id: 'w-1',
          object_type: 'factor',
          object_id: '1',
          title: '央行逆回购',
          source_url: '/factors',
          metadata: {},
          created_at: '2026-12-01',
          updated_at: '2026-12-01',
        },
      ],
    }),
    listResearchAlerts: vi.fn().mockResolvedValue({ items: [] }),
  }
})

vi.mock('@/api/strategy', async () => {
  const actual = await vi.importActual<typeof import('@/api/strategy')>('@/api/strategy')
  return {
    ...actual,
    getStrategyConversations: vi.fn().mockResolvedValue({
      items: [
        {
          id: 10,
          title: '10Y 利率趋势跟踪策略',
          instrument: '10Y国债',
          status: 'active',
          current_local_version_no: 1,
          last_message_at: '2026-12-02',
          created_at: '2026-12-01',
          updated_at: '2026-12-02',
          summary: {
            turn_status: 'succeeded',
            verdict: null,
            verdict_passed: true,
            failure_reason: null,
            instrument: '10Y国债',
            instrument_code: 'T',
            backtest_mode: 'daily',
            candle_interval: '1d',
            trade_count: 12,
            annual_return: '3.8%',
          },
        },
      ],
    }),
  }
})

vi.mock('@/api/portfolio', async () => {
  const actual = await vi.importActual<typeof import('@/api/portfolio')>('@/api/portfolio')
  return {
    ...actual,
    listPortfolios: vi.fn().mockResolvedValue({
      items: [
        {
          id: 'pf-1',
          name: '利率债核心组合',
          description: null,
          size_amount: 10000000,
          as_of_date: '2026-12-02',
          target_duration: 5.5,
          status: 'active',
          version: 1,
          created_at: '2026-12-01',
          updated_at: '2026-12-02',
          holdings_count: 6,
          invested_weight: 85,
          cash_weight: 15,
        },
      ],
      total: 1,
    }),
    getPortfolio: vi.fn().mockResolvedValue({
      id: 'pf-1',
      name: '利率债核心组合',
      description: null,
      size_amount: 10000000,
      as_of_date: '2026-12-02',
      target_duration: 5.5,
      status: 'active',
      version: 1,
      created_at: '2026-12-01',
      updated_at: '2026-12-02',
      holdings: [],
      metrics: {
        invested_weight: 85,
        cash_weight: 15,
        weighted_duration: 5.2,
        weighted_yield: 2.1,
        duration_coverage: 100,
        yield_coverage: 100,
        max_holding_weight: 40,
        max_holding_share_of_invested: 47,
        asset_allocations: [],
        risk_items: [],
      },
    }),
  }
})

vi.mock('@/api/creditSpread', () => ({
  fetchCreditSpreadOverview: vi.fn().mockResolvedValue({
    term: '10Y',
    sample_size: 20,
    latest: { date: '2026-12-02', spread_bp: 42.5, credit: 1.98, gov: 1.55 },
    series: [
      { date: '2026-11-25', spread_bp: 44.0, credit: 2.03, gov: 1.59 },
      { date: '2026-12-02', spread_bp: 42.5, credit: 1.98, gov: 1.55 },
    ],
  }),
}))

vi.mock('@/api/futures', () => ({
  fetchFuturesOverview: vi.fn().mockResolvedValue({
    trade_date: '2026-12-02',
    varieties: [],
    contracts: [],
    comparison: [
      { variety: 'T', label: '10年期国债期货', ratio: 1.052, long_total: 120000, short_total: 114000 },
      { variety: 'TL', label: '30年期国债期货', ratio: 0.985, long_total: 52000, short_total: 52800 },
    ],
  }),
  fetchFuturesTrend: vi.fn().mockResolvedValue({
    variety: 'T',
    series: [
      { date: '2026-11-25', ratio: 1.02 },
      { date: '2026-12-02', ratio: 1.052 },
    ],
  }),
}))

vi.mock('@/api/treasury', () => ({
  fetchTreasurySpread: vi.fn().mockResolvedValue({
    term: '10Y',
    latest: { date: '2026-12-02', us: 4.25, cn: 1.55, spread_bp: -270 },
    series: [
      { date: '2026-11-25', us: 4.3, cn: 1.59, spread_bp: -271 },
      { date: '2026-12-02', us: 4.25, cn: 1.55, spread_bp: -270 },
    ],
  }),
}))

vi.mock('@/api/chat', async () => {
  const actual = await vi.importActual<typeof import('@/api/chat')>('@/api/chat')
  return {
    ...actual,
    listResearchCards: vi.fn().mockResolvedValue({
      items: [
        {
          id: 'card-1',
          title: '10Y 利率复盘',
          asset_key: 'cn_gov_bond',
          asset_label: '中国国债',
          date_range: '11-25 ~ 12-02',
        },
      ],
      total: 1,
    }),
  }
})

vi.mock('@/api/fileLibrary', async () => {
  const actual = await vi.importActual<typeof import('@/api/fileLibrary')>('@/api/fileLibrary')
  return {
    ...actual,
    fetchFileLibrary: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  }
})

vi.mock('@/api/researchMarket', () => ({
  fetchResearchMarket: vi.fn().mockResolvedValue({
    observed_at: '2026-12-02',
    source: { name: '中债' },
    quality: { status: 'fresh', warnings: [] },
    instruments: [
      {
        selector: '10Y',
        latest: { value: 9.0 },
        change_value: 0.0,
        series: [
          { observed_at: '2026-12-01', value: 9.0 },
          { observed_at: '2026-12-02', value: 9.0 },
        ],
      },
      {
        selector: 'T',
        latest: { value: 0.888 },
        change_value: -0.001,
        series: [
          { observed_at: '2026-12-01', value: 0.889 },
          { observed_at: '2026-12-02', value: 0.888 },
        ],
      },
    ],
    details: { contracts: [{ variety: 'T', contract: 'T2603' }] },
  }),
}))

describe('MarketPage 与 InfoPage 看板迁移与导航验证', () => {
  it('renders /market as clean news workspace without preset board bar', async () => {
    renderWithProviders(
      <Routes>
        <Route path="/market" element={<MarketPage />} />
        <Route path="/info" element={<InfoPage />} />
      </Routes>,
      { route: '/market' }
    )

    expect(await screen.findByTestId('mock-discover-news')).toBeInTheDocument()
    expect(screen.queryByText('预设看板')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '信用看板' })).not.toBeInTheDocument()
  })

  it('opens 信用研究看板 when clicking 信用债 card on /info without leaking CGB signals', async () => {
    const user = userEvent.setup()
    renderWithProviders(
      <Routes>
        <Route path="/market" element={<MarketPage />} />
        <Route path="/info" element={<InfoPage />} />
      </Routes>,
      { route: '/info' }
    )

    // Click the 信用债 overview card on /info
    await user.click(await screen.findByRole('button', { name: '查看信用债详情' }))

    expect(await screen.findByText('信用债整体利差期限表')).toBeInTheDocument()
    expect((await screen.findAllByText(/公共市场事件/)).length).toBeGreaterThanOrEqual(1)

    // Switch right-side tab to "关键信号" -> credit-only signal, no CGB factor bar
    await user.click(screen.getByRole('tab', { name: '关键信号' }))
    expect(await screen.findByText('10Y 整体信用利差')).toBeInTheDocument()
    expect(screen.queryByText('10Y-2Y 期限利差')).not.toBeInTheDocument()

    // Switch right-side tab to "我的研究" -> shows watchlist, portfolio summary, strategy, and saved research cards
    await user.click(screen.getByRole('tab', { name: '我的研究' }))
    expect(await screen.findByText('10Y 利率复盘')).toBeInTheDocument()
    expect(await screen.findByText('央行逆回购')).toBeInTheDocument()
    expect(await screen.findByText('利率债核心组合')).toBeInTheDocument()
    expect(await screen.findByText('10Y 利率趋势跟踪策略')).toBeInTheDocument()
  })

  it('redirects legacy /market?asset=futures to /info and switches futures main chart on row click', async () => {
    const user = userEvent.setup()
    renderWithProviders(
      <Routes>
        <Route path="/market" element={<MarketPage />} />
        <Route path="/info" element={<InfoPage />} />
      </Routes>,
      { route: '/market?asset=futures' }
    )

    expect(await screen.findByText('国债期货会员持仓对比')).toBeInTheDocument()
    expect(await screen.findByText('国债期货 10年期 (T) 会员持仓多空比')).toBeInTheDocument()

    // Click TL row in the preset table
    await user.click(screen.getByText('30年期国债期货'))
    expect(await screen.findByText('国债期货 30年期 (TL) 会员持仓多空比')).toBeInTheDocument()
  })
})
