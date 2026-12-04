import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import BacktestPage from './BacktestPage'
import { renderWithProviders } from '@/test/render'

describe('BacktestPage P8 research context', () => {
  it('uses the URL asset and horizon instead of silently falling back to CGB', () => {
    renderWithProviders(<BacktestPage />, {
      route: '/backtest?asset=ust&instrument=UST_10Y&target_metric=yield&horizon=20D&version=3&return_to=%2Ffactors%3Fasset%3Dust',
    })
    expect(screen.getByRole('heading', { name: '美债 · 样本资格不足' })).toBeInTheDocument()
    const context = screen.getByLabelText('研究上下文')
    expect(context).toHaveTextContent('UST_10Y')
    expect(context).toHaveTextContent('20D')
    expect(screen.getByRole('link', { name: /返回来源研究/ })).toHaveAttribute('href', '/factors?asset=ust')
  })
})
