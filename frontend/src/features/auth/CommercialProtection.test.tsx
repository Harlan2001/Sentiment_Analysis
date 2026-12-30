import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { server } from '@/test/server'
import { renderWithProviders } from '@/test/render'
import { API_PREFIX } from '@/api/client'
import LoginModal from './LoginModal'
import AgreementReacceptModal from './AgreementReacceptModal'
import ComplianceWatermark from '@/components/ComplianceWatermark'
import ComplianceDisclaimer from '@/components/ComplianceDisclaimer'

describe('CommercialProtection', () => {
  it('blocks login until the agreement checkbox is checked and opens full legal dialog', async () => {
    const user = userEvent.setup()
    let capturedBody: Record<string, unknown> | null = null
    server.use(
      http.post(`${API_PREFIX}/auth/login/phone`, async ({ request }) => {
        capturedBody = (await request.json()) as Record<string, unknown>
        return HttpResponse.json({
          success: true,
          token: 'tok-1',
          username: '13800138000',
          display_name: '测试员',
          is_admin: false,
          role: 'user',
          accepted_agreement_version: 'v1.0',
        })
      }),
    )

    const onClose = vi.fn()
    renderWithProviders(<LoginModal isOpen onClose={onClose} />)

    const checkbox = screen.getByRole('checkbox') as HTMLInputElement
    expect(checkbox.checked).toBe(false)

    await user.type(screen.getByPlaceholderText('请输入手机号'), '13800138000')
    await user.click(screen.getByRole('button', { name: /^登\s*录$/ }))

    expect(screen.getByText(/请先阅读并勾选同意/)).toBeTruthy()
    expect(capturedBody).toBeNull()

    // 点击协议链接打开原生 <dialog> 全文
    await user.click(screen.getByRole('button', { name: '《隐私保护政策》' }))
    expect(screen.getByText('《BondSense 隐私保护政策》')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: '我已阅读' }))

    // 勾选同意后成功提交并携带协议版本号
    await user.click(checkbox)
    await user.click(screen.getByRole('button', { name: /^登\s*录$/ }))

    await waitFor(() => expect(onClose).toHaveBeenCalled())
    expect(capturedBody).toEqual({
      phone: '13800138000',
      accepted_agreement_version: 'v1.0',
    })
  })

  it('prompts authenticated users to re-accept updated agreement version', async () => {
    const user = userEvent.setup()
    window.localStorage.setItem('auth_token', JSON.stringify('jwt-token'))
    let acceptedPayload: Record<string, unknown> | null = null

    server.use(
      http.get(`${API_PREFIX}/auth/status`, () =>
        HttpResponse.json({
          auth_enabled: true,
          authenticated: true,
          username: '13800138000',
          display_name: '耀辉',
          is_admin: false,
          role: 'user',
          user_id: '7',
          latest_agreement_version: 'v2.0',
          accepted_agreement_version: 'v1.0',
          agreement_required: true,
          watermark_enabled: true,
          require_login_all: false,
        }),
      ),
      http.post(`${API_PREFIX}/auth/agreement/accept`, async ({ request }) => {
        acceptedPayload = (await request.json()) as Record<string, unknown>
        return HttpResponse.json({
          success: true,
          accepted_agreement_version: 'v2.0',
          agreement_required: false,
        })
      }),
    )

    renderWithProviders(
      <>
        <AgreementReacceptModal />
        <ComplianceWatermark />
      </>,
    )

    expect(await screen.findByText(/合规协议更新确认（v2.0）/)).toBeTruthy()
    // 登录后动态水印渲染且仅展示手机号后四位
    const watermark = screen.getByTestId('compliance-watermark')
    const decoded = decodeURIComponent(watermark.style.backgroundImage)
    expect(decoded).toContain('耀辉 8000')
    expect(decoded).not.toContain('1380013')

    // The native dialog opens in an effect; wait for its controls to become accessible.
    const confirmBtn = await screen.findByRole('button', { name: '同意并继续使用' }) as HTMLButtonElement
    expect(confirmBtn.disabled).toBe(true)

    await user.click(screen.getByRole('checkbox'))
    expect(confirmBtn.disabled).toBe(false)
    await user.click(confirmBtn)

    await waitFor(() => expect(acceptedPayload).toEqual({ agreement_version: 'v2.0' }))
    window.localStorage.removeItem('auth_token')
  })

  it('hides watermark when auth is disabled and renders disclaimer modal trigger', async () => {
    const user = userEvent.setup()
    renderWithProviders(
      <>
        <ComplianceWatermark />
        <ComplianceDisclaimer compact />
      </>,
    )

    await waitFor(() => expect(screen.queryByTestId('compliance-watermark')).toBeNull())
    expect(screen.getByText(/不构成任何投资建议/)).toBeTruthy()

    await user.click(screen.getByRole('button', { name: '查看完整免责声明' }))
    expect(screen.getByText('《AI 投研信息服务与风险免责声明》')).toBeTruthy()
  })
})
