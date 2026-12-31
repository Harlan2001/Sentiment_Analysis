import { authHandlers } from './auth'
import { http, HttpResponse } from 'msw'
import { API_PREFIX } from '@/api/client'

/** 全局基础 handlers：起服务/认证兜底；领域测试用 server.use 覆盖具体响应。 */
export const handlers = [
  ...authHandlers,
  http.get(`${API_PREFIX}/research/market-data/commentary`, () =>
    HttpResponse.json({ data: { state: 'not_generated', commentary: null } })
  ),
  http.get(`${API_PREFIX}/research/market-data/observations`, () =>
    HttpResponse.json({
      data: {
        state: 'not_found',
        message: '尚无固定验收快照',
        records: [],
        coverage: [],
        limitations: [],
        issues: [],
        validation_cutoff_at: null,
        observation_anchor_date: null,
      },
    })
  ),
]
