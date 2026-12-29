import { screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { fetchNewsById } from '@/api/market'
import { renderWithProviders } from '@/test/render'
import NewsDetailPanel from './NewsDetailPanel'

vi.mock('@/api/market', () => ({
  fetchNewsById: vi.fn(), fetchNewsYieldData: vi.fn().mockResolvedValue({ data: [] }),
  fetchSimilarNews: vi.fn().mockResolvedValue([]),
}))
vi.mock('./WatchlistAction', () => ({ WatchlistAction: () => null }))
vi.mock('./EventImpactDetail', () => ({ default: () => null }))
vi.mock('./ResearchFactorDetailPanel', () => ({ default: () => null }))
vi.mock('./NewsAnalysisProcess', () => ({ default: ({ reason }: { reason: string }) => <p>{reason}</p> }))

describe('NewsDetailPanel 综合研判与历史边界', () => {
  it.each([
    ['2026-11-22T00:00:00', false], ['2026-11-21T23:59:59', true],
  ] as const)('%s 的旧国债说明显示规则', async (publishedAt, historical) => {
    vi.mocked(fetchNewsById).mockResolvedValue({
      id: 1, title: '测试新闻', publish_time: publishedAt, reason: '旧国债分析理由',
      factors: [{ code: 'OLD', name: '旧因子' }], synthesis_analysis: { status: 'queued' },
    })
    renderWithProviders(<NewsDetailPanel newsId={1} onClose={vi.fn()} onNewsClick={vi.fn()} />, { withAuth: false })
    await screen.findByRole('heading', { name: '测试新闻' })
    if (historical) {
      expect(screen.getByText('旧国债分析理由')).toBeInTheDocument()
      expect(screen.queryByRole('region', { name: '多资产综合研判' })).not.toBeInTheDocument()
    } else {
      expect(screen.queryByText('旧国债分析理由')).not.toBeInTheDocument()
      expect(screen.queryByText('旧因子')).not.toBeInTheDocument()
      expect(screen.getByRole('region', { name: '多资产综合研判' })).toBeInTheDocument()
    }
  })
})
