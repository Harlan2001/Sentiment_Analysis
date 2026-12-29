import { describe, expect, it, vi } from 'vitest'
import { http, HttpResponse } from 'msw'
import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import NewsDetailPanel from './NewsDetailPanel'
import { API_PREFIX as api } from '@/api/client'
import { server } from '@/test/server'
import { renderWithProviders } from '@/test/render'

describe('NewsDetailPanel fixed three-column layout', () => {
  it('renders fixed left/center/right columns simultaneously with indented paragraphs, inline asset detail, and no draggable/toggle toolbar clutter', async () => {
    const user = userEvent.setup()
    const onClose = vi.fn()
    const onNewsClick = vi.fn()

    server.use(
      http.get(`${api}/watchlist`, () => HttpResponse.json({ data: [] })),
      http.get(`${api}/news/42`, () =>
        HttpResponse.json({
          data: {
            id: 42,
            title: '央行开展大规模逆回购操作呵护跨年流动性',
            source: '央行官网',
            publish_time: '2026-12-28T09:00:00Z',
            direction: 'positive',
            horizon: '短期',
            reason: '流动性投放超预期，短端利率下行空间打开。',
            content_blocks: [
              {
                id: 1,
                block_order: 1,
                block_type: 'text',
                content: '　　央行公告称今日开展大额逆回购操作。\n第二段市场资金利率明显回落。',
              },
            ],
            factors: [
              { code: 'FCT_LIQ', name: '资金面宽松', category: 'LIQUIDITY', direction: 'positive', driver: '公开市场净投放增加银行间流动性' },
              { code: 'FCT_POL', name: '货币政策宽松', category: 'POLICY', direction: 'positive', driver: '央行呵护跨年资金面信号明确' },
              { code: 'FCT_SEN', name: '债市情绪改善', category: 'SENTIMENT', direction: 'positive', driver: '机构配置意愿回升' },
              { code: 'FCT_SUP', name: '供给压力缓解', category: 'SUPPLY', direction: 'positive', driver: '年末利率债发行节奏放缓' },
            ],
            analysis_process: {
              version: 'v1',
              stages: [
                { key: 'event_extraction', output: { summary: '大额逆回购净投放' } },
                { key: 'decision', output: { dominant_logic: '短端资金利率回落带动债市走强' } },
              ],
            },
            asset_impacts: [
              { id: 1, asset_scope: 'cgb', instrument_id: 'CN_GB_10Y', target_metric: 'yield', analysis_state: 'impact_identified', market_effect: 'positive', reason: '流动性偏松利多国债' },
            ],
          },
        }),
      ),
      http.get(`${api}/news/42/yield`, () =>
        HttpResponse.json({
          data: {
            period: '10年',
            publish_date: '2026-12-28',
            data: [
              { date: '2026-12-25', value: '1.530' },
              { date: '2026-12-28', value: '1.510' },
            ],
          },
        }),
      ),
      http.get(`${api}/news/similar`, () =>
        HttpResponse.json({
          data: [
            {
              news_id: 99,
              title: '历史上跨年逆回购投放后的债市走势复盘',
              score: 0.86,
            },
          ],
        }),
      ),
    )

    renderWithProviders(
      <NewsDetailPanel newsId={42} onClose={onClose} onNewsClick={onNewsClick} closeLabel="返回资讯页" />,
    )

    // 三栏固定位置同时展露：左栏（结论/四资产/收益率）、中栏（标题+缩进正文）、右栏（因子/AI推导步骤/相似新闻）
    expect(await screen.findByText('央行开展大规模逆回购操作呵护跨年流动性')).toBeInTheDocument()
    expect(screen.getByText('流动性投放超预期，短端利率下行空间打开。')).toBeInTheDocument()
    expect(screen.getByText('公开市场净投放增加银行间流动性')).toBeInTheDocument()
    expect(screen.getByText('事件识别')).toBeInTheDocument()
    expect(screen.getByText('方向与冲突汇总')).toBeInTheDocument()
    expect(await screen.findByRole('img', { name: '近2日收益率走势' })).toBeInTheDocument()
    expect(await screen.findByText('历史上跨年逆回购投放后的债市走势复盘')).toBeInTheDocument()

    // 点击 AI 推导某一步可在原地展开细节
    await user.click(screen.getByText('事件识别'))
    expect(screen.getByText('大额逆回购净投放')).toBeVisible()

    // 正文段落自动去前导全角空格并应用缩进类 news-prose-p
    const p1 = screen.getByText('央行公告称今日开展大额逆回购操作。')
    const p2 = screen.getByText('第二段市场资金利率明显回落。')
    expect(p1).toHaveClass('news-prose-p')
    expect(p2).toHaveClass('news-prose-p')

    // 无可移动/开关工具栏杂项
    expect(screen.queryByRole('toolbar', { name: '同屏模块开关' })).not.toBeInTheDocument()

    // 右栏因子超过 3 个时支持原地展开其余因子
    expect(screen.queryByText('供给压力缓解')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /展开其余 1 个因子/ }))
    expect(screen.getByText('供给压力缓解')).toBeInTheDocument()

    // 点击左栏四资产：原地展开详情，中栏正文保持可见
    await user.click(screen.getByRole('button', { name: '查看中国国债影响详情' }))
    expect(screen.getByText('流动性偏松利多国债')).toBeInTheDocument()
    expect(screen.getByText('央行公告称今日开展大额逆回购操作。')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '← 返回总览' }))
    expect(screen.queryByText('流动性偏松利多国债')).not.toBeInTheDocument()

    // 点击相似新闻跳转
    await user.click(screen.getByRole('button', { name: /历史上跨年逆回购投放后的债市走势复盘/ }))
    expect(onNewsClick).toHaveBeenCalledWith(99)
  })
})
