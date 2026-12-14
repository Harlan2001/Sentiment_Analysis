import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { WorkbenchShell } from './WorkbenchShell'
import { renderWithProviders } from '@/test/render'
import { useAuth } from '@/contexts/AuthContext'

vi.mock('@/api/chat', () => ({
  getConversations: vi.fn(),
  getSidebar: vi.fn().mockResolvedValue({ projects: [], recent_conversations: [] }),
}))

vi.mock('@/api/projects', () => ({
  deleteConversation: vi.fn(),
  deleteProject: vi.fn(),
  getProjectConversations: vi.fn(),
}))

vi.mock('@/contexts/AuthContext', () => ({
  useAuth: vi.fn(),
}))

const adminAuth = {
  isAuthenticated: true,
  isLoading: false,
  username: 'tester',
  userId: '1',
  displayName: '测试员',
  token: null,
  role: 'admin',
  isAdmin: true,
  authEnabled: false,
  latestAgreementVersion: '2026-12-01',
  acceptedAgreementVersion: '2026-12-01',
  agreementRequired: false,
  watermarkEnabled: false,
  requireLoginAll: false,
  logout: vi.fn(),
  login: vi.fn(),
  loginByPhone: vi.fn(),
  acceptAgreement: vi.fn(),
}

beforeEach(() => {
  vi.mocked(useAuth).mockReturnValue(adminAuth)
})

describe('WorkbenchShell monitor entry', () => {
  it('shows the monitor entry only for admins', async () => {
    const { unmount } = renderWithProviders(<WorkbenchShell />, { route: '/factors', withAuth: false })
    await waitFor(() => expect(document.querySelector('.account-button')).toBeInTheDocument())

    fireEvent.click(screen.getByRole('button', { name: /账户与设置/ }))
    expect(screen.getByRole('button', { name: /监控看板/ })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /我的使用/ })).not.toBeInTheDocument()
    unmount()

    vi.mocked(useAuth).mockReturnValue({ ...adminAuth, isAdmin: false, role: 'member' })
    renderWithProviders(<WorkbenchShell />, { route: '/factors', withAuth: false })
    await waitFor(() => expect(document.querySelector('.account-button')).toBeInTheDocument())

    fireEvent.click(screen.getByRole('button', { name: /账户与设置/ }))
    expect(screen.queryByRole('button', { name: /监控看板|我的使用/ })).not.toBeInTheDocument()
  })
})

vi.mock('@/features/account/DeletedItemsPanel', () => ({ DeletedItemsPanel: () => null }))
vi.mock('@/features/account/AccountInfoPanel', () => ({ AccountInfoPanel: () => null }))
vi.mock('@/features/account/UserManagementPanel', () => ({ UserManagementPanel: () => null }))
vi.mock('@/features/auth/LoginModal', () => ({ default: () => null }))
vi.mock('@/features/monitor/MonitorDashboardPanel', () => ({ default: () => null }))

describe('WorkbenchShell focus mode', () => {
  it('collapses the sidebar and home chat dock, then restores both', async () => {
    const { container } = renderWithProviders(<WorkbenchShell />, { route: '/factors', withAuth: false })

    await waitFor(() => expect(container.querySelector('.sidebar')).toBeInTheDocument())
    const dock = container.querySelector<HTMLFormElement>('.home-agent-chat-dock')
    expect(dock).not.toBeNull()
    expect(dock).not.toHaveAttribute('inert')

    fireEvent.click(screen.getByRole('button', { name: '隐藏侧栏和底部对话框' }))

    expect(container.querySelector('.workbench-shell')).toHaveClass('focus-mode')
    expect(screen.getByRole('button', { name: '显示侧栏和底部对话框' })).toHaveAttribute('aria-pressed', 'true')
    expect(dock).toHaveAttribute('inert')
    expect(dock).toHaveAttribute('data-focus-hidden', 'true')

    fireEvent.click(screen.getByRole('button', { name: '显示侧栏和底部对话框' }))

    expect(container.querySelector('.workbench-shell')).not.toHaveClass('focus-mode')
    expect(screen.getByRole('button', { name: '隐藏侧栏和底部对话框' })).toHaveAttribute('aria-pressed', 'false')
    expect(dock).not.toHaveAttribute('inert')
    expect(dock).not.toHaveAttribute('data-focus-hidden')
  })
})
