import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { MonitorDashboardPanel } from './MonitorDashboardPanel'
import { useAuth } from '@/contexts/AuthContext'

vi.mock('@/contexts/AuthContext', () => ({ useAuth: vi.fn() }))
vi.mock('./components/SystemOverviewPanel', () => ({ SystemOverviewPanel: () => <div>系统概览内容</div> }))
vi.mock('./components/UserUsagePanel', () => ({ UserUsagePanel: () => <div>用户与使用内容</div> }))
vi.mock('@/features/market/components/ForecastDiagnosis', () => ({ default: () => <div>预测诊断内容</div> }))

describe('MonitorDashboardPanel access', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders only admin tabs for admins', () => {
    vi.mocked(useAuth).mockReturnValue({ isAdmin: true } as ReturnType<typeof useAuth>)

    render(<MonitorDashboardPanel open onClose={vi.fn()} />)

    expect(screen.getByRole('dialog', { name: '监控看板' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '系统概览' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '用户与使用' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '预测诊断' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '我的使用' })).not.toBeInTheDocument()
  })

  it('renders nothing for non-admins even if force-opened', () => {
    vi.mocked(useAuth).mockReturnValue({ isAdmin: false } as ReturnType<typeof useAuth>)

    const { container } = render(<MonitorDashboardPanel open onClose={vi.fn()} />)

    expect(container).toBeEmptyDOMElement()
    expect(screen.queryByRole('dialog', { name: '监控看板' })).not.toBeInTheDocument()
  })
})
