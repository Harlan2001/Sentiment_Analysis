import React, { useEffect, useMemo, useRef, useState } from 'react'
import { useAuth } from '@/contexts/AuthContext'
import { useChartTheme } from '@/contexts/AppearanceContext'
import '@/styles/compliance.css'

function formatPhoneLastFour(value: string): string {
  const trimmed = value.trim()
  if (/^1\d{10}$/.test(trimmed)) {
    return trimmed.slice(-4)
  }
  return trimmed
}

function escapeXml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;')
}

function buildWatermarkDataUri(label: string, primaryFill: string, subFill: string): string {
  const safe = escapeXml(label)
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="320" height="190" viewBox="0 0 320 190"><g transform="rotate(-22 160 95)"><text x="20" y="95" fill="${primaryFill}" font-family="system-ui,-apple-system,sans-serif" font-size="13" font-weight="500" letter-spacing="0.6">${safe}</text><text x="64" y="138" fill="${subFill}" font-family="system-ui,-apple-system,sans-serif" font-size="12">BondSense · 内部投研资料</text></g></svg>`
  return `url("data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}")`
}

/**
 * 登录后防截屏动态水印层：
 * - 仅在 AUTH_ENABLED=true、已认证且 WATERMARK_ENABLED=true 时生效；
 * - pointer-events: none 不影响任何图表、按钮、表单操作；
 * - 轻量 MutationObserver 监测节点或关键样式被手动删改时自动恢复。
 */
export const ComplianceWatermark: React.FC = () => {
  const { authEnabled, isAuthenticated, watermarkEnabled, username, displayName } = useAuth()
  const chartTheme = useChartTheme()
  const layerRef = useRef<HTMLDivElement>(null)
  const [reviveTick, setReviveTick] = useState(0)

  const identityText = useMemo(() => {
    const raw = displayName || username || ''
    if (!raw) return ''
    const userSuffix = username ? formatPhoneLastFour(username) : ''
    const display = formatPhoneLastFour(raw)
    const today = new Date().toISOString().slice(0, 10)
    if (userSuffix && userSuffix !== display) {
      return `${display} ${userSuffix} · ${today}`
    }
    return `${display} · ${today}`
  }, [displayName, username])

  const shouldRender = authEnabled && isAuthenticated && watermarkEnabled && Boolean(identityText)
  const backgroundImage = useMemo(
    () => (shouldRender ? buildWatermarkDataUri(identityText, chartTheme.watermarkPrimary, chartTheme.watermarkSecondary) : ''),
    [shouldRender, identityText, chartTheme.watermarkPrimary, chartTheme.watermarkSecondary],
  )

  useEffect(() => {
    if (!shouldRender || typeof MutationObserver === 'undefined') return
    const layer = layerRef.current
    const parent = layer?.parentElement
    if (!layer || !parent) return

    const observer = new MutationObserver((mutations) => {
      for (const mutation of mutations) {
        if (mutation.type === 'childList') {
          const removed = Array.from(mutation.removedNodes).includes(layer)
          if (removed) {
            setReviveTick((tick) => tick + 1)
            return
          }
        }
        if (mutation.type === 'attributes' && mutation.target === layer) {
          const el = layer
          if (
            el.style.display === 'none' ||
            el.style.visibility === 'hidden' ||
            el.style.opacity === '0' ||
            !el.style.backgroundImage
          ) {
            el.style.display = 'block'
            el.style.visibility = 'visible'
            el.style.opacity = '1'
            el.style.backgroundImage = backgroundImage
          }
        }
      }
    })

    observer.observe(parent, { childList: true })
    observer.observe(layer, { attributes: true, attributeFilter: ['style', 'class', 'hidden'] })
    return () => observer.disconnect()
  }, [shouldRender, backgroundImage, reviveTick])

  if (!shouldRender) return null

  return (
    <div
      key={reviveTick}
      ref={layerRef}
      className="compliance-watermark-layer"
      data-testid="compliance-watermark"
      aria-hidden="true"
      style={{ backgroundImage }}
    />
  )
}

export default ComplianceWatermark
