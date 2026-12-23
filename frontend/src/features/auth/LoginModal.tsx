import React, { useEffect, useState } from 'react'
import { useAuth } from '@/contexts/AuthContext'
import Modal from '@/components/ui/Modal'
import Button from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { AgreementViewerModal } from './AgreementViewerModal'
import type { LegalDocKey } from './legalDocuments'
import '@/styles/compliance.css'

type LoginMode = 'phone' | 'password'

interface LoginModalProps {
  isOpen: boolean
  onClose: () => void
  /** 登录成功回调（如刷新侧边栏） */
  onLoggedIn?: () => void
}

/**
 * 登录弹窗：替代原全屏登录页。
 * 未登录时左下角账户区点击打开，登录前需勾选同意三份合规协议。
 */
const LoginModal: React.FC<LoginModalProps> = ({ isOpen, onClose, onLoggedIn }) => {
  const { login, loginByPhone, latestAgreementVersion } = useAuth()
  const [mode, setMode] = useState<LoginMode>('phone')
  const [phone, setPhone] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [agreed, setAgreed] = useState(false)
  const [viewerDoc, setViewerDoc] = useState<LegalDocKey | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (isOpen) {
      setAgreed(false)
      setError('')
    }
  }, [isOpen])

  const resetForm = () => {
    setPhone('')
    setUsername('')
    setPassword('')
    setError('')
  }

  const handleSwitchMode = (newMode: LoginMode) => {
    setMode(newMode)
    resetForm()
  }

  const handleSuccess = () => {
    onLoggedIn?.()
    onClose()
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')

    if (!agreed) {
      setError('请先阅读并勾选同意《用户服务协议》《隐私保护政策》及《AI 投研免责声明》')
      return
    }

    if (mode === 'phone') {
      if (!phone.trim()) {
        setError('请输入手机号')
        return
      }
      if (!/^1[3-9]\d{9}$/.test(phone.trim())) {
        setError('请输入正确的手机号')
        return
      }

      setLoading(true)
      try {
        const result = await loginByPhone(phone.trim(), latestAgreementVersion)
        if (!result.success) {
          setError(result.message)
        } else {
          handleSuccess()
        }
      } catch {
        setError('登录失败，请重试')
      } finally {
        setLoading(false)
      }
    } else {
      if (!username.trim()) {
        setError('请输入用户名')
        return
      }
      if (!password) {
        setError('请输入密码')
        return
      }

      setLoading(true)
      try {
        const result = await login(username.trim(), password, latestAgreementVersion)
        if (!result.success) {
          setError(result.message)
        } else {
          handleSuccess()
        }
      } catch {
        setError('登录失败，请重试')
      } finally {
        setLoading(false)
      }
    }
  }

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="登录"
      size="sm"
      panelClassName="max-w-[430px] !bg-[#171e2d] !border-[#32415d] shadow-black/60 text-left"
      contentClassName="px-6 pb-6 pt-5 sm:px-7 sm:pb-7"
    >
      {/* 品牌行 */}
      <div className="flex items-center gap-3 mb-5">
        <span className="inline-flex items-center justify-center w-8 h-8 rounded-lg bg-gradient-to-br from-[#3b82f6] to-[#60a5fa] text-[15px] font-extrabold text-[#071326] shadow-[0_0_0_1px_rgba(96,165,250,.35),0_6px_20px_rgba(59,130,246,.32)]">
          B
        </span>
        <div>
          <div className="text-[15px] font-semibold tracking-tight text-[#f5f8ff]">债券市场智能分析</div>
          <div className="mt-0.5 text-xs text-[#94a6c2]">登录后即可使用个人工作台</div>
        </div>
      </div>

      {/* 模式切换 Tab */}
      <div className="grid grid-cols-2 mb-5 rounded-lg bg-[#131824] border border-[#28344c] p-1">
        <button
          type="button"
          onClick={() => handleSwitchMode('phone')}
          className={`min-h-9 px-2 py-2 text-sm font-medium rounded-md transition-all duration-200 ${
            mode === 'phone'
              ? 'bg-[#60a5fa] text-[#071326] font-semibold shadow-sm shadow-[#3b82f6]/25'
              : 'text-[#94a6c2] hover:bg-[#1f283b] hover:text-[#f5f8ff]'
          }`}
        >
          手机号登录
        </button>
        <button
          type="button"
          onClick={() => handleSwitchMode('password')}
          className={`min-h-9 px-2 py-2 text-sm font-medium rounded-md transition-all duration-200 ${
            mode === 'password'
              ? 'bg-[#60a5fa] text-[#071326] font-semibold shadow-sm shadow-[#3b82f6]/25'
              : 'text-[#94a6c2] hover:bg-[#1f283b] hover:text-[#f5f8ff]'
          }`}
        >
          账号密码登录
        </button>
      </div>

      <form onSubmit={handleSubmit} className="space-y-5">
        {mode === 'phone' ? (
          <Input
            label="手机号"
            type="tel"
            placeholder="请输入手机号"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            autoComplete="tel"
            autoFocus
            maxLength={11}
            className="!border-[#32415d] !bg-[#131824] py-2.5 placeholder:text-[#7888a3] focus:!border-[#60a5fa]"
            icon={
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M3 5a2 2 0 012-2h3.28a1 1 0 01.948.684l1.498 4.493a1 1 0 01-.502 1.21l-2.257 1.13a11.042 11.042 0 005.516 5.516l1.13-2.257a1 1 0 011.21-.502l4.493 1.498a1 1 0 01.684.949V19a2 2 0 01-2 2h-1C9.716 21 3 14.284 3 6V5z"
                />
              </svg>
            }
          />
        ) : (
          <>
            <Input
              label="用户名"
              type="text"
              placeholder="请输入用户名"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
              autoFocus
              className="!border-[#32415d] !bg-[#131824] py-2.5 placeholder:text-[#7888a3] focus:!border-[#60a5fa]"
              icon={
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"
                  />
                </svg>
              }
            />

            <Input
              label="密码"
              type="password"
              placeholder="请输入密码"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              className="!border-[#32415d] !bg-[#131824] py-2.5 placeholder:text-[#7888a3] focus:!border-[#60a5fa]"
              icon={
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"
                  />
                </svg>
              }
            />
          </>
        )}

        <label className="compliance-consent-row">
          <input
            type="checkbox"
            className="compliance-consent-checkbox"
            checked={agreed}
            onChange={(e) => {
              setAgreed(e.target.checked)
              if (e.target.checked) setError('')
            }}
          />
          <span>
            我已阅读并同意
            <button type="button" className="compliance-doc-link" onClick={() => setViewerDoc('service')}>
              《用户服务协议》
            </button>
            、
            <button type="button" className="compliance-doc-link" onClick={() => setViewerDoc('privacy')}>
              《隐私保护政策》
            </button>
            及
            <button type="button" className="compliance-doc-link" onClick={() => setViewerDoc('ai_disclaimer')}>
              《AI 投研免责声明》
            </button>
          </span>
        </label>

        {error && (
          <div className="flex items-center gap-2 p-3 rounded-lg bg-red-400/10 border border-red-400/30 text-red-400 text-sm">
            <svg className="w-4 h-4 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
              />
            </svg>
            <span>{error}</span>
          </div>
        )}

        <Button type="submit" loading={loading} className="w-full min-h-10 mt-1 rounded-lg shadow-none" size="md">
          登 录
        </Button>

        <p className="pt-0.5 text-center text-[#777] text-xs leading-5">
          仅供机构/专业授权用户使用 · 协议版本 {latestAgreementVersion}
        </p>
      </form>

      <AgreementViewerModal
        open={viewerDoc !== null}
        initialDoc={viewerDoc ?? 'service'}
        version={latestAgreementVersion}
        onClose={() => setViewerDoc(null)}
      />
    </Modal>
  )
}

export default LoginModal
