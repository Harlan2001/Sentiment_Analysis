import { screen, fireEvent } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { http, HttpResponse } from 'msw'
import { API_PREFIX } from '@/api/client'
import { renderWithProviders } from '@/test/render'
import { server } from '@/test/server'
import { MarketCommentaryPanel } from './MarketCommentaryPanel'

const endpoint = `${API_PREFIX}/research/market-data/commentary`
describe('grounded market commentary', () => {
  it('renders actual evidence numbers separately from interpretation and exposes provenance', async () => {
    server.use(http.get(endpoint, () => HttpResponse.json({ data: {
      state: 'available', commentary: {
        model: 'development_test', data_cutoff_at: '2026-12-18T02:40:35Z',
        sections: [{ asset_scope: 'cn_gov_bond', headline: '未经校核的模型标题', explanation: '由实际曲线观测解释，不生成数值。', watch: '关注真实数据变化', evidence_refs: ['Q1'] }],
        curve_checks: { cn_gov_bond: { shape: 'non_decreasing', long_above_short: true, same_date: true } },
        facts: [{ ref: 'Q1', asset_scope: 'cn_gov_bond', instrument_id: 'CN_GB_10Y', value: 1.52, unit: 'percent', observed_at: '2026-12-17T00:00:00+08:00', source: 'development_test', source_version: 'source-v1', available_at: '2026-12-18T02:40:00Z', contract: null }],
      },
    } })))
    renderWithProviders(<MarketCommentaryPanel />)
    expect(await screen.findByRole('heading', { name: '四资产行情解读' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '期限结构：长端高于短端' })).toBeInTheDocument()
    expect(screen.queryByText('未经校核的模型标题')).not.toBeInTheDocument()
    expect(screen.getByText(/CN_GB_10Y.*1.52%.*2026-12-17/)).toBeInTheDocument()
    fireEvent.click(screen.getByText(/CN_GB_10Y.*1.52%/))
    expect(screen.getByText(/来源 development_test.*source-v1/)).toBeInTheDocument()
    expect(screen.getByText(/不代表已通过正式预测/)).toBeInTheDocument()
  })

  it('never invents a commentary when none exists', async () => {
    server.use(http.get(endpoint, () => HttpResponse.json({ data: { state: 'not_generated', commentary: null } })))
    renderWithProviders(<MarketCommentaryPanel />)
    expect(screen.queryByRole('heading', { name: '四资产行情解读' })).not.toBeInTheDocument()
  })
})
