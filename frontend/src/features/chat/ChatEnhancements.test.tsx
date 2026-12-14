import { describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes, useLocation } from 'react-router-dom'
import { renderWithProviders } from '@/test/render'
import { ChatInlineChartCard } from './ChatInlineChart'
import { ChartRangeAskBar } from '@/features/market/components/ChartRangeAskBar'
import { YieldCurveComparisonPanel } from '@/features/market/components/YieldCurveComparisonPanel'

vi.mock('@/components/ECharts', () => ({
  default: ({ option }: { option: unknown }) => (
    <div data-testid="mock-echarts">{JSON.stringify(Boolean(option))}</div>
  ),
}))

vi.mock('@/api/market', async () => {
  const actual = await vi.importActual<typeof import('@/api/market')>('@/api/market')
  return {
    ...actual,
    fetchYieldCurveComparison: vi.fn().mockResolvedValue({
      asset: 'cn_gov_bond',
      asset_label: '中国国债',
      source: '中债国债收益率曲线',
      unit: '%',
      diff_unit: 'bp',
      latest_trade_date: '2026-12-01',
      periods: ['2Y', '10Y'],
      curves: [
        {
          label: '当前',
          requested_date: '2026-12-01',
          effective_date: '2026-12-01',
          substituted: false,
          missing: false,
          values: { '2Y': 1.45, '10Y': 2.05 },
        },
        {
          label: '1周前',
          requested_date: '2026-11-24',
          effective_date: '2026-11-22',
          substituted: true,
          missing: false,
          values: { '2Y': 1.4, '10Y': 2.0 },
        },
      ],
      comparison_rows: [
        { period: '2Y', values: [1.45, 1.4], diffs_bp: [null, 5.0] },
        { period: '10Y', values: [2.05, 2.0], diffs_bp: [null, 5.0] },
      ],
    }),
  }
})

function LocationEcho() {
  const loc = useLocation()
  return <div data-testid="location-echo">{`${loc.pathname}${loc.search}`}</div>
}

describe('Chat & Market Data Enhancements', () => {
  it('toggles ChatInlineChartCard between chart and table and expands modal', async () => {
    const user = userEvent.setup()
    renderWithProviders(
      <ChatInlineChartCard
        chart={{
          id: 'chart:10y',
          title: '中国国债 10Y 收益率走势',
          asset: '中国国债',
          unit: '%',
          source: '中债国债收益率',
          date_range: '2026-11-25 ~ 2026-11-27',
          x_labels: ['2026-11-25', '2026-11-26', '2026-11-27'],
          series: [{ name: '10Y收益率', values: [2.08, 2.05, 2.03] }],
          table: {
            columns: ['日期', '10Y收益率 (%)'],
            rows: [
              ['2026-11-25', 2.08],
              ['2026-11-26', 2.05],
              ['2026-11-27', 2.03],
            ],
          },
        }}
      />,
    )

    expect(screen.getByTestId('mock-echarts')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '数据表' }))
    expect(screen.getByText('2026-11-25')).toBeInTheDocument()
    expect(screen.getByText('2.03')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '展开' }))
    expect(screen.getByRole('dialog', { name: '中国国债 10Y 收益率走势' })).toBeInTheDocument()
  })

  it('navigates to /chat/new with structured context when clicking ChartRangeAskBar action', async () => {
    const user = userEvent.setup()
    renderWithProviders(
      <Routes>
        <Route
          path="/"
          element={
            <ChartRangeAskBar
              assetLabel="中国国债"
              metricLabel="到期收益率"
              tenor="10Y"
              unit="%"
              dates={['2026-11-20', '2026-11-25', '2026-11-30']}
              values={[2.1, 2.05, 2.0]}
              rangeStart="2026-11-20"
              rangeEnd="2026-11-30"
              onRangeChange={vi.fn()}
              onClearRange={vi.fn()}
            />
          }
        />
        <Route path="/chat" element={<LocationEcho />} />
      </Routes>,
      { route: '/' },
    )

    await user.click(screen.getByRole('button', { name: '自由追问' }))
    const echo = await screen.findByTestId('location-echo')
    expect(echo.textContent).toContain('/chat?')
    expect(echo.textContent).toContain('prefill=')
    expect(decodeURIComponent(echo.textContent || '')).toContain('2026-11-20')
    expect(decodeURIComponent(echo.textContent || '')).toContain('2026-11-30')
  })

  it('renders YieldCurveComparisonPanel curves, substitution notice, and comparison table', async () => {
    renderWithProviders(<YieldCurveComparisonPanel latestTradeDate="2026-12-01" selectedTerm="10Y" />)

    expect(await screen.findByText(/已自动采用最近有效交易日 2026-11-22/)).toBeInTheDocument()
    expect(screen.getByText('2.050%')).toBeInTheDocument()
    expect(screen.getAllByText('+5.0bp').length).toBeGreaterThanOrEqual(1)
  })
})
