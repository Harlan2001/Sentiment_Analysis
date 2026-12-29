import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import NewsListRow from './NewsListRow'
import type { DiscoverNewsItem } from '@/types'

function makeItem(overrides: Partial<DiscoverNewsItem> = {}): DiscoverNewsItem {
  return {
    id: 1,
    title: '标题',
    summary: '',
    direction: 'positive',
    pub_time: '',
    source: 'wallstreetcn',
    source_name: '数据源1',
    thumbnail: null,
    reason: '',
    factors: [],
    importance_score: null,
    final_score: null,
    score_signals: null,
    top_category: null,
    ...overrides,
  }
}

const daysAgo = (n: number) => new Date(Date.now() - n * 864e5).toISOString()
const hoursAgo = (n: number) => new Date(Date.now() - n * 36e5).toISOString()

describe('NewsListRow', () => {
  it('缺分与零分分开，并标明资产内混合方向', () => {
    const { rerender } = render(<NewsListRow item={makeItem({ direction: null, direction_state: 'mixed', direction_asset_scope: 'cgb', score_status: 'outdated' })} variant="recommend" onClick={vi.fn()} />)
    expect(screen.getByText('评分待更新')).toBeInTheDocument()
    expect(screen.getByText('期限方向不同')).toBeInTheDocument()
    expect(screen.queryByText('中性')).not.toBeInTheDocument()
    rerender(<NewsListRow item={makeItem({ final_score: 0, score_status: 'completed' })} variant="recommend" onClick={vi.fn()} />)
    expect(screen.getByLabelText('时间衰减后重要性 0 分')).toBeInTheDocument()
  })

  it('渲染标题并按方向展示利多/利空/中性标签', () => {
    const { rerender } = render(<NewsListRow item={makeItem({ title: '央行降准', direction: 'positive' })} onClick={vi.fn()} />)
    expect(screen.getByText('央行降准')).toBeInTheDocument()
    expect(screen.getByText('利多')).toBeInTheDocument()

    rerender(<NewsListRow item={makeItem({ direction: 'negative' })} onClick={vi.fn()} />)
    expect(screen.getByText('利空')).toBeInTheDocument()

    rerender(<NewsListRow item={makeItem({ direction: 'neutral' })} onClick={vi.fn()} />)
    expect(screen.getByText('中性')).toBeInTheDocument()
  })

  it('无方向时不渲染方向标签', () => {
    render(<NewsListRow item={makeItem({ direction: null })} onClick={vi.fn()} />)
    expect(screen.queryByText(/利多|利空|中性/)).not.toBeInTheDocument()
  })

  it('相对时间格式: 天/小时/刚刚', () => {
    const { rerender } = render(<NewsListRow item={makeItem({ pub_time: daysAgo(2) })} onClick={vi.fn()} />)
    expect(screen.getByText('2天前')).toBeInTheDocument()

    rerender(<NewsListRow item={makeItem({ pub_time: hoursAgo(2) })} onClick={vi.fn()} />)
    expect(screen.getByText('2小时前')).toBeInTheDocument()

    rerender(<NewsListRow item={makeItem({ pub_time: new Date(Date.now() - 6e5).toISOString() })} onClick={vi.fn()} />)
    expect(screen.getByText('刚刚')).toBeInTheDocument()
  })

  it('因子 chips 最多展示两个，超出显示 +N', () => {
    const factors = [
      { id: 1, name: '央行货币政策' },
      { id: 2, name: '资金面' },
      { id: 3, name: '通胀' },
      { id: 4, name: '汇率' },
    ]
    render(<NewsListRow item={makeItem({ factors })} onClick={vi.fn()} />)
    expect(screen.getByText('央行货币政策')).toBeInTheDocument()
    expect(screen.getByText('资金面')).toBeInTheDocument()
    expect(screen.queryByText('通胀')).not.toBeInTheDocument()
    expect(screen.getByText('+2')).toBeInTheDocument()
  })

  it('有缩略图时渲染图片，无图时不渲染', () => {
    const { container, rerender } = render(<NewsListRow item={makeItem({ thumbnail: 'http://img.local/1.png' })} onClick={vi.fn()} />)
    expect(container.querySelector('img.news-row-thumb')).toHaveAttribute('src', 'http://img.local/1.png')

    rerender(<NewsListRow item={makeItem({ thumbnail: null })} onClick={vi.fn()} />)
    expect(container.querySelector('img.news-row-thumb')).toBeNull()
  })

  it('recommend 变体展示 reason 摘要与取整后的分值，latest 变体不展示', () => {
    const item = makeItem({ reason: '降准释放长期流动性，利多利率债', final_score: 87.4 })
    const { rerender } = render(<NewsListRow item={item} variant="recommend" onClick={vi.fn()} />)
    expect(screen.getByText('降准释放长期流动性，利多利率债')).toBeInTheDocument()
    expect(screen.getByText('87')).toBeInTheDocument()

    rerender(<NewsListRow item={item} variant="latest" onClick={vi.fn()} />)
    expect(screen.queryByText('降准释放长期流动性，利多利率债')).not.toBeInTheDocument()
    expect(screen.queryByText('87')).not.toBeInTheDocument()
  })

  it('calendar 变体展示静态重要性、理由、期限和绝对 HH:mm，不使用衰减分', () => {
    const item = {
      ...makeItem({
        pub_time: '2026-01-04 09:05:59',
        reason: '资金面转松，短端收益率下行',
        importance_score: 81.6,
        final_score: 12.3,
        source_name: '数据源1',
        factors: [
          { id: 1, name: '资金面' },
          { id: 2, name: '货币政策' },
          { id: 3, name: '利率债' },
        ],
      }),
      horizon: '中期',
    }
    render(<NewsListRow item={item} variant="calendar" onClick={vi.fn()} />)

    expect(screen.getByText('82')).toBeInTheDocument()
    expect(screen.queryByText('12')).not.toBeInTheDocument()
    expect(screen.getByText('09:05')).toBeInTheDocument()
    expect(screen.queryByText(/天前|月前/)).not.toBeInTheDocument()
    expect(screen.getByText('资金面转松，短端收益率下行')).toBeInTheDocument()
    expect(screen.getByText('中期')).toBeInTheDocument()
    expect(screen.getByText('利率债')).toBeInTheDocument()
  })

  it('calendar 变体缺分显示暂未评分，不改用 0 或 final_score', () => {
    render(
      <NewsListRow
        item={makeItem({ importance_score: null, final_score: 66 })}
        variant="calendar"
        onClick={vi.fn()}
      />,
    )
    expect(screen.getByText('暂未评分')).toBeInTheDocument()
    expect(screen.queryByText('66')).not.toBeInTheDocument()
    expect(screen.queryByText('0')).not.toBeInTheDocument()
  })

  it('点击行或按 Enter 触发 onClick', async () => {
    const onClick = vi.fn()
    render(<NewsListRow item={makeItem({ id: 9, title: '可点标题' })} onClick={onClick} />)
    const row = screen.getByText('可点标题').closest('article')!
    await userEvent.click(row)
    expect(onClick).toHaveBeenCalledTimes(1)

    row.focus()
    await userEvent.keyboard('{Enter}')
    expect(onClick).toHaveBeenCalledTimes(2)
  })
})
