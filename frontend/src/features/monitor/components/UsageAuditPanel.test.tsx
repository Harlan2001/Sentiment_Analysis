import { expect, it } from 'vitest'
import { screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { renderWithProviders } from '@/test/render'
import { server } from '@/test/server'
import { UsageAuditPanel } from './UsageAuditPanel'

it('shows failed consumption and unknown billing without converting missing amounts to zero', async () => {
  server.use(
    http.get('/sapi/dashboard/usage/audit', () =>
      HttpResponse.json({
        data: {
          items: [
            {
              id: 1,
              model_name: 'development_test',
              total_tokens: 30,
              success: false,
              audit: {
                local_call_id: 'local-only',
                provider_request_id: null,
                usage_status: 'unknown',
                estimated_amount: null,
                billed_amount: null,
              },
            },
            {
              id: 2,
              model_name: 'historical',
              total_tokens: 120,
              success: true,
              audit: {
                usage_status: 'known',
                provider_request_id: 'test-request',
                estimated_amount: '0.003',
                price_snapshot: { version: 'test-v1', currency: 'CNY' },
                billed_amount: '0.003',
              },
            },
          ],
        },
      })
    )
  )
  renderWithProviders(<UsageAuditPanel />, { withAuth: false })
  expect(await screen.findByText(/30 \/ 失败/)).toBeInTheDocument()
  expect(screen.getByText(/供应商未提供/)).toBeInTheDocument()
  expect(screen.getByText('未估算')).toBeInTheDocument()
  expect(screen.getByText('0.003 CNY')).toBeInTheDocument()
  expect(screen.getByText('test-v1')).toBeInTheDocument()
  expect(screen.getByText('未核账')).toBeInTheDocument()
  expect(screen.queryByText('0 CNY')).not.toBeInTheDocument()
})
