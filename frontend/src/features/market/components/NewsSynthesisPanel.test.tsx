import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import type { NewsResearchFactor, NewsSynthesis } from '@/types'
import NewsSynthesisPanel, { synthesisNeedsPolling, usesMultiAssetPipeline } from './NewsSynthesisPanel'

function result(): NewsSynthesis {
  return {
    schema_version: 'unit', event_id: 1, p2_run_id: 2, p3_task_id: 3,
    context_sha256: 'hash', model_name: 'glm', data_cutoff_at: '2026-12-25T00:00:00Z',
    overall_summary: '政策对各资产的影响通过不同指标传导', approved_factor_count: 1,
    assessments: ['2Y', '5Y', '10Y', '30Y'].map((instrument, i) => ({
      impact_id: i + 10, asset_scope: 'ust', instrument_id: instrument, target_metric: 'yield',
      horizon: 'short', analysis_state: 'impact_identified', synthesis_state: 'impact_identified',
      target_direction: 'down', market_effect: 'bullish', reason: `${instrument} 的传导理由`,
      dominant_logic: '政策预期', application_ids: [i + 100], evidence_ids: [4],
      information_gaps: [], invalidations: ['政策预期未实现'],
    })),
    cross_asset_notes: [{ note: '期限差异需要分别解释', impact_ids: [10, 11], evidence_ids: [4] }],
    conflicts: [], coverage: [{ asset_scope: 'credit', status: 'analysis_failed', impact_ids: [] }],
  }
}

describe('NewsSynthesisPanel', () => {
  it('默认收起分资产研判总按钮，点开后单项仍默认收起，支持展开查看全部美债期限及跳转', async () => {
    const user = userEvent.setup()
    const selectAsset = vi.fn()
    const selectFactor = vi.fn()
    const factor = { factor_ref: 'r-7', application_id: 100, name: '政策预期' } as NewsResearchFactor
    const { container } = render(
      <NewsSynthesisPanel result={result()} analysis={{ status: 'completed' }} factors={[factor]}
        onSelectAsset={selectAsset} onSelectFactor={selectFactor} />,
    )

    // 默认外层总按钮收起，不铺开分资产列表
    const groupToggle = screen.getByRole('button', { name: /分资产研判 \(4\)/ })
    expect(groupToggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryAllByRole('article')).toHaveLength(0)
    expect(screen.getByText('信用债：分析失败')).toBeInTheDocument()
    expect(screen.getByText('期限差异需要分别解释')).toBeInTheDocument()

    // 点开总按钮后：4 项默认全部折叠
    await user.click(groupToggle)
    expect(groupToggle).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getAllByRole('article')).toHaveLength(4)
    const detailsList = Array.from(container.querySelectorAll('details.news-synth-details'))
    expect(detailsList).toHaveLength(4)
    for (const el of detailsList) {
      expect(el).not.toHaveAttribute('open')
    }
    expect(screen.getByText('30Y 的传导理由')).toBeInTheDocument()

    // 点开单项或一键全部展开后，可点击证据与因子跳转
    await user.click(screen.getByRole('button', { name: /全部展开/ }))
    for (const el of detailsList) {
      expect(el).toHaveAttribute('open')
    }
    await user.click(screen.getAllByRole('button', { name: '查看资产影响及证据' })[0])
    await user.click(screen.getByRole('button', { name: '政策预期' }))
    expect(selectAsset).toHaveBeenCalledWith('ust')
    expect(selectFactor).toHaveBeenCalledWith('r-7')

    await user.click(screen.getByRole('button', { name: /全部收起/ }))
    for (const el of detailsList) {
      expect(el).not.toHaveAttribute('open')
    }
  })

  it.each(['queued', 'failed', 'outdated', 'upstream_failed', 'waiting_p3'] as const)(
    '%s 时不把旧结果当作本轮成功结果', status => {
      render(<NewsSynthesisPanel result={result()} analysis={{ status }} onSelectAsset={vi.fn()} onSelectFactor={vi.fn()} />)
      expect(screen.queryByText('政策对各资产的影响通过不同指标传导')).not.toBeInTheDocument()
      expect(screen.getByRole('status')).not.toBeEmptyDOMElement()
    },
  )

  it('无合格因子时仍正常展示已保存资产影响，不误报任务失败', async () => {
    const user = userEvent.setup()
    render(<NewsSynthesisPanel result={{ ...result(), approved_factor_count: 0 }} analysis={{ status: 'completed' }}
      onSelectAsset={vi.fn()} onSelectFactor={vi.fn()} />)
    expect(screen.getByRole('status')).toHaveTextContent('综合研判完成')
    expect(screen.getByText('政策对各资产的影响通过不同指标传导')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /分资产研判 \(4\)/ }))
    expect(screen.getAllByRole('article')).toHaveLength(4)
  })

  it('按北京时间起点区分历史，P3 完成后仍轮询处理中研判', () => {
    expect(usesMultiAssetPipeline('2026-11-21T23:59:59')).toBe(false)
    expect(usesMultiAssetPipeline('2026-11-22T00:00:00')).toBe(true)
    expect(usesMultiAssetPipeline('2026-11-21T16:00:00Z')).toBe(true)
    expect(synthesisNeedsPolling('queued')).toBe(true)
    expect(synthesisNeedsPolling('waiting_p3')).toBe(true)
    expect(synthesisNeedsPolling('completed')).toBe(false)
    expect(synthesisNeedsPolling('failed')).toBe(false)
  })
})
