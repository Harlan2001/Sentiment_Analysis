import { type MouseEvent, useEffect, useState } from 'react'
import {
  addWatchlistItem,
  getWatchlistItems,
  removeWatchlistItem,
  type WatchlistObjectType,
} from '@/api/watchlist'

type Props = {
  objectType: WatchlistObjectType
  objectId: string
  title: string
  sourceUrl?: string
  className?: string
}

type ActionState = 'loading' | 'idle' | 'saved' | 'failed' | 'unfollow-failed'

export function WatchlistAction({ objectType, objectId, title, sourceUrl, className = '' }: Props) {
  const [state, setState] = useState<ActionState>('loading')
  const [savedItemId, setSavedItemId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [hovered, setHovered] = useState(false)

  useEffect(() => {
    let active = true
    const refresh = async () => {
      try {
        const { items } = await getWatchlistItems()
        if (!active) return
        const matched = items.find((item) => item.object_type === objectType && item.object_id === objectId)
        if (matched) {
          setSavedItemId(matched.id ?? null)
          setState('saved')
        } else {
          setSavedItemId(null)
          setState('idle')
        }
      } catch {
        if (active) setState('failed')
      }
    }
    void refresh()
    window.addEventListener('bondsense-watchlist-changed', refresh)
    return () => {
      active = false
      window.removeEventListener('bondsense-watchlist-changed', refresh)
    }
  }, [objectId, objectType])

  const follow = async (event: MouseEvent<HTMLButtonElement>) => {
    event.preventDefault()
    event.stopPropagation()
    if (busy) return
    setBusy(true)
    try {
      const created = await addWatchlistItem({
        object_type: objectType,
        object_id: objectId,
        title,
        source_url: sourceUrl,
      })
      setSavedItemId(created?.id ?? null)
      setState('saved')
      window.dispatchEvent(new Event('bondsense-watchlist-changed'))
    } catch {
      setState('failed')
    } finally {
      setBusy(false)
    }
  }

  const unfollow = async (event: MouseEvent<HTMLButtonElement>) => {
    event.preventDefault()
    event.stopPropagation()
    if (busy) return
    setBusy(true)
    try {
      let targetId = savedItemId
      if (!targetId) {
        const { items } = await getWatchlistItems()
        targetId = items.find((item) => item.object_type === objectType && item.object_id === objectId)?.id ?? null
      }
      if (!targetId) {
        setState('unfollow-failed')
        return
      }
      await removeWatchlistItem(targetId)
      setSavedItemId(null)
      setHovered(false)
      setState('idle')
      window.dispatchEvent(new Event('bondsense-watchlist-changed'))
    } catch {
      setState('unfollow-failed')
    } finally {
      setBusy(false)
    }
  }

  if (state === 'saved' || state === 'unfollow-failed') {
    const showCancel = hovered || state === 'unfollow-failed'
    return (
      <button
        type="button"
        disabled={busy}
        aria-pressed="true"
        title="点击取消关注"
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
        onClick={unfollow}
        className={`rounded border px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer disabled:opacity-60 ${
          showCancel
            ? 'border-up/40 bg-up/10 text-up'
            : 'border-down/40 bg-down/10 text-down'
        } ${className}`}
      >
        {busy ? '处理中…' : state === 'unfollow-failed' ? '重试取消' : hovered ? '取消关注' : '已关注'}
      </button>
    )
  }

  return (
    <button
      type="button"
      disabled={busy}
      aria-pressed="false"
      onClick={follow}
      className={`rounded border border-line-strong bg-surface px-2.5 py-1 text-xs font-medium text-ink-2 hover:bg-hover hover:text-ink transition-colors disabled:opacity-60 ${className}`}
    >
      {busy ? '处理中…' : state === 'failed' ? '重试关注' : '+ 关注'}
    </button>
  )
}
