import { fireEvent, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { http, HttpResponse } from 'msw'
import { API_PREFIX } from '@/api/client'
import { renderWithProviders } from '@/test/render'
import { server } from '@/test/server'
import { MarketDataConnectionPanel } from './MarketDataConnectionPanel'

const base = `${API_PREFIX}/research/market-data`

describe('market snapshot', () => {
  it('only loads the snapshot when requested', async () => {
    renderWithProviders(<MarketDataConnectionPanel />)
    expect(screen.getByText(/不会每日更新/)).toBeInTheDocument()
    expect(screen.getAllByRole('button')).toHaveLength(1)
    expect(screen.queryByText(/尚无固定验收快照/)).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '查看固定验收快照' }))
    expect(await screen.findByText(/尚无固定验收快照/)).toBeInTheDocument()
  })

  it('displays cutoff, provenance and missing targets without inventing market values', async () => {
    server.use(
      http.get(`${base}/observations`, () =>
        HttpResponse.json({
          data: {
            state: 'partial',
            message: '固定近期功能验收快照；不代表实时行情',
            validation_cutoff_at: '2026-12-15T01:53:38Z',
            observation_anchor_date: '2026-12-11',
            coverage: [
              { instrument_id: 'UST_5Y', asset_scope: 'us_treasury' },
              { instrument_id: 'AAA_MTN_1Y', asset_scope: 'credit_bond' },
            ],
            records: [
              {
                instrument_id: 'UST_5Y',
                metric: 'yield',
                value: 4.73,
                unit: 'percent',
                source: 'us_treasury_official',
                observed_at: '2026-12-11T00:00:00-05:00',
                available_at: '2026-12-15T01:30:00Z',
                available_at_basis: 'first_seen_at_retrieval',
                retrieved_at: '2026-12-15T01:30:00Z',
                source_version: 'sha256:unit-fixture',
                quality_status: 'validation_only',
              },
            ],
            limitations: ['单日样本不足以计算准确率'],
            issues: [],
          },
        })
      )
    )
    renderWithProviders(<MarketDataConnectionPanel />)
    fireEvent.click(screen.getByRole('button', { name: '查看固定验收快照' }))
    expect(await screen.findByText(/观测锚定日：2026-12-11/)).toBeInTheDocument()
    expect(screen.getByText(/4.73/)).toBeInTheDocument()
    expect(screen.getByText(/暂无观测/)).toBeInTheDocument()
    expect(screen.getByText(/仅功能验收/)).toBeInTheDocument()
    expect(screen.getByText(/本次实际获取（非历史可获得时间）/)).toBeInTheDocument()
  })
})
