/**
 * 监控看板 — 主工作区全屏详情页（仅 is_admin=1 的管理员可见）
 * 一级导航：系统概览、用户与使用、预测诊断。
 * 二级导航由各 Tab 内部管理。
 */
import React, { useEffect, useState } from 'react'
import { useAuth } from '@/contexts/AuthContext'
import { SystemOverviewPanel } from './components/SystemOverviewPanel'
import { UserUsagePanel } from './components/UserUsagePanel'
import ForecastDiagnosis from '@/features/market/components/ForecastDiagnosis'
import './monitor.css'

type TopTab = 'system' | 'user' | 'forecast'

const TABS: { key: TopTab; label: string }[] = [
  { key: 'system', label: '系统概览' },
  { key: 'user', label: '用户与使用' },
  // 预测诊断属内部质量信息，仅放在管理员监控看板。
  { key: 'forecast', label: '预测诊断' },
]

export function MonitorDashboardPanel({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { isAdmin } = useAuth()
  const [tab, setTab] = useState<TopTab>('system')

  useEffect(() => {
    if (open) setTab('system')
  }, [open])

  useEffect(() => {
    if (!open) return
    const h = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', h)
    return () => document.removeEventListener('keydown', h)
  }, [open, onClose])

  if (!open || !isAdmin) return null

  return (
    <>
      <div className="monitor-overlay" onClick={onClose} aria-hidden="true" />
      <section className="monitor-drawer" role="dialog" aria-label="监控看板">
        <div className="monitor-drawer-head">
          <h2>监控看板</h2>
          <button className="monitor-drawer-close" onClick={onClose} aria-label="关闭">
            ✕
          </button>
        </div>

        <nav className="monitor-drawer-tabs">
          {TABS.map((t) => (
            <button
              key={t.key}
              className={tab === t.key ? 'active' : ''}
              onClick={() => setTab(t.key)}
            >
              {t.label}
            </button>
          ))}
        </nav>

        <div className="monitor-drawer-body">
          {tab === 'system' && <SystemOverviewPanel />}
          {tab === 'user' && <UserUsagePanel />}
          {tab === 'forecast' && (
            <div className="monitor-forecast-panel">
              <ForecastDiagnosis />
            </div>
          )}
        </div>
      </section>
    </>
  )
}

export default MonitorDashboardPanel
