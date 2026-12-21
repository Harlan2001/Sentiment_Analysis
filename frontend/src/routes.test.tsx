import { screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { useLocation } from 'react-router-dom'
import { AppRoutes } from './routes'
import { renderWithProviders } from '@/test/render'

vi.mock('@/shell/WorkbenchShell', async () => {
  const { Outlet } = await import('react-router-dom')
  return { WorkbenchShell: () => <Outlet /> }
})

vi.mock('@/features/home/HomePage', () => ({
  HomePage: () => <main data-testid="home-route">研究首页</main>,
}))

vi.mock('@/features/market/pages/MarketPage', () => ({
  default: () => <main data-testid="market-route">完整市场</main>,
}))

vi.mock('@/features/market/pages/InfoPage', () => ({
  default: function MockInfoRoute() {
    const location = useLocation()
    return <main data-testid="info-route">{`${location.pathname}${location.search}`}</main>
  },
}))

describe('AppRoutes default and legacy entries', () => {
  it('redirects root to the research home', async () => {
    renderWithProviders(<AppRoutes />, { route: '/', withAuth: false })
    expect(await screen.findByTestId('home-route')).toBeInTheDocument()
  })

  it('redirects unknown routes to the research home', async () => {
    renderWithProviders(<AppRoutes />, { route: '/not-a-real-route', withAuth: false })
    expect(await screen.findByTestId('home-route')).toBeInTheDocument()
  })

  it('keeps the full market page directly accessible', async () => {
    renderWithProviders(<AppRoutes />, { route: '/market', withAuth: false })
    expect(await screen.findByTestId('market-route')).toBeInTheDocument()
    expect(screen.queryByTestId('home-route')).not.toBeInTheDocument()
  })

  it('redirects /returns to /info multi-asset overview or corresponding lower drawer tab', async () => {
    const { unmount } = renderWithProviders(<AppRoutes />, { route: '/returns', withAuth: false })
    expect(await screen.findByTestId('info-route')).toHaveTextContent('/info')
    unmount()

    const { unmount: unmountDate } = renderWithProviders(<AppRoutes />, {
      route: '/returns?date=2026-11-10',
      withAuth: false,
    })
    const dateTarget = (await screen.findByTestId('info-route')).textContent ?? ''
    expect(dateTarget).toContain('/info?')
    expect(dateTarget).toContain('asset=cgb')
    expect(dateTarget).toContain('lowerTab=calendar')
    expect(dateTarget).toContain('date=2026-11-10')
    unmountDate()

    renderWithProviders(<AppRoutes />, {
      route: '/returns?asset=ust&instrument=UST_5Y&horizon=5D',
      withAuth: false,
    })
    await waitFor(() => {
      const target = screen.getByTestId('info-route').textContent ?? ''
      expect(target).toContain('asset=ust')
      expect(target).toContain('lowerTab=performance')
      expect(target).toContain('tenor=5Y')
      expect(target).toContain('horizon=5D')
    })
  })

  it('redirects legacy /futures, /credit-spread, and /treasury-spread routes into /info', async () => {
    const { unmount } = renderWithProviders(<AppRoutes />, { route: '/futures?variety=TF', withAuth: false })
    expect(await screen.findByTestId('info-route')).toHaveTextContent('asset=futures')
    expect(screen.getByTestId('info-route')).toHaveTextContent('variety=TF')
    unmount()

    const { unmount: unmountCredit } = renderWithProviders(<AppRoutes />, {
      route: '/credit-spread?term=5Y',
      withAuth: false,
    })
    expect(await screen.findByTestId('info-route')).toHaveTextContent('asset=credit')
    expect(screen.getByTestId('info-route')).toHaveTextContent('tenor=5Y')
    unmountCredit()

    renderWithProviders(<AppRoutes />, { route: '/treasury-spread?term=30Y', withAuth: false })
    expect(await screen.findByTestId('info-route')).toHaveTextContent('asset=ust')
    expect(screen.getByTestId('info-route')).toHaveTextContent('tenor=30Y')
  })
})
