import { createRequire } from 'node:module'
import { readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { resolve, sep } from 'node:path'
import { createHash } from 'node:crypto'
import assert from 'node:assert/strict'
const require = createRequire(new URL('../frontend/package.json', import.meta.url))
const { chromium, expect } = require('@playwright/test')
// Explicit, previously verified development fixtures; this runner never provisions data.
const repo = fileURLToPath(new URL('../', import.meta.url))
if (!process.argv[2]) throw new Error('Usage: node scripts/verify_p8_runtime_browser.mjs <ignored-fixture-directory>')
const out = resolve(process.argv[2]) + sep
const server = JSON.parse(await readFile(out + 'server.json', 'utf8'))
assert(server.session_read_only === true && server.identity?.ro === 1)
assert(typeof server.identity.db === 'string' && server.identity.db.endsWith('_test'))
for (const [path, expected] of Object.entries(server.source_sha256 || {})) {
  const actual = createHash('sha256')
    .update((await readFile(resolve(repo, path), 'utf8')).replace(/\r\n/g, '\n'))
    .digest('hex')
  assert.equal(actual, expected, 'Restart the verified test service after changing backend source')
}
const base = process.env.P8_BROWSER_URL || 'http://127.0.0.1:5180'
const apiBase = process.env.P8_API_URL || 'http://127.0.0.1:8013'
for (const address of [base, apiBase]) {
  const url = new URL(address)
  assert(['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname), 'Only a local verified test harness is allowed')
  assert(url.protocol === 'http:' && !url.username && !url.password)
}
const cases = JSON.parse(await readFile(out + 'case.json', 'utf8')),
  credentials = JSON.parse(await readFile(out + 'credentials.json', 'utf8'))
assert.equal(cases.usage, 'development_test')
assert(cases.prefix.startsWith('development_test_'))
const traces = JSON.parse(await readFile(out + 'trace.json', 'utf8'))
const browser = await chromium.launch({
  executablePath: process.env.P8_BROWSER_EXECUTABLE || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true,
})
const results = [],
  errors = [],
  writes = [],
  httpErrors = []
let injectedFault = false
async function check(name, fn) {
  try {
    await fn()
    results.push({ name, status: 'passed' })
  } catch (e) {
    results.push({ name, status: 'failed', reason: e.message.slice(0, 350) })
  }
}
async function make(role) {
  const c = await browser.newContext({
    viewport: { width: 1600, height: 1100 },
  })
  if (role !== 'anonymous')
    await c.addInitScript(
      (token) => localStorage.setItem('auth_token', JSON.stringify(token)),
      credentials[role + '_token']
    )
  await c.route('**/sapi/**', (r) => {
    if (r.request().method() !== 'GET') {
      writes.push(new URL(r.request().url()).pathname)
      return r.abort()
    }
    return r.continue()
  })
  const p = await c.newPage()
  p.on('pageerror', (e) => errors.push(e.message))
  p.on('response', (r) => {
    if (r.url().includes('/sapi/') && r.status() >= 500)
      httpErrors.push({
        path: new URL(r.url()).pathname,
        status: r.status(),
        injected: injectedFault,
      })
  })
  return { c, p }
}
async function go(p, path) {
  await p.goto(base + path)
  await p.waitForTimeout(800)
  const close = p.locator('dialog[open]').getByRole('button', { name: '关闭', exact: true })
  if (await close.count()) await close.click()
}
async function api(role, path) {
  const r = await fetch(apiBase + path, {
    headers: role === 'anonymous' ? {} : { Authorization: 'Bearer ' + credentials[role + '_token'] },
  })
  return { status: r.status, body: await r.json().catch(() => null) }
}
const { c, p } = await make('admin')
try {
  for (const [asset, instrument] of [
    ['cgb', 'CN_GB_10Y'],
    ['credit', 'AAA_MTN_3Y'],
    ['futures', 'FUT_T'],
    ['ust', 'UST_5Y'],
  ]) {
    await check(asset + ' news-event-factor-market-forecast context', async () => {
      const trace = traces.find((r) => r.asset_scope === asset)
      assert(trace)
      const q =
        '?' +
        new URLSearchParams({
          asset,
          instrument,
          target_metric: asset === 'credit' ? 'credit_spread' : asset === 'futures' ? 'futures_price' : 'yield',
          horizon: '5D',
          data_cutoff: '2026-12-15T01:53:38.751249Z',
        })
      await go(p, '/news/' + trace.news_id + q)
      await expect(p.getByRole('heading', { name: '四资产影响', exact: true })).toBeVisible({ timeout: 15000 })
      // The four-asset event panel is frozen; verify all tabs, no task submission.
      assert.equal(
        (await p
          .locator('button')
          .filter({ hasText: /中国国债|信用债|国债期货|美债/ })
          .count()) >= 4,
        true
      )
      const assetName = {
        cgb: '中国国债',
        credit: '信用债',
        futures: '国债期货',
        ust: '美债',
      }[asset]
      await p
        .locator('button')
        .filter({ hasText: new RegExp('^' + assetName) })
        .first()
        .click()
      await expect(p.getByLabel(assetName + '影响详情', { exact: true })).toBeVisible()
      const evidence = p
        .getByLabel(assetName + '影响详情', { exact: true })
        .getByRole('button')
        .filter({ hasText: /^E\d+/ })
      assert((await evidence.count()) > 0)
      await evidence.first().click()
      await expect(p.getByLabel('证据详情')).toContainText('可获得于')
      await p.getByRole('button', { name: '← 返回影响分析', exact: true }).click()
      if (asset === 'ust') await p.screenshot({ path: out + 'news-frozen.png', fullPage: true })
      // Existing P2/P3 relation is checked by trace.json; no invented UI edge.
      await go(p, '/factor/r-' + trace.factor_id + q)
      await expect(p.getByRole('heading', { name: '资产应用', exact: true })).toBeVisible({ timeout: 15000 })
      assert.equal(await p.getByRole('button', { name: '预测研究', exact: true }).count(), 0)
      assert.equal(await p.getByRole('button', { name: '策略研究', exact: true }).count(), 0)
      await go(p, '/returns' + q)
      await p.getByLabel('研究上下文').waitFor()
      assert((await p.getByLabel('研究上下文').textContent()).includes(instrument))
      if (asset === 'ust') {
        assert(await p.getByRole('button', { name: '5Y', exact: true }).isVisible())
        assert((await p.getByRole('button', { name: '5Y', exact: true }).getAttribute('class')).includes('active'))
      }
      const research = p.locator('a').filter({ hasText: '研究分析' }).first()
      await research.click()
      await p.waitForTimeout(350)
      assert.equal(new URL(p.url()).searchParams.get('instrument'), instrument)
      const forecast = p.locator('a[href^="/forecast?"]').first()
      await forecast.click()
      await p.getByLabel('研究上下文').waitFor()
      assert.equal(new URL(p.url()).searchParams.get('asset'), asset)
      await expect(p.locator('body')).toContainText('证据不足', {
        timeout: 15000,
      })
      await expect(p.getByLabel('预测标的', { exact: true })).toHaveValue(instrument)
      await expect(p.getByLabel('预测周期选择', { exact: true })).toHaveValue('5D')
      await expect(p.getByLabel('预测资格版本', { exact: true })).toContainText('拒绝版本')
    })
  }
  await check('portfolio missing_data and P7 development_test evidence', async () => {
    const q = '?asset=ust&instrument=UST_5Y&horizon=5D'
    await go(p, '/portfolio/' + cases.portfolios.admin + q)
    assert((await api('admin', '/sapi/research/portfolios/' + cases.portfolios.admin)).status === 200)
    assert((await p.locator('body').textContent()).includes('风险与情景研究'))
    await p.screenshot({ path: out + 'portfolio.png', fullPage: true })
    await go(p, '/strategy/research' + q + '&attempt=' + cases.p7_attempt)
    await expect(p.getByRole('heading', { name: 'P7 阶段资格', exact: true })).toBeVisible({ timeout: 15000 })
    const text = await p.locator('body').textContent()
    assert(text.includes('development_test'))
    assert(text.includes('受阻'))
    await p.getByRole('button', { name: '查看运行', exact: true }).click()
    assert.equal(new URL(p.url()).searchParams.get('instrument'), 'UST_5Y')
    await p.screenshot({ path: out + 'strategy.png', fullPage: true })
  })
  for (const role of ['admin', 'user', 'anonymous'])
    await check(role + ' permission and ownership', async () => {
      const status = (await api(role, '/sapi/auth/status')).body
      assert(status.auth_enabled === true)
      assert.equal((await api(role, '/sapi/workbench/users')).status, role === 'admin' ? 200 : 403)
      assert.equal(
        (await api(role, '/sapi/research/portfolios/' + cases.portfolios.admin)).status,
        role === 'admin' ? 200 : 404
      )
      assert.equal(
        (await api(role, '/sapi/research/strategies/attempts/' + cases.p7_attempt + '/result')).status,
        role === 'admin' ? 200 : 404
      )
      if (role === 'user')
        assert.equal((await api(role, '/sapi/research/portfolios/' + cases.portfolios.user)).status, 200)
      if (role !== 'admin') {
        const x = await make(role)
        try {
          await go(x.p, '/portfolio')
          const text = await x.p.locator('body').textContent()
          if (role === 'anonymous') assert(text.includes('登录'))
          else assert(!text.includes('T13 development_test admin'))
        } finally {
          await x.c.close()
        }
      }
    })
  await check('not-found and unavailable API errors are visible', async () => {
    await go(p, '/news/999999999')
    await expect(p.locator('body')).toContainText(/不存在|失败|未找到|暂无|不可用/, { timeout: 15000 })
    injectedFault = true
    await p.route('**/sapi/research-factors**', (r) =>
      r.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'development_test unavailable' }),
      })
    )
    await go(p, '/factors?asset=ust')
    await p.waitForTimeout(4500)
    assert((await p.locator('body').textContent()).match(/失败|重试|不可用/))
    await p.unroute('**/sapi/research-factors**')
    injectedFault = false
  })
  if (process.argv.includes('--forecast-matrix')) {
    const response = await api('admin', '/sapi/forecast/capabilities')
    assert.equal(response.status, 200)
    const targets = response.body.data.targets.filter((target) => target.forecast_type === 'direction')
    assert.equal(targets.length, 48)
    const aliases = {
      cn_gov_bond: 'cgb',
      credit_bond: 'credit',
      cn_treasury_futures: 'futures',
      us_treasury: 'ust',
    }
    for (const target of targets) {
      await check(`Registry ${target.instrument_id} ${target.horizon} refusal`, async () => {
        const query = new URLSearchParams({
          asset: aliases[target.asset_scope],
          instrument: target.instrument_id,
          target_metric: target.target_metric,
          horizon: target.horizon,
          type: 'direction',
        })
        await go(p, '/forecast?' + query)
        await expect(p.getByLabel('预测标的', { exact: true })).toHaveValue(target.instrument_id)
        await expect(p.getByLabel('预测周期选择', { exact: true })).toHaveValue(target.horizon)
        await expect(p.getByLabel('预测类型', { exact: true })).toHaveValue('direction')
        await expect(p.getByLabel('预测资格版本', { exact: true })).toContainText('拒绝版本', { timeout: 15000 })
      })
    }
  }
  assert.equal(writes.filter((path) => path !== '/sapi/dashboard/behavior/batch').length, 0)
  assert.equal(errors.length, 0)
} finally {
  await c.close()
  await browser.close()
  await writeFile(
    out + 'browser.json',
    JSON.stringify(
      {
        results,
        page_errors: errors,
        http_errors: httpErrors,
        write_requests: writes,
        business_write_requests: writes.filter((path) => path !== '/sapi/dashboard/behavior/batch'),
        telemetry_attempts: writes.filter((path) => path === '/sapi/dashboard/behavior/batch').length,
      },
      null,
      2
    )
  )
  console.log(
    JSON.stringify({
      results,
      page_errors: errors.length,
      http_errors: httpErrors,
      write_requests: writes.length,
    })
  )
}
if (results.some((r) => r.status === 'failed')) process.exitCode = 1
