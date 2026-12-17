import { expect, test, type Page, type Route } from '@playwright/test'
import { STRATEGY_GENERATION_ENABLED } from '../../src/config/routes'

function json(route: Route, data: unknown) {
  return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ data }) })
}

async function mockStrategy(page: Page) {
  await page.route('**/sapi/auth/status', route => route.fulfill({
    contentType: 'application/json',
    body: JSON.stringify({ auth_enabled: false, user_id: 1, is_admin: true, role: 'admin' }),
  }))
  await page.route('**/sapi/workbench/sidebar', route => json(route, {
    projects: [], recent_conversations: [],
  }))
  await page.route('**/sapi/ai-strategy-generation/instruments', route => json(route, {
    default: 'FCT_T_MAIN',
    instruments: [
      {
        code: 'FCT_T_MAIN', label: '中金所10年期国债期货连续研究序列',
        capability_state: 'basic_validated', formal_backtest_enabled: false,
        legacy_generation_enabled: true,
        limitations: ['缺少具体合约映射、换月、成本、保证金和逐日结算证据'],
      },
      {
        code: 'FCT_TL_MAIN', label: '中金所30年期国债期货连续研究序列',
        capability_state: 'configured', formal_backtest_enabled: false,
        legacy_generation_enabled: true,
        limitations: ['连续序列不能直接成交，缺少具体合约与换月证据'],
      },
    ],
    excluded: [],
  }))
  await page.route('**/sapi/ai-strategy-generation/conversations/7', route => json(route, {
    conversation: {
      id: 7, title: 'P7 能力门控案例', instrument: null, status: 'active',
      current_local_version_no: 1, last_message_at: '2026-12-03T08:00:00Z',
      created_at: '2026-12-03T08:00:00Z', updated_at: '2026-12-03T08:00:00Z',
      summary: { turn_status: 'succeeded', verdict: 'passed', verdict_passed: true,
        failure_reason: null, instrument: 'T', instrument_code: 'FCT_T_MAIN',
        backtest_mode: 'bar', candle_interval: '1d', trade_count: 2, annual_return: '1%' },
    },
    messages: [{
      id: 2, sequence_no: 2, role: 'assistant', content: '', status: 'succeeded',
      system_draft_prompt: '[USER_EDITABLE_REQUIREMENT]\n研究策略\n[/USER_EDITABLE_REQUIREMENT]',
      final_sent_prompt: '研究策略', references_json: [],
      context_json: { instrument_code: 'FCT_T_MAIN', backtest_mode: 'bar', candle_interval: '1d' },
      validation_json: { verdict: 'passed', passed: true, retryable: false, steps: [],
        trade_count: 2, raw_trade_line: null, symbol_whitelisted: true, reason: 'legacy gate passed' },
      created_at: '2026-12-03T08:00:00Z', updated_at: '2026-12-03T08:01:00Z',
    }],
    versions: [{
      id: 11, source_message_id: 2, local_version_no: 1, name: 'v1',
      description: '旧链路固定响应', code: "self.Buy('FCT_T_MAIN', 1)",
      backtest_passed: true, backtest_exit_code: '0', backtest_summary: 'Total Orders 2',
      backtest_metrics_json: [{ key: 'total_orders', label: 'Total Orders', value: '2', tier: 'core', numeric: 2 }],
      created_at: '2026-12-03T08:01:00Z',
    }],
  }))
}

if (!STRATEGY_GENERATION_ENABLED) {
  for (const entry of ['/strategy', '/strategy/prompt?id=7&step=requirement']) {
    test(`策略入口关闭时保留提示且不请求策略接口：${entry}`, async ({ page }) => {
      const strategyRequests: string[] = []
      page.on('request', (request) => {
        const pathname = new URL(request.url()).pathname
        if (/^\/sapi\/(ai-strategy-generation|research\/strategies)(\/|$)/.test(pathname)) {
          strategyRequests.push(request.url())
        }
      })
      await mockStrategy(page)
      await page.goto(entry)

      const notice = page.getByRole('status').filter({
        hasText: '策略生成功能暂未开放，已有策略记录与代码均已保留。',
      })
      await expect(notice).toBeVisible()
      await expect(page.getByLabel('交易标的')).toHaveCount(0)
      await expect(page.getByRole('button', { name: '确认并生成', exact: true })).toHaveCount(0)
      await expect(page.getByRole('link', { name: '策略生成', exact: true })).toHaveCount(0)

      await page.reload()
      await expect(notice).toBeVisible()
      expect(strategyRequests).toEqual([])
    })
  }
} else {
  test('策略工作台展示真实能力限制且不把旧结果包装为正式回测', async ({ page }) => {
    await mockStrategy(page)
    await page.goto('/strategy/prompt?id=7&step=requirement')

    await expect(page.getByText('标的策略能力')).toBeVisible()
    await expect(page.getByText('基础验证')).toBeVisible()
    await expect(page.getByText(/可继续使用原 DreamStrategy 实验链路/)).toBeVisible()
    await expect(page.getByText(/缺少具体合约映射/)).toBeVisible()

    await page.getByLabel('交易标的').selectOption('FCT_TL_MAIN')
    await expect(page.getByText('已配置')).toBeVisible()
    await expect(page.getByText(/连续序列不能直接成交/)).toBeVisible()

    await page.getByRole('button', { name: /结果报告/ }).click()
    await expect(page.getByText('实验执行结果')).toBeVisible()
    await expect(page.getByText('非正式回测')).toBeVisible()
    await expect(page.getByText(/不代表该标的已通过 P7 正式研究回测能力验收/)).toBeVisible()
  })
}
