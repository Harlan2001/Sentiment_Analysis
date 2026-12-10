import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes, useLocation } from 'react-router-dom'
import { renderWithProviders } from '@/test/render'
import NewsFeedCard from './NewsFeedCard'
import MarketMustReadStrip from './MarketMustReadStrip'
import MarketSidePanel from './MarketSidePanel'
import SymbolQuickSwitcher from './SymbolQuickSwitcher'
import type { DiscoverNewsItem } from '@/types'

vi.mock('@/api/market', async () => {
  const actual = await vi.importActual<typeof import('@/api/market')>('@/api/market')
  return {
    ...actual,
    fetchMarketPanel: vi.fn().mockResolvedValue({
      yields: {
        data_as_of: '2026-12-10',
        spread_10y2y: { value: 0.35, diff_bp: -1.2, direction: 'down' },
        items: [
          {
            period: '10Y',
            label: '10年',
            value: 1.56,
            diff_bp: -2.1,
            direction: 'down',
            latest_trade_date: '2026-12-10',
            sparkline: { dates: ['12-09', '12-10'], values: [1.581, 1.56] },
          },
        ],
      },
      factors: [{ id: 10, name: '降准预期', category: 'POLICY', news_count: 12, activity_score: 0.9 }],
      ai_summary: {
        date: '2026-12-10',
        text: '资金面维持宽松，长端利率小幅下行。',
        direction: '震荡偏多',
        drivers: ['央行逆回购'],
      },
    }),
    fetchRecommendRankings: vi.fn().mockResolvedValue({
      days: 7,
      top_news: [
        {
          id: 101,
          title: '央行开展大额逆回购呵护跨月流动性',
          pub_time: '2026-12-10 09:30:00',
          source_name: '财联社',
          direction: 'positive',
          importance_score: 88,
          final_score: 82,
          top_category: 'LIQUIDITY',
        },
      ],
      hot_factors: [
        { id: 10, name: '降准预期', category: 'POLICY', news_count: 12, hit_rate: 0.68 },
        { id: 11, name: '公开市场净投放', category: 'LIQUIDITY', news_count: 9, hit_rate: 0.62 },
      ],
      direction_board: {
        positive: [{ id: 101, title: 'A', pub_time: '', source_name: '', direction: 'positive', importance_score: 80, final_score: 80, top_category: 'POLICY' }],
        negative: [],
      },
      category_distribution: [
        { category: 'POLICY', news_count: 15, share: 0.5 },
        { category: 'LIQUIDITY', news_count: 10, share: 0.33 },
      ],
    }),
  }
})

vi.mock('@/api/creditSpread', () => ({
  fetchCreditSpreadOverview: vi.fn().mockResolvedValue({ latest: { spread_bp: 32.4 } }),
}))
vi.mock('@/api/futures', () => ({
  fetchFuturesOverview: vi.fn().mockResolvedValue({ comparison: [{ variety: 'T', ratio: 1.042 }] }),
}))
vi.mock('@/api/treasury', () => ({
  fetchTreasurySpread: vi.fn().mockResolvedValue({ latest: { us: 4.18, spread_bp: -262 } }),
}))

function LocationEcho() {
  const location = useLocation()
  return <div data-testid="location-echo">{`${location.pathname}${location.search}`}</div>
}

describe('MarketAlphaUpgrades', () => {
  it('renders verified asset_impacts pills and quick Ask AI button on NewsFeedCard', async () => {
    const user = userEvent.setup()
    const onCardClick = vi.fn()
    const item: DiscoverNewsItem = {
      id: 202,
      title: '央行下调公开市场7天逆回购操作利率',
      summary: '',
      pub_time: '2026-12-10 09:00:00',
      source: 'cls',
      source_name: '财联社',
      thumbnail: null,
      direction: 'positive',
      reason: '降息直接利多利率债表现',
      factors: [{ id: 1, name: '降息' }],
      asset_impacts: [
        {
          asset_scope: 'cgb',
          asset_label: '中国国债',
          instrument_id: 'CN_GB_10Y',
          market_effect: 'bullish',
          direction_label: '利多',
        },
      ],
      importance_score: null,
      final_score: null,
      score_signals: null,
      top_category: null,
    }

    renderWithProviders(
      <Routes>
        <Route
          path="*"
          element={
            <>
              <NewsFeedCard item={item} onClick={onCardClick} />
              <LocationEcho />
            </>
          }
        />
      </Routes>,
    )

    const pill = screen.getByRole('button', { name: /中国国债 10Y/ })
    await user.click(pill)
    expect(onCardClick).not.toHaveBeenCalled()
    expect(screen.getByTestId('location-echo').textContent).toBe('/info?asset=cgb&tenor=10Y')

    await user.click(screen.getByRole('button', { name: /^针对《.*》问 AI$/ }))
    expect(screen.getByTestId('location-echo').textContent).toContain('/chat?prefill=')
  })

  it('renders collapsible MarketMustReadStrip and MarketSidePanel hot themes with asset_scope sync', async () => {
    const user = userEvent.setup()
    window.localStorage.removeItem('market:must-read:collapsed')
    const onNewsClick = vi.fn()
    const onFactorClick = vi.fn()

    renderWithProviders(
      <Routes>
        <Route
          path="*"
          element={
            <>
              <MarketMustReadStrip onNewsClick={onNewsClick} />
              <MarketSidePanel
                onYieldClick={vi.fn()}
                onFactorClick={onFactorClick}
                onSummaryClick={vi.fn()}
              />
              <LocationEcho />
            </>
          }
        />
      </Routes>,
      { route: '/market?asset_scope=ust' },
    )

    expect(await screen.findByText('央行开展大额逆回购呵护跨月流动性')).toBeTruthy()
    expect(screen.getByText(/已联动高亮「美债」快照/)).toBeTruthy()
    expect(screen.getByText('债市热议主线（近7日）')).toBeTruthy()

    // 折叠今日债市必看
    await user.click(screen.getByRole('button', { name: '收起' }))
    expect(screen.queryByText('央行开展大额逆回购呵护跨月流动性')).toBeNull()
    expect(window.localStorage.getItem('market:must-read:collapsed')).toBe('1')

    // 点击一键 AI 综述跳转 /chat?prefill=
    await user.click(screen.getByRole('button', { name: '一键 AI 综述' }))
    await waitFor(() =>
      expect(screen.getByTestId('location-echo').textContent).toContain('/chat?prefill='),
    )
  })

  it('filters fixed-income symbols and selects via keyboard in SymbolQuickSwitcher', async () => {
    const user = userEvent.setup()
    const onSelect = vi.fn()
    const onClose = vi.fn()

    renderWithProviders(
      <SymbolQuickSwitcher open onClose={onClose} onSelect={onSelect} />,
    )

    const input = screen.getByLabelText('搜索固收品种')
    await user.type(input, 'TL')
    expect(screen.getByText('30年期国债期货（会员多空结构）')).toBeTruthy()

    await user.keyboard('{Enter}')
    expect(onSelect).toHaveBeenCalledWith('futures', { tenor: undefined, variety: 'TL' })
    expect(onClose).toHaveBeenCalled()
  })
})
