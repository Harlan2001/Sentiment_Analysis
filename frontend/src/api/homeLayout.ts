import { API_PREFIX, request } from './client'
import type { HomeLayoutConfig } from '@/features/home/homeLayout'

export interface HomeLayoutResult {
  config: HomeLayoutConfig | null
  revision: number
  updated_at: string | null
}

export function getHomeLayout(): Promise<HomeLayoutResult> {
  return request<HomeLayoutResult>(`${API_PREFIX}/workbench/home/layout`)
}

export function putHomeLayout(expectedRevision: number, config: HomeLayoutConfig): Promise<HomeLayoutResult> {
  return request<HomeLayoutResult>(`${API_PREFIX}/workbench/home/layout`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_revision: expectedRevision, config }),
  })
}
