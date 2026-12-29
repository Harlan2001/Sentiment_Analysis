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
  it('保留全部美债期限，使用已有资产证据和研究因子详情入口', async () => {
    const selectAsset = vi.fn()
    const selectFactor = vi.fn()
    const factor = { factor_ref: 'r-7', application_id: 100, name: '政策预期' } as NewsResearchFactor
    render(<NewsSynthesisPanel result={result()} analysis={{ status: 'completed' }} factors={[factor]}
      onSelectAsset={selectAsset} onSelectFactor={selectFactor} />)
    expect(screen.getAllByRole('article')).toHaveLength(4)
    expect(screen.getByText('30Y 的传导理由')).toBeInTheDocument()
    expect(screen.getByText('信用债：分析失败')).toBeInTheDocument()
    expect(screen.getByText('期限差异需要分别解释')).toBeInTheDocument()
    await userEvent.click(screen.getAllByRole('button', { name: '查看资产影响及证据' })[0])
    await userEvent.click(screen.getByRole('button', { name: '政策预期' }))
    expect(selectAsset).toHaveBeenCalledWith('ust')
    expect(selectFactor).toHaveBeenCalledWith('r-7')
  })

  it.each(['queued', 'failed', 'outdated', 'upstream_failed', 'waiting_p3'] as const)(
    '%s 时不把旧结果当作本轮成功结果', status => {
      render(<NewsSynthesisPanel result={result()} analysis={{ status }} onSelectAsset={vi.fn()} onSelectFactor={vi.fn()} />)
      expect(screen.queryByText('政策对各资产的影响通过不同指标传导')).not.toBeInTheDocument()
      expect(screen.getByRole('status')).not.toBeEmptyDOMElement()
    },
  )

  it('无合格因子明确说明 P2 依据，不误报任务失败', () => {
    render(<NewsSynthesisPanel result={{ ...result(), approved_factor_count: 0 }} analysis={{ status: 'completed' }}
      onSelectAsset={vi.fn()} onSelectFactor={vi.fn()} />)
    expect(screen.getByText('本轮没有已通过的因子，说明依据已保存的资产影响。')).toBeInTheDocument()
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
