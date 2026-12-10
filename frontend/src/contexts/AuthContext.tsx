import React, { createContext, useContext, useState, useEffect, useCallback } from 'react'
import { storage } from '@/utils/helpers'
import { API_PREFIX, AUTH_INVALIDATED_EVENT } from '@/api/client'
import { useQueryClient } from '@tanstack/react-query'
import { DEFAULT_AGREEMENT_VERSION } from '@/features/auth/legalDocuments'

interface AuthState {
  isAuthenticated: boolean
  isLoading: boolean
  username: string | null
  userId: string | null
  displayName: string | null
  token: string | null
  authEnabled: boolean
  isAdmin: boolean
  role: string
  latestAgreementVersion: string
  acceptedAgreementVersion: string | null
  agreementRequired: boolean
  watermarkEnabled: boolean
  requireLoginAll: boolean
}

interface AuthContextType extends AuthState {
  login: (
    username: string,
    password: string,
    acceptedAgreementVersion?: string,
  ) => Promise<{ success: boolean; message: string }>
  loginByPhone: (
    phone: string,
    acceptedAgreementVersion?: string,
  ) => Promise<{ success: boolean; message: string }>
  acceptAgreement: () => Promise<{ success: boolean; message: string }>
  logout: () => void
}

const AuthContext = createContext<AuthContextType | null>(null)

const TOKEN_KEY = 'auth_token'
const USER_KEY = 'auth_user'

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient()
  const [state, setState] = useState<AuthState>({
    isAuthenticated: false,
    isLoading: true,
    username: null,
    userId: null,
    displayName: null,
    token: null,
    authEnabled: false,
    isAdmin: false,
    role: 'user',
    latestAgreementVersion: DEFAULT_AGREEMENT_VERSION,
    acceptedAgreementVersion: null,
    agreementRequired: false,
    watermarkEnabled: true,
    requireLoginAll: false,
  })

  // 应用启动时检查认证状态
  useEffect(() => {
    checkAuthStatus()
  }, [])

  const checkAuthStatus = async () => {
    const savedToken = storage.get<string>(TOKEN_KEY)

    try {
      const headers: Record<string, string> = {}
      if (savedToken) {
        headers['Authorization'] = `Bearer ${savedToken}`
      }

      const r = await fetch(`${API_PREFIX}/auth/status`, { headers })
      const data = await r.json()
      const latestVersion = data.latest_agreement_version || DEFAULT_AGREEMENT_VERSION
      const watermarkEnabled = data.watermark_enabled !== false
      const requireLoginAll = data.require_login_all === true

      if (!data.auth_enabled) {
        // 免登录模式 — is_admin 由后端返回（免登录模式默认 true）
        setState({
          isAuthenticated: true,
          isLoading: false,
          username: null,
          userId: data.user_id || null,
          displayName: null,
          token: null,
          authEnabled: false,
          isAdmin: data.is_admin === true,
          role: data.role || 'admin',
          latestAgreementVersion: latestVersion,
          acceptedAgreementVersion: data.accepted_agreement_version || latestVersion,
          agreementRequired: false,
          watermarkEnabled,
          requireLoginAll: false,
        })
      } else if (data.authenticated && savedToken) {
        // 已认证
        const savedUser = storage.get<{ username: string; userId?: string; displayName: string; isAdmin: boolean; role: string }>(
          USER_KEY
        )
        setState({
          isAuthenticated: true,
          isLoading: false,
          username: data.username || savedUser?.username || null,
          userId: data.user_id || savedUser?.userId || null,
          displayName: data.display_name || savedUser?.displayName || data.username || null,
          token: savedToken,
          authEnabled: true,
          // 服务端 /auth/status 每次读取 users.is_admin，是权限的唯一权威来源；
          // 不能回退到 localStorage 中可能已过期的管理员标记。
          isAdmin: data.is_admin === true,
          role: data.role || savedUser?.role || 'user',
          latestAgreementVersion: latestVersion,
          acceptedAgreementVersion: data.accepted_agreement_version ?? null,
          agreementRequired: data.agreement_required === true,
          watermarkEnabled,
          requireLoginAll,
        })
      } else {
        // 需要登录
        storage.remove(TOKEN_KEY)
        storage.remove(USER_KEY)
        setState({
          isAuthenticated: false,
          isLoading: false,
          username: null,
          userId: null,
          displayName: null,
          token: null,
          authEnabled: true,
          isAdmin: false,
          role: 'user',
          latestAgreementVersion: latestVersion,
          acceptedAgreementVersion: null,
          agreementRequired: false,
          watermarkEnabled,
          requireLoginAll,
        })
      }
    } catch {
      // API 不可用时的降级处理
      const savedToken = storage.get<string>(TOKEN_KEY)
      if (savedToken) {
        const savedUser = storage.get<{ username: string; userId?: string; displayName: string; isAdmin: boolean; role: string }>(
          USER_KEY
        )
        setState((prev) => ({
          ...prev,
          isAuthenticated: true,
          isLoading: false,
          username: savedUser?.username || null,
          userId: savedUser?.userId || null,
          displayName: savedUser?.displayName || null,
          token: savedToken,
          authEnabled: true,
          isAdmin: savedUser?.isAdmin || false,
          role: savedUser?.role || 'user',
        }))
      } else {
        setState((prev) => ({
          ...prev,
          isAuthenticated: false,
          isLoading: false,
          username: null,
          userId: null,
          displayName: null,
          token: null,
          authEnabled: false,
          isAdmin: false,
          role: 'user',
        }))
      }
    }
  }

  const login = useCallback(
    async (username: string, password: string, acceptedAgreementVersion?: string) => {
      try {
        const versionToSend = acceptedAgreementVersion ?? state.latestAgreementVersion
        const r = await fetch(`${API_PREFIX}/auth/login`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            username,
            password,
            accepted_agreement_version: versionToSend,
          }),
        })

        if (!r.ok) {
          const err = await r.json().catch(() => ({ detail: '登录失败' }))
          return { success: false, message: err.detail || '登录失败' }
        }

        const data = await r.json()

        if (data.success && data.token) {
          storage.set(TOKEN_KEY, data.token)
          storage.set(USER_KEY, {
            username: data.username,
            userId: data.user_id || null,
            displayName: data.display_name,
            isAdmin: data.is_admin || false,
            role: data.role || 'user',
          })
          setState((prev) => ({
            ...prev,
            isAuthenticated: true,
            isLoading: false,
            username: data.username,
            userId: data.user_id || null,
            displayName: data.display_name,
            token: data.token,
            authEnabled: true,
            isAdmin: data.is_admin || false,
            role: data.role || 'user',
            acceptedAgreementVersion: data.accepted_agreement_version || versionToSend,
            agreementRequired: false,
          }))
          return { success: true, message: '登录成功' }
        }

        return { success: false, message: data.message || '登录失败' }
      } catch {
        return { success: false, message: '网络错误，请检查连接' }
      }
    },
    [state.latestAgreementVersion],
  )

  const loginByPhone = useCallback(
    async (phone: string, acceptedAgreementVersion?: string) => {
      try {
        const versionToSend = acceptedAgreementVersion ?? state.latestAgreementVersion
        const r = await fetch(`${API_PREFIX}/auth/login/phone`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            phone,
            accepted_agreement_version: versionToSend,
          }),
        })

        if (!r.ok) {
          const err = await r.json().catch(() => ({ detail: '登录失败' }))
          return { success: false, message: err.detail || '登录失败' }
        }

        const data = await r.json()

        if (data.success && data.token) {
          storage.set(TOKEN_KEY, data.token)
          storage.set(USER_KEY, {
            username: data.username,
            userId: data.user_id || null,
            displayName: data.display_name,
            isAdmin: data.is_admin || false,
            role: data.role || 'user',
          })
          setState((prev) => ({
            ...prev,
            isAuthenticated: true,
            isLoading: false,
            username: data.username,
            userId: data.user_id || null,
            displayName: data.display_name,
            token: data.token,
            authEnabled: true,
            isAdmin: data.is_admin || false,
            role: data.role || 'user',
            acceptedAgreementVersion: data.accepted_agreement_version || versionToSend,
            agreementRequired: false,
          }))
          return { success: true, message: '登录成功' }
        }

        return { success: false, message: data.message || '登录失败' }
      } catch {
        return { success: false, message: '网络错误，请检查连接' }
      }
    },
    [state.latestAgreementVersion],
  )

  const acceptAgreement = useCallback(async () => {
    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' }
      const savedToken = state.token || storage.get<string>(TOKEN_KEY)
      if (savedToken) {
        headers['Authorization'] = `Bearer ${savedToken}`
      }
      const r = await fetch(`${API_PREFIX}/auth/agreement/accept`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ agreement_version: state.latestAgreementVersion }),
      })
      if (!r.ok) {
        const err = await r.json().catch(() => ({ detail: '协议确认失败' }))
        return { success: false, message: err.detail || '协议确认失败' }
      }
      const data = await r.json()
      setState((prev) => ({
        ...prev,
        acceptedAgreementVersion: data.accepted_agreement_version || prev.latestAgreementVersion,
        agreementRequired: false,
      }))
      return { success: true, message: '协议确认成功' }
    } catch {
      return { success: false, message: '网络错误，请稍后重试' }
    }
  }, [state.latestAgreementVersion, state.token])

  const logout = useCallback(() => {
    queryClient.clear()
    storage.remove(TOKEN_KEY)
    storage.remove(USER_KEY)
    setState((prev) => ({
      ...prev,
      isAuthenticated: false,
      username: null,
      userId: null,
      displayName: null,
      token: null,
      isAdmin: false,
      role: 'user',
      acceptedAgreementVersion: null,
      agreementRequired: false,
    }))
  }, [queryClient])

  useEffect(() => {
    const handleInvalidated = () => logout()
    window.addEventListener(AUTH_INVALIDATED_EVENT, handleInvalidated)
    return () => window.removeEventListener(AUTH_INVALIDATED_EVENT, handleInvalidated)
  }, [logout])

  return (
    <AuthContext.Provider value={{ ...state, login, loginByPhone, acceptAgreement, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used within AuthProvider')
  }
  return ctx
}

export default AuthContext
