import { fireEvent, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { http, HttpResponse } from 'msw'
import { API_PREFIX } from '@/api/client'
import { renderWithProviders } from '@/test/render'
import { server } from '@/test/server'
import { MarketDataConnectionPanel } from './MarketDataConnectionPanel'

const base = `${API_PREFIX}/research/market-data`

describe('customer market interface acceptance', () => {
  it('explains an unconfigured interface without claiming a platform failure or daily update requirement', async () => {
    renderWithProviders(<MarketDataConnectionPanel />)
    expect(await screen.findByText(/客户数据接口暂未配置/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '测试客户连接' })).toBeDisabled()
    expect(screen.getByText(/无需每日更新/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '查看固定验收快照' }))
    expect(await screen.findByText(/尚无固定验收快照/)).toBeInTheDocument()
  })

  it.each(['客户数据连接超时，请核对端点和网络', '客户数据账户无权读取该数据', '客户响应缺少约定的记录列表'])(
    'shows a configured connection test outcome: %s',
    async (message) => {
      server.use(
        http.get(`${base}/status`, () =>
          HttpResponse.json({ data: { configured: true, message: '客户接口配置完整，尚未执行连接测试' } })
        ),
        http.post(`${base}/connection-test`, () => HttpResponse.json({ data: { state: 'timeout', message } }))
      )
      renderWithProviders(<MarketDataConnectionPanel />)
      expect(await screen.findByText(/客户接口配置完整/)).toBeInTheDocument()
      fireEvent.click(screen.getByRole('button', { name: '测试客户连接' }))
      expect(await screen.findByRole('status')).toHaveTextContent(message)
    }
  )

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
    expect(screen.getByText(/缺数据，请配置客户接口/)).toBeInTheDocument()
    expect(screen.getByText(/仅功能验收/)).toBeInTheDocument()
    expect(screen.getByText(/本次实际获取（非历史可获得时间）/)).toBeInTheDocument()
  })
})
