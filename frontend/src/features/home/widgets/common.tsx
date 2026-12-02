import type { ReactNode } from 'react'
import { useAuth } from '@/contexts/AuthContext'

export function usePersonalQueryScope() {
  const auth = useAuth()
  const enabled = !auth.isLoading && auth.isAuthenticated
    && (!auth.authEnabled || Boolean(auth.username))
    && auth.role !== 'visitor' && auth.username !== 'anonymous'
  return {
    enabled,
    isLoading: auth.isLoading,
    key: auth.authEnabled ? auth.username ?? 'unidentified' : 'shared-admin',
  }
}

export function PersonalGate({ scope, children }: {
  scope: ReturnType<typeof usePersonalQueryScope>
  children: ReactNode
}) {
  if (scope.isLoading) return <WidgetLoading label="正在确认账号状态" />
  if (!scope.enabled) {
    return (
      <div className="home-widget-state">
        <strong>登录后查看个人研究内容</strong>
        <p>公共市场与新闻仍可浏览，个人数据不会以匿名空结果代替。</p>
        <button type="button" onClick={() => window.dispatchEvent(new Event('bondsense-open-login'))}>登录</button>
      </div>
    )
  }
  return children
}

export function WidgetLoading({ label = '正在读取数据' }: { label?: string }) {
  return <div className="home-widget-state" role="status"><span className="home-widget-spinner" aria-hidden="true" /><p>{label}</p></div>
}

export function WidgetError({ onRetry, label = '该卡片暂时无法加载' }: { onRetry: () => void; label?: string }) {
  return (
    <div className="home-widget-state home-widget-error" role="alert">
      <strong>{label}</strong>
      <p>其他卡片不受影响，可单独重试。</p>
      <button type="button" onClick={onRetry}>重新加载</button>
    </div>
  )
}

export function WidgetEmpty({ title, detail, action }: { title: string; detail: string; action?: ReactNode }) {
  return (
    <div className="home-widget-state">
      <strong>{title}</strong>
      <p>{detail}</p>
      {action}
    </div>
  )
}

export function formatHomeDateTime(value: string) {
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
  }).format(parsed)
}

export function internalTaskUrl(value: string | null) {
  return value && value.startsWith('/') && !value.startsWith('//') ? value : '/workflow'
}
