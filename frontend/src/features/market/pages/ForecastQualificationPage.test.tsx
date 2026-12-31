import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { beforeEach, describe, expect, it } from 'vitest'
import { renderWithProviders } from '@/test/render'
import { server } from '@/test/server'
import ForecastPage from './ForecastPage'

const key = 'us_treasury:UST_5Y:yield:5D:direction'
let legacyReads = 0
let versionTarget = key
let empty = false
let versionRegistry = 'p5-matrix-v2'
const row = { target_key: key, asset_scope: 'us_treasury', instrument_id: 'UST_5Y', target_metric: 'yield', unit: 'bp', horizon: '5D', observation_count: 5, forecast_type: 'direction', calendar_id: 'US_BOND', label_definition: '独立美国交易日历', evaluation_methods: [], required_data: [], capability_status: 'engineering_only', capability_reason: '须核验资格', blockers: ['近期独立事件不足'], legacy_compatible: false, registry_version: 'p5-matrix-v2' }

beforeEach(() => {
  legacyReads = 0; versionTarget = key; empty = false; versionRegistry = 'p5-matrix-v2'
  server.use(
    http.get('/sapi/forecast/capabilities', () => HttpResponse.json({ data: { targets: [row], registry_version: 'p5-matrix-v2', limitations: [] } })),
    http.get('/sapi/forecast', () => { legacyReads += 1; return HttpResponse.json({ data: { reports: [] } }) }),
    http.get('/sapi/forecast/research-history', ({ request }) => {
      expect(new URL(request.url).searchParams.get('target_key')).toBe(key)
      return HttpResponse.json({ data: { schema_available: true, items: empty ? [] : [{ forecast_version: 'p5-result:labelled-fixture', target_key: versionTarget, result_state: 'insufficient_samples', data_cutoff_at: '2026-12-15 01:53:38', environment: 'development_test', provenance: 'back_simulated', evidence_json: [{ registry_version: versionRegistry, reason: '近期合格独立事件不足，未训练', qualification: { candidate_count: 1, eligible_count: 0, reasons: ['insufficient_samples'] }, recovery_conditions: ['接入合格行情'] }] }] } })
    }),
  )
})

const route = '/forecast?asset=ust&instrument=UST_5Y&horizon=5D&type=direction'

describe('P5 exact target and refusal versions', () => {
  it.each(['/forecast', '/forecast?asset=invalid', '/forecast?asset=ust&instrument=CN_GB_10Y'])('never falls back for %s', async (path) => {
    renderWithProviders(<ForecastPage />, { route: path, withAuth: false })
    expect(await screen.findByText(/请选择已登记的资产与标的/)).toBeInTheDocument()
    expect(legacyReads).toBe(0)
    expect(screen.queryByText('10Y 国债收益率预测')).not.toBeInTheDocument()
  })

  it('shows the exact UST 5Y rejection, provenance and recovery without fake numbers', async () => {
    renderWithProviders(<ForecastPage />, { route, withAuth: false })
    expect(await screen.findByText('近期样本不足，已生成拒绝版本')).toBeInTheDocument()
    expect(screen.getByText('p5-result:labelled-fixture')).toBeInTheDocument()
    expect(screen.getByText('0/1')).toBeInTheDocument()
    expect(screen.getByText(/back_simulated/)).toBeInTheDocument()
    expect(screen.getByText('接入合格行情')).toBeInTheDocument()
    expect(legacyReads).toBe(0)
  })

  it('requires an explicit instrument after choosing an asset', async () => {
    const user = userEvent.setup()
    renderWithProviders(<ForecastPage />, { route: '/forecast', withAuth: false })
    await screen.findByText(/请选择已登记的资产与标的/)
    await user.selectOptions(screen.getByLabelText('预测资产'), 'us_treasury')
    expect(screen.getByLabelText('预测标的')).toHaveValue('')
    await user.selectOptions(screen.getByLabelText('预测标的'), 'UST_5Y')
    expect(await screen.findByText('近期样本不足，已生成拒绝版本')).toBeInTheDocument()
    expect(legacyReads).toBe(0)
  })

  it('does not show a cached version for another target', async () => {
    versionTarget = 'cn_gov_bond:CN_GB_10Y:yield:5D:direction'
    renderWithProviders(<ForecastPage />, { route, withAuth: false })
    expect(await screen.findByText('资格版本与所选目标不一致，已拒绝展示')).toBeInTheDocument()
    expect(screen.queryByText('p5-result:labelled-fixture')).not.toBeInTheDocument()
  })

  it('links to market data when no qualification version exists', async () => {
    empty = true
    renderWithProviders(<ForecastPage />, { route, withAuth: false })
    expect(await screen.findByText('尚无该目标的资格版本')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '查看资产行情' })).toHaveAttribute(
      'href',
      '/info?asset_scope=us_treasury&instrument=UST_5Y'
    )
  })
})

it('rejects a version produced under an older registry', async () => {
  versionRegistry = 'p5-capability-v1'
  renderWithProviders(<ForecastPage />, { route, withAuth: false })
  expect(await screen.findByText('资格版本未通过当前登记核验，未显示旧结果')).toBeInTheDocument()
})
