import { type MouseEvent, useEffect, useState } from 'react'
import { addWatchlistItem, getWatchlistItems, type WatchlistObjectType } from '@/api/watchlist'

type Props = {
  objectType: WatchlistObjectType
  objectId: string
  title: string
  sourceUrl?: string
  className?: string
}

export function WatchlistAction({ objectType, objectId, title, sourceUrl, className = '' }: Props) {
  const [state, setState] = useState<'loading' | 'idle' | 'saved' | 'failed'>('loading')

  useEffect(() => {
    let active = true
    const refresh = async () => {
      try {
        const { items } = await getWatchlistItems()
        if (active) setState(items.some((item) => item.object_type === objectType && item.object_id === objectId) ? 'saved' : 'idle')
      } catch { if (active) setState('failed') }
    }
    void refresh()
    window.addEventListener('bondsense-watchlist-changed', refresh)
    return () => { active = false; window.removeEventListener('bondsense-watchlist-changed', refresh) }
  }, [objectId, objectType])

  const follow = async (event: MouseEvent<HTMLButtonElement>) => {
    event.preventDefault()
    event.stopPropagation()
    try {
      await addWatchlistItem({ object_type: objectType, object_id: objectId, title, source_url: sourceUrl })
      setState('saved')
      window.dispatchEvent(new Event('bondsense-watchlist-changed'))
    } catch { setState('failed') }
  }

  if (state === 'saved') return <span className={`rounded border border-down/40 bg-down/10 px-2 py-0.5 text-xs font-medium text-down ${className}`}>已关注</span>
  return <button type="button" onClick={follow} className={`rounded border border-line-strong bg-surface px-2 py-0.5 text-xs font-medium text-ink-2 hover:bg-hover hover:text-ink transition-colors ${className}`}>{state === 'failed' ? '重试关注' : '+ 关注'}</button>
}
