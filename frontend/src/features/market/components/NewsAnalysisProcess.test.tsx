import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import type { NewsAnalysisProcess } from '@/types'
import NewsAnalysisProcessPanel from './NewsAnalysisProcess'

function stageDetails(name: string): HTMLDetailsElement {
  const details = screen.getByText(name).closest('details')
  if (!(details instanceof HTMLDetailsElement)) throw new Error(`未找到 ${name} 的阶段容器`)
  return details
}

describe('NewsAnalysisProcessPanel', () => {
  it('旧记录没有 process 时仍展示有效 reason，并排除待分析占位', () => {
    const { rerender } = render(
      <NewsAnalysisProcessPanel reason="旧版分析结论" horizon="中期" process={null} />,
    )

    expect(screen.getByText('分析结论')).toBeInTheDocument()
    expect(screen.getByText('旧版分析结论')).toBeInTheDocument()
    expect(screen.getByText('中期')).toBeInTheDocument()
    expect(screen.queryByText('AI 推导过程')).not.toBeInTheDocument()

    rerender(<NewsAnalysisProcessPanel reason=" 待分析 " horizon="短期" />)
    expect(screen.queryByText('分析结论')).not.toBeInTheDocument()
    expect(screen.queryByText('短期')).not.toBeInTheDocument()
  })

  it('按事件、因子、决策顺序展示阶段，展开后可见详细内容', async () => {
    const user = userEvent.setup()
    const process = {
      version: 'v1',
      stages: [
        {
          key: 'decision',
          attempts: 2,
          output: {
            dominant_logic: '货币宽松预期主导债市',
            conflicts: ['汇率约束可能限制宽松空间'],
            reason: '最终判断',
          },
        },
        {
          key: 'event_extraction',
          latency_ms: 1200,
          total_tokens: 321,
          output: {
            summary: '央行宣布降准',
            triggers: [
              { event: '降准 0.5 个百分点', evidence: '公告原文' },
              '资金利率下行',
            ],
            economic_variables: ['流动性', '无风险利率'],
            uncertainties: ['后续政策节奏'],
            insufficient_information: true,
          },
        },
        {
          key: 'factor_linking',
          output: {
            factors: [
              {
                code: 'FCT_LIQUIDITY',
                name: '流动性因子',
                category: 'monetary',
                direction: 'positive',
                logic_impact: '流动性宽松推动收益率下行',
                is_new_discovery: true,
              },
            ],
          },
        },
      ],
    } as unknown as NewsAnalysisProcess

    render(<NewsAnalysisProcessPanel reason="最终判断" horizon="中期" process={process} />)

    expect(screen.getByText('分析结论')).toBeInTheDocument()
    expect(screen.getByText('最终判断')).toBeInTheDocument()
    const stageNames = ['事件识别', '因子匹配与传导', '方向与冲突汇总']
    expect(screen.getAllByText(new RegExp(`^(${stageNames.join('|')})$`)).map((node) => node.textContent)).toEqual(stageNames)

    const eventDetails = stageDetails('事件识别')
    expect(eventDetails).not.toHaveAttribute('open')
    await user.click(screen.getByText('事件识别'))
    expect(eventDetails).toHaveAttribute('open')
    expect(within(eventDetails).getByText('央行宣布降准')).toBeVisible()
    expect(within(eventDetails).getByText('降准 0.5 个百分点')).toBeVisible()
    expect(within(eventDetails).getByText('证据：公告原文')).toBeVisible()
    expect(within(eventDetails).getByText('资金利率下行')).toBeVisible()
    expect(within(eventDetails).getByText('流动性')).toBeVisible()
    expect(within(eventDetails).getByText('无风险利率')).toBeVisible()
    expect(within(eventDetails).getByText('后续政策节奏')).toBeVisible()
    expect(within(eventDetails).getByText(/信息不足/)).toBeVisible()
    expect(within(eventDetails).getByText('耗时 1200 ms · tokens 321')).toBeInTheDocument()

    const factorDetails = stageDetails('因子匹配与传导')
    await user.click(screen.getByText('因子匹配与传导'))
    expect(factorDetails).toHaveAttribute('open')
    expect(within(factorDetails).getByText('流动性因子')).toBeVisible()
    expect(within(factorDetails).getByText('FCT_LIQUIDITY')).toBeVisible()
    expect(within(factorDetails).getByText('利多')).toBeVisible()
    expect(within(factorDetails).getByText('流动性宽松推动收益率下行')).toBeVisible()
    expect(within(factorDetails).getByText('新发现')).toBeVisible()

    const decisionDetails = stageDetails('方向与冲突汇总')
    await user.click(screen.getByText('方向与冲突汇总'))
    expect(decisionDetails).toHaveAttribute('open')
    expect(within(decisionDetails).getByText('货币宽松预期主导债市')).toBeVisible()
    expect(within(decisionDetails).getByText('汇率约束可能限制宽松空间')).toBeVisible()
    expect(within(decisionDetails).queryByText('最终判断')).not.toBeInTheDocument()
    expect(within(decisionDetails).getByText('尝试 2 次')).toBeInTheDocument()
  })

  it('因子为空数组时明确显示无相关因子', async () => {
    const user = userEvent.setup()
    const process = {
      version: 'v1',
      stages: [{ key: 'factor_linking', output: { factors: [] } }],
    } as unknown as NewsAnalysisProcess

    render(<NewsAnalysisProcessPanel process={process} />)
    await user.click(screen.getByText('因子匹配与传导'))

    expect(stageDetails('因子匹配与传导')).toHaveAttribute('open')
    expect(within(stageDetails('因子匹配与传导')).getByText('无相关因子')).toBeVisible()
  })

  it('null、非数组 stages、缺 output 和非法阶段项均不会导致崩溃', () => {
    const { rerender } = render(<NewsAnalysisProcessPanel reason="仍可展示" process={null} />)
    expect(screen.getByText('仍可展示')).toBeInTheDocument()
    expect(screen.queryByText('AI 推导过程')).not.toBeInTheDocument()

    rerender(
      <NewsAnalysisProcessPanel
        reason="仍可展示"
        process={{ version: 'broken', stages: { not: 'an array' } } as unknown as NewsAnalysisProcess}
      />,
    )
    expect(screen.queryByText('AI 推导过程')).not.toBeInTheDocument()

    rerender(
      <NewsAnalysisProcessPanel
        reason="仍可展示"
        process={{
          version: 'broken',
          stages: [
            null,
            42,
            { key: 'event_extraction' },
            { key: 'factor_linking', output: { factors: 'not-an-array' } },
            { key: 'decision', output: null },
            { key: 'custom_stage', title: '自定义核查', output: { summary: '安全摘要' } },
          ],
        } as unknown as NewsAnalysisProcess}
      />,
    )

    expect(screen.getByText('事件识别')).toBeInTheDocument()
    expect(screen.getByText('因子匹配与传导')).toBeInTheDocument()
    expect(screen.getByText('方向与冲突汇总')).toBeInTheDocument()
    expect(screen.getByText('自定义核查')).toBeInTheDocument()
    expect(screen.getByText('安全摘要')).toBeInTheDocument()
    expect(screen.getByText('仍可展示')).toBeInTheDocument()
  })
})
