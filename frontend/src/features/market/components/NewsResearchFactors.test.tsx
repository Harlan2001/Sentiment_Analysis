import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { NewsResearchFactor } from '@/types'
import NewsResearchFactors from './NewsResearchFactors'

const item = (impactId: number): NewsResearchFactor => ({
  factor_id: 1, factor_ref: 'r-1', name: '政策宽松预期', category: 'POLICY', event_id: 2,
  impact_id: impactId, application_id: impactId, review_id: impactId,
  asset_scope: 'ust', instrument_id: '10Y', target_metric: 'yield', target_direction: 'down',
  market_effect: 'bullish', horizon: 'short', driver: '证据支持政策预期变化', publication_key: 'p3-event:test',
})

describe('news research factors', () => {
  it('renders every approved application and opens the existing research factor', () => {
    const select = vi.fn()
    render(<NewsResearchFactors items={Array.from({ length: 7 }, (_, i) => item(i + 1))}
      analysis={{ status: 'completed' }} onSelect={select} />)
    const buttons = screen.getAllByRole('button', { name: /政策宽松预期/ })
    expect(buttons).toHaveLength(7)
    fireEvent.click(buttons[0])
    expect(select).toHaveBeenCalledWith('r-1')
  })

  it('keeps no qualified factors separate from analysis failure', () => {
    const { rerender } = render(<NewsResearchFactors analysis={{ status: 'completed' }} onSelect={vi.fn()} />)
    expect(screen.getByText('本轮没有通过审核的因子关联。')).toBeInTheDocument()
    rerender(<NewsResearchFactors analysis={{ status: 'failed', reason: '审核响应无效' }} onSelect={vi.fn()} />)
    expect(screen.getByRole('status')).toHaveTextContent('因子处理失败')
    expect(screen.getByText('审核响应无效')).toBeInTheDocument()
    expect(screen.queryByText('本轮没有通过审核的因子关联。')).not.toBeInTheDocument()
  })

  it('explains queued and superseded inputs without showing old relations', () => {
    const { rerender } = render(<NewsResearchFactors analysis={{ status: 'queued' }} onSelect={vi.fn()} />)
    expect(screen.getByRole('status')).toHaveTextContent('排队中')
    rerender(<NewsResearchFactors analysis={{ status: 'outdated' }} onSelect={vi.fn()} />)
    expect(screen.getByRole('status')).toHaveTextContent('资产影响已更新')
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})
