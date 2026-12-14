import { http, HttpResponse } from 'msw'
import { API_PREFIX } from '@/api/client'

/** 认证相关全局拦截：免登录模式 + 登录成功（领域测试需覆盖时用 server.use）。 */
export const authHandlers = [
  http.get(`${API_PREFIX}/auth/status`, () =>
    HttpResponse.json({
      auth_enabled: false,
      user_id: 1,
      is_admin: true,
      role: 'admin',
      latest_agreement_version: 'v1.0',
      accepted_agreement_version: 'v1.0',
      agreement_required: false,
      watermark_enabled: true,
      require_login_all: false,
    }),
  ),
  http.post(`${API_PREFIX}/auth/login`, () =>
    HttpResponse.json({
      success: true,
      token: 'test-token',
      username: 'tester',
      display_name: '测试员',
      is_admin: true,
      role: 'admin',
      accepted_agreement_version: 'v1.0',
    }),
  ),
  http.post(`${API_PREFIX}/auth/login/phone`, () =>
    HttpResponse.json({
      success: true,
      token: 'test-token',
      username: '13800138000',
      display_name: '测试员',
      is_admin: false,
      role: 'user',
      accepted_agreement_version: 'v1.0',
    }),
  ),
  http.post(`${API_PREFIX}/auth/agreement/accept`, () =>
    HttpResponse.json({
      success: true,
      accepted_agreement_version: 'v1.0',
      agreement_required: false,
    }),
  ),
]