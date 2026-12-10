import type { ReactNode } from 'react'
import { useAuth } from '@/contexts/AuthContext'

function openLogin() {
  window.dispatchEvent(new Event('bondsense-open-login'))
}

export function LoginRequiredPage({ children }: { children: ReactNode }) {
  const { authEnabled, isAuthenticated, isLoading, requireLoginAll } = useAuth()

  if (isLoading || !authEnabled || isAuthenticated) return <>{children}</>

  return (
    <section className="login-required-page" aria-labelledby="login-required-title">
      <div className="login-required-card">
        <span className="login-required-mark" aria-hidden="true">B</span>
        <p className="login-required-kicker">{requireLoginAll ? '授权访问' : '个人工作台'}</p>
        <h1 id="login-required-title">{requireLoginAll ? '请登录后访问 BondSense' : '登录后使用此功能'}</h1>
        <p>
          {requireLoginAll
            ? '当前环境已开启全站授权访问边界，请使用机构授权账号登录并确认合规协议后继续。'
            : '项目、个人关注、持仓、Skills 和连接器仅对登录用户开放。'}
        </p>
        <button type="button" onClick={openLogin}>去登录</button>
        <small>
          {requireLoginAll
            ? '仅供机构/专业授权用户使用 · 如需开通账号请联系管理员。'
            : '市场、因子、收益、预测和临时会话可直接浏览。'}
        </small>
      </div>
    </section>
  )
}
