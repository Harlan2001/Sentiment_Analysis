import { expect, test } from '@playwright/test'

const horizons = ['1D', '5D', '20D']

function target(asset_scope: string, instrument_id: string, target_metric: string, horizon: string, capability_status: string, reason: string, blockers: string[], legacy = false) {
  return {
    target_key: `${asset_scope}:${instrument_id}:${target_metric}:${horizon}:direction`,
    asset_scope, instrument_id, target_metric, horizon,
    unit: target_metric === 'futures_price' ? 'price_point' : 'percent',
    observation_count: horizon === '1D' ? 1 : horizon === '5D' ? 5 : 20,
    forecast_type: 'direction', calendar_id: asset_scope === 'us_treasury' ? 'US_BOND' : 'CN_BOND',
    label_definition: `${instrument_id}未来${horizon}真实变化方向`,
    evaluation_methods: ['direction_accuracy'], required_data: ['historical_available_at'],
    capability_status, capability_reason: reason, blockers, legacy_compatible: legacy,
    registry_version: 'p5-capability-v1',
  }
}

test('保留中国国债报告，并对美债和期货展示真实能力门槛', async ({ page }) => {
  const targets = [
    ...horizons.map(horizon => target('cn_gov_bond', 'CN_GB_10Y', 'yield', horizon, 'legacy_compatible', '保留旧链路', ['旧概率未校准'], true)),
    ...horizons.map(horizon => target('us_treasury', 'UST_10Y', 'yield', horizon, 'engineering_only', '真实日频收益率可用于测试链路', ['历史available_at缺失'])),
    ...horizons.map(horizon => target('cn_treasury_futures', 'FUT_T', 'futures_price', horizon, 'blocked', '当前只有会员持仓结构', ['缺少合格OHLC/结算价历史'])),
  ]
  await page.route('**/sapi/forecast/capabilities', route => route.fulfill({ json: { data: {
    registry_version: 'p5-capability-v1', stage_status: 'conditional_admission_engineering', targets, limitations: [],
  } } }))
  await page.route('**/sapi/forecast/research-history**', route => route.fulfill({ json: { data: { items: [], schema_available: true } } }))
  await page.route('**/sapi/forecast/history?**', route => route.fulfill({ json: { data: { history: [] } } }))
  await page.route('**/sapi/forecast', route => route.fulfill({ json: { data: { count: 1, reports: [{
    trade_date: '2026-12-01', model_name: 'legacy-model', prompt_version: 'v2.4', forecast_type: 'full_report', created_at: '2026-12-01 18:00:00',
    prediction: {
      预测标的: { 名称: '中债国债到期收益率', 期限: '10Y', 方向口径: '上涨/下跌均指10Y国债收益率方向' },
      报告摘要: '保留的中国国债预测报告',
      预测结果: { 周: { 上涨概率: 0.4, 下跌概率: 0.6, 上涨基点: 2, 下跌基点: -2, 置信度: 0.6, 分析理由: '测试旧链路' } },
    },
  }] } } }))

  await page.goto('/forecast')
  await expect(page.getByText('请选择已登记的资产与标的；缺失或无效目标不会回退中国10Y国债')).toBeVisible()

  await page.goto('/forecast?asset=cgb&instrument=CN_GB_10Y&legacy=1')
  await expect(page.getByRole('heading', { name: '10Y 国债收益率预测' })).toBeVisible()
  await expect(page.getByText('保留的中国国债预测报告')).toBeVisible()

  await page.getByLabel('预测资产').selectOption('us_treasury')
  await page.getByLabel('预测标的').selectOption('UST_10Y')
  await expect(page).toHaveURL(/asset=us_treasury/)
  await expect(page.getByRole('heading', { name: '当前证据不足，尚不能生成正式预测' })).toBeVisible()
  await expect(page.getByText('历史available_at缺失')).toBeVisible()
  await expect(page.locator('.forecast-capability-state[role="status"]')).toContainText('拒绝预测不代表市场中性')
  await expect(page.getByText('保留的中国国债预测报告')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '历史报告' })).toHaveCount(0)

  await page.getByLabel('预测资产').selectOption('cn_treasury_futures')
  await page.getByLabel('预测标的').selectOption('FUT_T')
  await expect(page).toHaveURL(/asset=cn_treasury_futures/)
  await expect(page.getByRole('heading', { name: '当前目标不具备预测资格' })).toBeVisible()
  await expect(page.getByText('缺少合格OHLC/结算价历史')).toBeVisible()
  await expect(page.getByRole('button', { name: '历史报告' })).toHaveCount(0)
})

test('四资产多期限预测深链刷新后保留目标且不提交生成请求', async ({ page }) => {
  const instruments = [
    ['cn_gov_bond', 'CN_GB_10Y', 'yield'],
    ['credit_bond', 'AAA_MTN_5Y', 'credit_spread'],
    ['cn_treasury_futures', 'FUT_T', 'futures_price'],
    ['us_treasury', 'UST_5Y', 'yield'],
  ]
  const targets = instruments.flatMap(([asset, instrument, metric]) => horizons.map(horizon =>
    target(asset, instrument, metric, horizon, 'blocked', '测试证据不足', ['缺少合格历史样本'])))
  await page.route('**/sapi/auth/status', route => route.fulfill({ json: {
    auth_enabled: false, user_id: 1, is_admin: true, role: 'admin',
  } }))
  await page.route('**/sapi/forecast/capabilities', route => route.fulfill({ json: { data: {
    registry_version: 'p5-capability-v1', stage_status: 'conditional_admission_engineering',
    targets, limitations: [],
  } } }))
  await page.route('**/sapi/forecast/research-history**', route => route.fulfill({ json: { data: {
    items: [], schema_available: true,
  } } }))
  const writes: string[] = []
  page.on('request', request => {
    const path = new URL(request.url()).pathname
    if (path.startsWith('/sapi/forecast') && request.method() !== 'GET') writes.push(path)
  })
  for (const [asset, instrument, metric] of instruments) {
    for (const horizon of horizons) {
      const query = new URLSearchParams({ asset, instrument, target_metric: metric, horizon, type: 'direction' })
      await page.goto('/forecast?' + query)
      await page.reload()
      await expect(page.getByLabel('预测标的', { exact: true })).toHaveValue(instrument)
      await expect(page.getByLabel('预测周期选择', { exact: true })).toHaveValue(horizon)
      await expect(page.getByRole('heading', { name: '当前目标不具备预测资格' })).toBeVisible()
    }
  }
  expect(writes).toEqual([])
})
