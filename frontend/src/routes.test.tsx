import { screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { AppRoutes } from './routes'
import { renderWithProviders } from '@/test/render'

vi.mock('@/shell/WorkbenchShell', async () => {
  const { Outlet } = await import('react-router-dom')
  return { WorkbenchShell: () => <Outlet /> }
})

vi.mock('@/features/home/HomePage', () => ({
  HomePage: () => <main data-testid="home-route">研究首页</main>,
}))

vi.mock('@/features/market', () => ({
  MarketPage: () => <main data-testid="market-route">完整市场</main>,
  FactorsPage: () => <div />,
  ReturnsPage: () => <div />,
  ForecastPage: () => <div />,
  WatchlistPage: () => <div />,
  PortfolioPage: () => <div />,
}))

describe('AppRoutes default and legacy entries', () => {
  it('redirects root to the research home', () => {
    renderWithProviders(<AppRoutes />, { route: '/', withAuth: false })
    expect(screen.getByTestId('home-route')).toBeInTheDocument()
  })

  it('redirects unknown routes to the research home', () => {
    renderWithProviders(<AppRoutes />, { route: '/not-a-real-route', withAuth: false })
    expect(screen.getByTestId('home-route')).toBeInTheDocument()
  })

  it('keeps the full market page directly accessible', () => {
    renderWithProviders(<AppRoutes />, { route: '/market', withAuth: false })
    expect(screen.getByTestId('market-route')).toBeInTheDocument()
    expect(screen.queryByTestId('home-route')).not.toBeInTheDocument()
  })
})
