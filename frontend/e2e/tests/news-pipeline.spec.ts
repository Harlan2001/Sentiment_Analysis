import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

const root = fileURLToPath(new URL('../../../', import.meta.url))
let fixture: { news_id: number; prefix: string; title: string; published: string }

function seed(...args: string[]) {
  return JSON.parse(execFileSync('uv', ['run', '--no-sync', 'python', '-m', 'scripts.news_pipeline_fixture', ...args], {
    cwd: root, env: process.env, encoding: 'utf8',
  }))
}

test.beforeAll(() => { fixture = seed('--create') })
test.afterAll(() => { if (fixture) seed('--cleanup', fixture.prefix) })

test('raw news reaches real list, research detail, calendar and task center through the automatic queue', async ({ page, request }) => {
  test.setTimeout(120_000)
  // Similarity search is outside this pipeline and requires an embedding model, which is forbidden here.
  await page.route('**/sapi/news/similar?**', route => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify({ data: [] }),
  }))
  const trigger = await request.post('http://127.0.0.1:8000/sapi/internal/pipeline/trigger', {
    data: { idempotency_key: fixture.prefix, mode: 'model_missing' },
  })
  expect(trigger.ok()).toBeTruthy()
  await expect.poll(async () => {
    const response = await request.get(`http://127.0.0.1:8000/sapi/news/${fixture.news_id}`)
    return (await response.json()).data.score_status
  }, { timeout: 90_000, intervals: [250, 500, 1000] }).toBe('completed')

  const detail = (await (await request.get(`http://127.0.0.1:8000/sapi/news/${fixture.news_id}`)).json()).data
  expect(detail.score_version).toBe('multi_asset_v2')
  expect(detail.research_factors).toHaveLength(7)
  expect(detail.analysis_process).toBeNull()
  await page.goto('/market')
  await page.getByText(fixture.title, { exact: true }).first().click()
  await expect(page.getByRole('heading', { name: fixture.title })).toBeVisible()
  await expect(page.getByRole('region', { name: '多资产综合研判' })).toBeVisible()
  await expect(page.getByRole('region', { name: '多资产因子关联' })).toBeVisible()
  await expect(page.getByRole('region', { name: '新闻重要性' })).toBeVisible()

  await page.goto(`/returns?date=${fixture.published.slice(0, 10)}`)
  await expect(page.getByText(fixture.title, { exact: true }).first()).toBeVisible()
  await page.goto('/computer')
  await expect(page.getByText(fixture.title, { exact: false }).first()).toBeVisible()
})
