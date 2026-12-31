import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { http, HttpResponse } from 'msw'
import { WatchlistAction } from './WatchlistAction'
import { server } from '@/test/server'

const WATCH = '/sapi/watchlist'

afterEach(() => {
  vi.restoreAllMocks()
})

function stubWatchlist(items: unknown[]) {
  server.use(http.get(WATCH, () => HttpResponse.json({ data: { items } })))
}

describe('WatchlistAction', () => {
  it('未关注时显示 + 关注, 点击后调 API 变为已关注, 再点击可取消关注恢复 + 关注', async () => {
    const user = userEvent.setup()
    const items: Array<{ id: string; object_type: string; object_id: string; title: string }> = []
    server.use(
      http.get(WATCH, () => HttpResponse.json({ data: { items } })),
      http.post(WATCH, async (info) => {
        const body = (await info.request.json()) as {
          object_type: string
          object_id: string
          title: string
        }
        const created = { id: 'w1', ...body }
        items.push(created)
        return HttpResponse.json({ data: created })
      }),
      http.delete(`${WATCH}/:itemId`, ({ params }) => {
        const idx = items.findIndex((item) => item.id === params.itemId)
        if (idx >= 0) items.splice(idx, 1)
        return HttpResponse.json({ data: { deleted: true } })
      }),
    )
    render(<WatchlistAction objectType="news" objectId="1" title="某新闻" />)

    const followBtn = await screen.findByRole('button', { name: '+ 关注' })
    await user.click(followBtn)
    const savedBtn = await screen.findByRole('button', { name: '已关注' })
    expect(savedBtn).toHaveAttribute('aria-pressed', 'true')

    // 移开再悬浮时，清晰提示「取消关注」
    await user.unhover(savedBtn)
    await user.hover(savedBtn)
    expect(screen.getByRole('button', { name: '取消关注' })).toBeInTheDocument()

    await user.click(savedBtn)
    expect(await screen.findByRole('button', { name: '+ 关注' })).toHaveAttribute('aria-pressed', 'false')
    expect(items).toHaveLength(0)
  })

  it('已在自选列表时直接显示可点击的已关注按钮并支持取消', async () => {
    const user = userEvent.setup()
    const items = [{ id: 'w-exist', object_type: 'news', object_id: '1', title: '新闻' }]
    server.use(
      http.get(WATCH, () => HttpResponse.json({ data: { items } })),
      http.delete(`${WATCH}/w-exist`, () => {
        items.length = 0
        return HttpResponse.json({ data: { deleted: true } })
      }),
    )
    render(<WatchlistAction objectType="news" objectId="1" title="新闻" />)

    const savedBtn = await screen.findByRole('button', { name: '已关注' })
    await user.click(savedBtn)
    expect(await screen.findByRole('button', { name: '+ 关注' })).toBeInTheDocument()
  })

  it('取消关注失败时提示重试取消并保持已关注状态', async () => {
    const user = userEvent.setup()
    stubWatchlist([{ id: 'w-fail', object_type: 'news', object_id: '3', title: '新闻三' }])
    server.use(http.delete(`${WATCH}/w-fail`, () => HttpResponse.json({ detail: 'err' }, { status: 500 })))
    render(<WatchlistAction objectType="news" objectId="3" title="新闻三" />)

    const savedBtn = await screen.findByRole('button', { name: '已关注' })
    await user.click(savedBtn)
    expect(await screen.findByRole('button', { name: '重试取消' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('加载失败时显示可重试', async () => {
    server.use(http.get(WATCH, () => HttpResponse.json(null, { status: 500 })))
    render(<WatchlistAction objectType="factor" objectId="F1" title="利率" />)
    expect(await screen.findByText('重试关注')).toBeInTheDocument()
  })

  it('关注失败后变为重试关注', async () => {
    stubWatchlist([])
    server.use(http.post(WATCH, () => HttpResponse.json({ detail: 'err' }, { status: 400 })))
    render(<WatchlistAction objectType="news" objectId="2" title="新闻二" />)

    const btn = await screen.findByRole('button', { name: '+ 关注' })
    await userEvent.click(btn)
    expect(await screen.findByText('重试关注')).toBeInTheDocument()
  })
})
