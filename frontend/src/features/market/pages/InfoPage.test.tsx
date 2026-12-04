import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { http, HttpResponse } from 'msw'
import InfoPage from './InfoPage'
import { API_PREFIX } from '@/api/client'
import { renderWithProviders } from '@/test/render'
import { server } from '@/test/server'

describe('InfoPage P8 instrument context', () => {
  it('maps a UST instrument to its actual tenor without discarding the source context', async () => {
    server.use(http.get(`${API_PREFIX}/treasury/overview`, ({ request }) => {
      const term = new URL(request.url).searchParams.get('term')
      return HttpResponse.json({ data: { term, latest: null, available_terms: ['2Y', '10Y', '30Y'], series: [], curve: [] } })
    }))
    renderWithProviders(<InfoPage />, { route: '/info?asset=ust&instrument=UST_30Y&target_metric=yield&horizon=5D' })
    expect(await screen.findByRole('button', { name: '30年' })).toHaveClass('active')
    expect(screen.getByLabelText('研究上下文')).toHaveTextContent('UST_30Y')
  })
})
