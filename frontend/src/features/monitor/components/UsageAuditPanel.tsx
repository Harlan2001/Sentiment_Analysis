import { useEffect, useState } from 'react'
import { API_PREFIX, request } from '@/api/client'

interface Entry {
  id: number
  model_name: string
  total_tokens: number
  success: boolean
  audit: {
    local_call_id?: string
    provider_request_id?: string
    usage_status?: string
    estimated_amount?: string | null
    billed_amount?: string | null
    price_snapshot?: { version: string; currency: string } | null
  }
}

export function UsageAuditPanel() {
  const [items, setItems] = useState<Entry[]>([])
  const [error, setError] = useState(false)
  useEffect(() => {
    let active = true
    void request<{ items: Entry[] }>(`${API_PREFIX}/dashboard/usage/audit?limit=20`)
      .then((value) => {
        if (active) setItems(value.items)
      })
      .catch(() => {
        if (active) setError(true)
      })
    return () => {
      active = false
    }
  }, [])
  return (
    <section aria-label="用量与费用追溯" className="rounded border border-line p-4">
      <h3>用量与费用追溯</h3>
      <p className="text-xs text-ink-2">
        Token 统计包含失败调用返回的用量。新记录不估算费用，历史估算仅供参考。
      </p>
      {error ? (
        <p role="alert">费用追溯暂不可用</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr>
                {['记录 / 模型', 'Token / 结果', '本地调用 / 供应商请求', '历史费用估算', '账单'].map((label) => (
                  <th key={label}>{label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id}>
                  <td>
                    {item.id} / {item.model_name}
                  </td>
                  <td>
                    {item.total_tokens} / {item.success ? '成功' : '失败'}
                    {item.audit.usage_status !== 'known' && '（用量完整性未知）'}
                  </td>
                  <td>
                    <div>{item.audit.local_call_id || '历史未记录'}</div>
                    <div>{item.audit.provider_request_id || '供应商未提供或历史未记录'}</div>
                  </td>
                  <td>
                    {item.audit.estimated_amount == null
                      ? '未估算'
                      : `${item.audit.estimated_amount} ${item.audit.price_snapshot?.currency || ''}`}
                    {item.audit.price_snapshot?.version && <div>{item.audit.price_snapshot.version}</div>}
                  </td>
                  <td>{item.audit.billed_amount == null ? '未核账' : item.audit.billed_amount}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
