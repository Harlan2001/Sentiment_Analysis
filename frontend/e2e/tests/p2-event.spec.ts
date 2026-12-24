import { expect, test } from '@playwright/test'

test('资产筛选到事件影响、证据详情并返回原筛选', async ({ page }) => {
  let requestedAsset = ''
  await page.route('**/sapi/discover/news?**', async (route) => {
    const url = new URL(route.request().url())
    requestedAsset = url.searchParams.get('asset_scope') || requestedAsset
    await route.fulfill({ json: { data: {
      items: [{ id: 101, title: 'FOMC 下调政策利率 50 个基点', summary: '', pub_time: '2024-09-18 18:00:00', source: 'fed', source_name: 'Federal Reserve', thumbnail: null, direction: null, reason: '', factors: [], importance_score: null, final_score: null, score_signals: null, top_category: null }],
      total: 1, page: 1, page_size: 20, total_pages: 1,
    } } })
  })
  await page.route('**/sapi/discover/market-panel', (route) => route.fulfill({ json: { data: { yields: { items: [], spread_10y2y: null, update_date: '' }, factors: [], ai_summary: null } } }))
  await page.route('**/sapi/credit-spread**', (route) => route.fulfill({ json: { data: { latest: null, series: [], available_terms: [], term_structure: [], term: '10Y' } } }))
  await page.route('**/sapi/futures/overview**', (route) => route.fulfill({ json: { data: { trade_date: null, varieties: [], contracts: [], comparison: [] } } }))
  await page.route('**/sapi/treasury/spread**', (route) => route.fulfill({ json: { data: { latest: null, series: [], available_terms: [], curve: [], term: '10Y' } } }))
  await page.route('**/sapi/news/101/yield?**', (route) => route.fulfill({ json: { data: { news_id: 101, period: '10年', data: [] } } }))
  await page.route('**/sapi/news/similar?**', (route) => route.fulfill({ json: { data: [] } }))
  await page.route('**/sapi/news/101', (route) => route.fulfill({ json: { data: {
    id: 101,
    title: 'FOMC 下调政策利率 50 个基点',
    source: 'Federal Reserve',
    publish_time: '2024-09-18T18:00:00',
    direction: null,
    factors: [],
    content_blocks: [],
    asset_impacts: [
      { id: 1, asset_scope: 'cgb', instrument_id: 'ALL', target_metric: 'yield', target_direction: null, market_effect: null, analysis_state: 'insufficient_evidence', reason: '证据不足' },
      { id: 2, asset_scope: 'credit', instrument_id: 'ALL', target_metric: 'credit_spread', target_direction: null, market_effect: null, analysis_state: 'insufficient_evidence', reason: '证据不足' },
      { id: 3, asset_scope: 'futures', instrument_id: 'ALL', target_metric: 'futures_price', target_direction: null, market_effect: null, analysis_state: 'insufficient_evidence', reason: '证据不足' },
      { id: 4, asset_scope: 'ust', instrument_id: '2Y', target_metric: 'yield', target_direction: 'down', market_effect: 'bullish', analysis_state: 'impact_identified', reason: '政策利率预期下移', transmission_path_json: ['FOMC降息', '短端预期下移', '2Y收益率下行'], invalidations_json: ['通胀重新上行'], evidence_ids_json: [7], confidence: 0.85 },
    ],
    public_event: {
      id: 9, canonical_title: 'FOMC于2024年9月下调政策利率', event_type: 'central_bank_decision', fact_state: 'fact', summary: '已确认的利率决定。', event_time_precision: 'minute', available_at: '2024-09-18T18:00:00', asset_impacts: [],
      evidence: [{ id: 7, evidence_type: 'news', source_name: 'Federal Reserve', content_nature: 'reported_material', title: 'FOMC statement', excerpt: '委员会决定将目标区间下调50个基点。', available_at: '2024-09-18T18:00:00', source_version: 'abc123456789' }],
    },
  } } }))

  await page.goto('/market')
  const toolbar = page.locator('.news-toolbar')
  await toolbar.getByRole('button', { name: /资产.*全部资产/ }).click()
  await page.getByRole('button', { name: '美债', exact: true }).last().click()
  await expect.poll(() => requestedAsset).toBe('ust')
  await page.getByText('FOMC 下调政策利率 50 个基点').click()
  for (const [asset, label] of [['中国国债', '中国国债影响详情'], ['信用债', '信用债影响详情'], ['国债期货', '国债期货影响详情']] as const) {
    await page.getByRole('button', { name: `查看${asset}影响详情` }).click()
    await expect(page.locator(`section[aria-label="${label}"]`)).toBeVisible()
    await page.getByRole('button', { name: '收起', exact: true }).click()
  }
  await page.getByRole('button', { name: '查看美债影响详情' }).click()
  await expect(page.getByText('政策利率预期下移')).toBeVisible()
  await page.getByText(/E7 · FOMC statement/).click()
  await expect(page.getByText('委员会决定将目标区间下调50个基点。')).toBeVisible()
  await page.getByText('← 返回影响分析').click()
  await page.getByRole('button', { name: '返回资讯页' }).click()
  await expect(page.getByText('FOMC 下调政策利率 50 个基点')).toBeVisible()
  await expect(toolbar.getByText('美债')).toBeVisible()
})
