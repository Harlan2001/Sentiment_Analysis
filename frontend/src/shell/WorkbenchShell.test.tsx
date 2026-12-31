import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Route, Routes } from 'react-router-dom'
import { WorkbenchShell, formatConversationTitle } from './WorkbenchShell'
import { renderWithProviders } from '@/test/render'
import { useAuth } from '@/contexts/AuthContext'
import { getConversations, getSidebar } from '@/api/chat'
import { deleteConversation, getProjectConversations } from '@/api/projects'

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
  vi.clearAllMocks()
  vi.mocked(useAuth).mockReturnValue(adminAuth)
  vi.mocked(getSidebar).mockResolvedValue({ projects: [], recent_conversations: [] })
  vi.mocked(deleteConversation).mockResolvedValue({ deleted: true })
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

describe('WorkbenchShell sidebar rail collapse', () => {
  it('collapses the sidebar leftward into compact 58px icon rail and expands it back', async () => {
    const { container } = renderWithProviders(<WorkbenchShell />, { route: '/factors', withAuth: false })

    await waitFor(() => expect(container.querySelector('.sidebar')).toBeInTheDocument())
    expect(container.querySelector('.workbench-shell')).not.toHaveClass('rail-mode')

    fireEvent.click(screen.getByRole('button', { name: '收起左侧导航栏' }))

    expect(container.querySelector('.workbench-shell')).toHaveClass('rail-mode')
    expect(screen.getByRole('button', { name: '展开左侧导航栏' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('link', { name: '多资产看板' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '展开左侧导航栏' }))

    expect(container.querySelector('.workbench-shell')).not.toHaveClass('rail-mode')
    expect(screen.getByRole('button', { name: '收起左侧导航栏' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('auto-collapses to icon rail on multi-asset terminal and allows manual expand', async () => {
    const { container } = renderWithProviders(<WorkbenchShell />, { route: '/info?asset=cgb&tenor=10Y', withAuth: false })

    await waitFor(() => expect(container.querySelector('.workbench-shell')).toHaveClass('rail-mode'))
    // 从 /info?asset=cgb 切向「市场资讯」时必须剥离 asset，避免被 /market 旧重定向弹回 /info
    const newsLink = within(screen.getByRole('navigation', { name: '主导航' })).getByRole('link', { name: '市场资讯' })
    expect(newsLink).toHaveAttribute('href', '/market')

    fireEvent.click(screen.getByRole('button', { name: '展开左侧导航栏' }))
    expect(container.querySelector('.workbench-shell')).not.toHaveClass('rail-mode')
  })
})

describe('WorkbenchShell consolidated menu and inline topbar tabs', () => {
  it('removes legacy two-row workspace-navigation, fake search, and notification button', async () => {
    const { container } = renderWithProviders(<WorkbenchShell />, { route: '/factors', withAuth: false })

    await waitFor(() => expect(container.querySelector('.sidebar')).toBeInTheDocument())
    expect(container.querySelector('.workspace-navigation')).not.toBeInTheDocument()
    expect(screen.queryByPlaceholderText(/搜索债券/)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '通知' })).not.toBeInTheDocument()

    const primaryNav = screen.getByRole('navigation', { name: '主导航' })
    for (const label of [
      '首页',
      '市场资讯',
      '多资产看板',
      '因子与预测',
      '组合管理',
      '事件与策略',
      'AI 对话',
      '工作流',
      '文件库',
      '自定义',
    ]) {
      expect(within(primaryNav).getByRole('link', { name: label })).toBeInTheDocument()
    }
    expect(within(primaryNav).getByRole('link', { name: '因子与预测' })).toHaveAttribute('aria-current', 'page')

    const topbarTabs = screen.getByRole('navigation', { name: '因子与预测切换' })
    expect(within(topbarTabs).getByRole('link', { name: '因子' })).toHaveAttribute('aria-current', 'page')
    expect(within(topbarTabs).getByRole('link', { name: '预测' })).toBeInTheDocument()
  })

  it('navigates across consolidated sections and custom settings with inline topbar tabs', async () => {
    renderWithProviders(<WorkbenchShell />, { route: '/home', withAuth: false })
    await waitFor(() => expect(screen.getByRole('navigation', { name: '主导航' })).toBeInTheDocument())
    expect(screen.queryByRole('navigation', { name: /切换$/ })).not.toBeInTheDocument()

    const primaryNav = screen.getByRole('navigation', { name: '主导航' })

    fireEvent.click(within(primaryNav).getByRole('link', { name: '市场资讯' }))
    expect(screen.queryByRole('navigation', { name: '市场资讯切换' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '市场表现' })).not.toBeInTheDocument()

    fireEvent.click(within(primaryNav).getByRole('link', { name: '组合管理' }))
    const portfolioTabs = screen.getByRole('navigation', { name: '组合管理切换' })
    expect(within(portfolioTabs).getByRole('link', { name: '关注列表' })).toHaveAttribute('aria-current', 'page')
    expect(within(portfolioTabs).getByRole('link', { name: '投资组合' })).toBeInTheDocument()

    fireEvent.click(within(primaryNav).getByRole('link', { name: '事件与策略' }))
    const strategyTabs = screen.getByRole('navigation', { name: '事件与策略切换' })
    expect(within(strategyTabs).getByRole('link', { name: '事件研究' })).toHaveAttribute('aria-current', 'page')
    expect(within(strategyTabs).getByRole('link', { name: '策略研究' })).toBeInTheDocument()
    expect(within(strategyTabs).getByRole('link', { name: '策略生成' })).toHaveAttribute('href', '/strategy')

    fireEvent.click(within(primaryNav).getByRole('link', { name: '自定义' }))
    const customTabs = screen.getByRole('navigation', { name: '自定义设置切换' })
    expect(within(customTabs).getByRole('link', { name: 'MCP 连接' })).toHaveAttribute('aria-current', 'page')
    expect(within(customTabs).getByRole('link', { name: 'Skills' })).toBeInTheDocument()
    expect(within(customTabs).getByRole('link', { name: '记忆' })).toBeInTheDocument()

    fireEvent.click(within(customTabs).getByRole('link', { name: 'Skills' }))
    expect(within(customTabs).getByRole('link', { name: 'Skills' })).toHaveAttribute('aria-current', 'page')
  })

  it('strips raw [研究上下文] system prefix from sidebar conversation titles', () => {
    expect(
      formatConversationTitle('[研究上下文 | 资产：中国国债 · 10Y | 日期：2026-12-20]\n请复盘今日 MLF 续作影响')
    ).toBe('请复盘今日 MLF 续作影响')
    expect(formatConversationTitle('[研究上下文 | 资产：信用债 · 10Y | 指标：信用利差')).toBe('信用债 · 10Y · 投研追问')
    expect(formatConversationTitle('近期央行公开市场操作解读')).toBe('近期央行公开市场操作解读')
    expect(formatConversationTitle('')).toBe('新建对话')
  })
})

describe('WorkbenchShell immediate conversation deletion refresh', () => {
  it('immediately removes deleted conversation from expanded "查看更多" list and redirects away from deleted active chat', async () => {
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const convA = {
      id: 'conv-a',
      owner_username: 'tester',
      title: '10Y 国债收益率复盘',
      project_id: null,
      status: 'active',
      created_at: '2026-12-28T09:00:00Z',
      updated_at: '2026-12-28T09:00:00Z',
      last_message_at: '2026-12-28T09:00:00Z',
    }
    const convB = {
      id: 'conv-b',
      owner_username: 'tester',
      title: '信用利差周度跟踪',
      project_id: null,
      status: 'active',
      created_at: '2026-12-27T09:00:00Z',
      updated_at: '2026-12-27T09:00:00Z',
      last_message_at: '2026-12-27T09:00:00Z',
    }
    vi.mocked(getSidebar)
      .mockResolvedValueOnce({ projects: [], recent_conversations: [convA] })
      .mockResolvedValue({ projects: [], recent_conversations: [convB] })
    vi.mocked(getConversations)
      .mockResolvedValueOnce({ items: [convA, convB] })
      .mockResolvedValue({ items: [convB] })

    renderWithProviders(
      <Routes>
        <Route path="/" element={<WorkbenchShell />}>
          <Route path="chat" element={<div data-testid="new-chat-view">NEW_CHAT</div>} />
          <Route path="chat/:id" element={<div data-testid="active-chat-view">ACTIVE_CHAT</div>} />
        </Route>
      </Routes>,
      { route: '/chat/conv-a', withAuth: false },
    )

    await waitFor(() => expect(screen.getByText('10Y 国债收益率复盘')).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: '查看更多' }))
    await waitFor(() => expect(screen.getByText('信用利差周度跟踪')).toBeInTheDocument())

    const deleteButtons = screen.getAllByRole('button', { name: '删除会话' })
    fireEvent.click(deleteButtons[0])

    await waitFor(() => expect(deleteConversation).toHaveBeenCalledWith('conv-a'))
    await waitFor(() => expect(screen.queryByText('10Y 国债收益率复盘')).not.toBeInTheDocument())
    expect(screen.getByText('信用利差周度跟踪')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('new-chat-view')).toBeInTheDocument())
    expect(getConversations).toHaveBeenCalledTimes(2)
    confirmSpy.mockRestore()
  })

  it('immediately removes deleted conversation from expanded project conversation list', async () => {
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const projConv = {
      id: 'proj-conv-1',
      owner_username: 'tester',
      title: '西南证券信用债跟踪',
      project_id: 'proj-1',
      status: 'active',
      created_at: '2026-12-28T09:00:00Z',
      updated_at: '2026-12-28T09:00:00Z',
      last_message_at: '2026-12-28T09:00:00Z',
    }
    const project = {
      id: 'proj-1',
      name: '西南证券信用债',
      description: '',
      role: 'owner' as const,
      created_at: '2026-12-20T09:00:00Z',
      updated_at: '2026-12-28T09:00:00Z',
      recent_conversations: [projConv],
    }
    vi.mocked(getSidebar)
      .mockResolvedValueOnce({ projects: [project], recent_conversations: [] })
      .mockResolvedValue({ projects: [{ ...project, recent_conversations: [] }], recent_conversations: [] })
    vi.mocked(getProjectConversations)
      .mockResolvedValueOnce({ items: [projConv] })
      .mockResolvedValue({ items: [] })

    renderWithProviders(<WorkbenchShell />, { route: '/factors', withAuth: false })

    await waitFor(() => expect(screen.getByRole('button', { name: '展开项目会话' })).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: '展开项目会话' }))
    await waitFor(() => expect(screen.getByText('西南证券信用债跟踪')).toBeInTheDocument())

    fireEvent.click(screen.getByRole('button', { name: '删除会话' }))

    await waitFor(() => expect(deleteConversation).toHaveBeenCalledWith('proj-conv-1'))
    await waitFor(() => expect(screen.queryByText('西南证券信用债跟踪')).not.toBeInTheDocument())
    expect(getProjectConversations).toHaveBeenCalledTimes(2)
    confirmSpy.mockRestore()
  })
})
