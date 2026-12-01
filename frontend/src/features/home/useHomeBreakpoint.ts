import { useEffect, useState } from 'react'
import type { HomeBreakpoint } from './homeLayout'

export function useHomeBreakpoint(): HomeBreakpoint {
  const [breakpoint, setBreakpoint] = useState<HomeBreakpoint>(() =>
    typeof window !== 'undefined' && window.innerWidth < 768 ? 'mobile' : 'desktop')
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const media = window.matchMedia('(max-width: 767px)')
    const update = () => setBreakpoint(media.matches ? 'mobile' : 'desktop')
    update()
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])
  return breakpoint
}
