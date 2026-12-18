import { expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { API_PREFIX } from '@/api/client'
import { renderWithProviders } from '@/test/render'
import { server } from '@/test/server'
import { PerformanceWindowSummary } from './MarketPerformanceView'
import { ResearchContextBar } from './ResearchContextBar'

it('uses the requested horizon for the API and updates the shared research context', async () => {
  const horizons: string[] = []
  server.use(
    http.get(`${API_PREFIX}/research/us_treasury/performance`, ({ request }) => {
      horizons.push(new URL(request.url).searchParams.get('horizon') ?? '')
      return HttpResponse.json({ data: { result_type: 'market_performance', items: [] } })
    })
  )
  renderWithProviders(
    <>
      <ResearchContextBar />
      <PerformanceWindowSummary assetScope="us_treasury" selector="5Y" />
    </>,
    { route: '/returns?asset=ust&instrument=UST_5Y&target_metric=yield&horizon=5D', withAuth: false }
  )
  await waitFor(() => expect(horizons).toContain('5D'))
  expect(horizons).not.toContain('1D')
  expect(screen.getByRole('button', { name: /^5D$/ })).toHaveClass('active')
  await userEvent.click(screen.getByRole('button', { name: /^20D$/ }))
  await waitFor(() => expect(horizons).toContain('20D'))
  expect(screen.getByLabelText('研究上下文')).toHaveTextContent('20D')
  expect(screen.getByLabelText('研究上下文')).toHaveTextContent('UST_5Y')
})
