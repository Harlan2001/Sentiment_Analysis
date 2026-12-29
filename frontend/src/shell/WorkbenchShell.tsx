import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Conversation, Project, deleteConversation, deleteProject, getProjectConversations } from '@/api/projects'
import { getConversations, getSidebar } from '@/api/chat'
import { DeletedItemsPanel } from '@/features/account/DeletedItemsPanel'
import { AccountInfoPanel } from '@/features/account/AccountInfoPanel'
import { UserManagementPanel } from '@/features/account/UserManagementPanel'
import { useAuth } from '@/contexts/AuthContext'
import LoginModal from '@/features/auth/LoginModal'
import { AgreementReacceptModal } from '@/features/auth/AgreementReacceptModal'
import { LoginRequiredPage } from '@/features/auth/LoginRequiredPage'
import { ComplianceWatermark } from '@/components/ComplianceWatermark'
import {
  SIDEBAR_NAV_SECTIONS,
  isSidebarItemActive,
  isTopbarTabActive,
  routeTitle,
  shellTitle,
  topbarTabGroupForPath,
  type SidebarNavIconKey,
} from '@/config/routes'
import { HomeChatDock } from '@/features/market/components/HomeChatDock'
import { AppearanceMenu } from './AppearanceMenu'
import { WorkspaceFocusContext } from './WorkspaceFocusContext'
import { buildResearchUrl, contextFromParams } from '@/features/market/utils/researchContext'

// 懒加载监控看板：其依赖的 ECharts 体积较大，仅在打开时加载
const MonitorDashboardPanel = lazy(() => import('@/features/monitor/MonitorDashboardPanel'))

type SidebarProject = Project & { recent_conversations: Conversation[] }

const ROLE_LABELS: Record<string, string> = {
  admin: '管理员',
  member: '成员',
  manager: '经理',
  user: '普通用户',
}

/** 清理侧栏会话标题中遗留的 `[研究上下文 | 资产：...]` 系统提示词前缀，保留可读问题正文。 */
export function formatConversationTitle(raw?: string | null): string {
  const text = (raw ?? '').trim()
  if (!text) return '新建对话'
  if (!text.startsWith('[研究上下文')) return text
  const closeIdx = text.indexOf(']')
  if (closeIdx !== -1) {
    const rest = text.slice(closeIdx + 1).trim()
    if (rest) return rest
  }
  const assetMatch = text.match(/资产[：:]\s*([^|\]]+)/)
  if (assetMatch?.[1]?.trim()) {
    return `${assetMatch[1].trim()} · 投研追问`
  }
  return '多资产投研追问'
}

function FocusModeIcon({ showSidebar }: { showSidebar: boolean }) {
  return (
    <svg viewBox="0 0 10 14" fill="none" aria-hidden="true">
      <path
        d={showSidebar ? 'M3.5 3.5 7 7l-3.5 3.5' : 'M6.5 3.5 3 7l3.5 3.5'}
        stroke="currentColor"
        strokeWidth="1.45"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function SidebarNavIcon({ kind }: { kind: SidebarNavIconKey }) {
  switch (kind) {
    case 'home':
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path
            d="M3.5 9.2 10 3.8l6.5 5.4v6.6a1.2 1.2 0 0 1-1.2 1.2h-3.6v-4.2H8.3V17H4.7a1.2 1.2 0 0 1-1.2-1.2V9.2Z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
        </svg>
      )
    case 'news':
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <rect x="3" y="3.5" width="14" height="13" rx="2" stroke="currentColor" strokeWidth="1.5" />
          <path
            d="M6.2 7.5h7.6M6.2 10.5h7.6M6.2 13.5h4.8"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
        </svg>
      )
    case 'terminal':
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path d="M3 3.5v13h14" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
          <path
            d="m6 12.2 3.2-3.4 2.5 2.4L16 6.2"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      )
    case 'factors':
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path d="M5 15.5V9.5M10 15.5V4.5M15 15.5v-4" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
        </svg>
      )
    case 'portfolio':
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <rect x="3" y="5.5" width="14" height="10.5" rx="2" stroke="currentColor" strokeWidth="1.5" />
          <path
            d="M7 5.5V4.2a1.2 1.2 0 0 1 1.2-1.2h3.6A1.2 1.2 0 0 1 13 4.2v1.3M3 9.5h14"
            stroke="currentColor"
            strokeWidth="1.45"
          />
        </svg>
      )
    case 'strategy':
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <circle cx="10" cy="10" r="6.8" stroke="currentColor" strokeWidth="1.5" />
          <path
            d="M10 6.2V10l2.8 1.8"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      )
    case 'chat':
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path
            d="M4.2 14.2 3 17l3.2-.8h8.8a2 2 0 0 0 2-2V5.5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v6.7c0 .8.4 1.5 1.2 2Z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
        </svg>
      )
    case 'workflow':
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <rect x="3" y="3.5" width="6" height="5.5" rx="1.4" stroke="currentColor" strokeWidth="1.5" />
          <rect x="11" y="11" width="6" height="5.5" rx="1.4" stroke="currentColor" strokeWidth="1.5" />
          <path
            d="M9 6.2h3.2a1.8 1.8 0 0 1 1.8 1.8V11M6 9v3a1.8 1.8 0 0 0 1.8 1.8H11"
            stroke="currentColor"
            strokeWidth="1.45"
            strokeLinecap="round"
          />
        </svg>
      )
    case 'files':
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path
            d="M3 5.5a1.5 1.5 0 0 1 1.5-1.5h3.7l1.6 1.8h5.7A1.5 1.5 0 0 1 17 7.3v7.2a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 3 14.5v-9Z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
        </svg>
      )
    case 'custom':
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <circle cx="10" cy="10" r="2.7" stroke="currentColor" strokeWidth="1.5" />
          <path
            d="M10 3v1.8M10 15.2V17M3 10h1.8M15.2 10H17M5.1 5.1l1.3 1.3M13.6 13.6l1.3 1.3M14.9 5.1l-1.3 1.3M6.4 13.6l-1.3 1.3"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
        </svg>
      )
  }
}

const HOME_CHAT_PLACEHOLDERS: Record<string, string> = {
  '/home': '询问当前市场、新闻证据或下一步研究…',
  '/backtest': '询问事件研究结果、因子命中率或有效样本…',
  '/info': '询问中国国债、信用利差、期货持仓或美债数据…',
  '/factors': '\u8be2\u95ee\u56e0\u5b50\u8868\u73b0\u3001\u7b5b\u9009\u6761\u4ef6\u6216\u56e0\u5b50\u89e3\u8bfb\u2026',
  '/forecast': '\u8be2\u95ee\u9884\u6d4b\u7ed3\u8bba\u3001\u60c5\u666f\u5047\u8bbe\u6216\u98ce\u9669\u63d0\u793a\u2026',
  '/watchlist':
    '\u8be2\u95ee\u5173\u6ce8\u6807\u7684\u3001\u5f02\u52a8\u63d0\u9192\u6216\u8ddf\u8e2a\u5efa\u8bae\u2026',
  '/portfolio':
    '\u8be2\u95ee\u8d44\u4ea7\u914d\u7f6e\u3001\u7ec4\u5408\u98ce\u9669\u6216\u8c03\u4ed3\u601d\u8def\u2026',
}
export function WorkbenchShell() {
  const location = useLocation()
  const researchContext = contextFromParams(new URLSearchParams(location.search))
  const sectionUrl = (path: string) => {
    if (path === '/market') {
      // /market?asset=... 会触发旧深链重定向回 /info，切往市场资讯时剥离 asset 避免跳回看板
      const { asset: _omitAsset, ...rest } = researchContext
      return buildResearchUrl(path, rest)
    }
    return buildResearchUrl(path, researchContext)
  }
  const navigate = useNavigate()
  const [projects, setProjects] = useState<SidebarProject[]>([])
  const [recent, setRecent] = useState<Conversation[]>([])
  const [allRecent, setAllRecent] = useState<Conversation[] | null>(null)
  const [expandedProjectId, setExpandedProjectId] = useState<string | null>(null)
  const [expandedConversations, setExpandedConversations] = useState<Conversation[]>([])
  const [deletingIds, setDeletingIds] = useState<Record<string, boolean>>({})
  const allRecentOpenRef = useRef(false)
  const expandedProjectIdRef = useRef<string | null>(null)
  const sidebarRequestSeqRef = useRef(0)
  allRecentOpenRef.current = allRecent !== null
  expandedProjectIdRef.current = expandedProjectId
  const [projectsOpen, setProjectsOpen] = useState(true)
  const [conversationsOpen, setConversationsOpen] = useState(true)
  const [conversationTopic, setConversationTopic] = useState('新建对话')
  const [sidebarError, setSidebarError] = useState('')
  const { isAuthenticated, username, displayName, role, isAdmin, authEnabled, requireLoginAll, logout } = useAuth()
  const [accountOpen, setAccountOpen] = useState(false)
  const [loginOpen, setLoginOpen] = useState(false)
  const [accountInfoPanelOpen, setAccountInfoPanelOpen] = useState(false)
  const [deletedPanelOpen, setDeletedPanelOpen] = useState(false)
  const [monitorPanelOpen, setMonitorPanelOpen] = useState(false)
  const [userManagementOpen, setUserManagementOpen] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [terminalExpanded, setTerminalExpanded] = useState(false)
  const visitorBlockedHomePage =
    authEnabled && !isAuthenticated && (location.pathname === '/watchlist' || location.pathname === '/portfolio')
  const infoParams = location.pathname === '/info' ? new URLSearchParams(location.search) : null
  const isInfoTerminal = Boolean(
    infoParams && (infoParams.get('asset') || infoParams.get('asset_scope') || infoParams.get('tab'))
  )
  // 侧边栏支持向左缩放为 58px 图标轨；进入多资产单资产大看板时默认收起释放图表空间
  const isRailMode = isInfoTerminal ? !terminalExpanded : sidebarCollapsed
  const homeChatPlaceholder =
    visitorBlockedHomePage || isInfoTerminal ? undefined : HOME_CHAT_PLACEHOLDERS[location.pathname]
  const rawTopbarTitle = shellTitle(location.pathname, conversationTopic)
  const activeTopbarTabs = topbarTabGroupForPath(location.pathname)
  const isWorkflowChild = location.pathname.startsWith('/computer/')
  const showWorkflowBack = new Set(['/computer/reports', '/computer/news', '/computer/policy']).has(location.pathname)
  const hideWorkflowDetailTopbar =
    location.pathname === '/strategy/prompt' ||
    location.pathname.startsWith('/computer/reports/') ||
    /^\/computer\/news\/[^/]+$/.test(location.pathname)
  const workflowChildTitle = rawTopbarTitle.replace(/^工作流 · /, '')
  const pageTitle = activeTopbarTabs
    ? activeTopbarTabs.title
    : isWorkflowChild
      ? workflowChildTitle
      : location.pathname === '/info'
        ? isInfoTerminal
          ? '多资产看板'
          : '多资产总览'
        : rawTopbarTitle === '债券市场智能分析'
          ? routeTitle(location.pathname)
          : rawTopbarTitle

  useEffect(() => {
    setMonitorPanelOpen(false)
  }, [location.pathname, location.search])

  useEffect(() => {
    setTerminalExpanded(false)
  }, [isInfoTerminal])

  useEffect(() => {
    if (!isAdmin) setMonitorPanelOpen(false)
  }, [isAdmin])

  const loadSidebar = useCallback(() => {
    const seq = ++sidebarRequestSeqRef.current
    const refreshAllRecent = allRecentOpenRef.current
    const activeProjectId = expandedProjectIdRef.current
    getSidebar()
      .then((data) => {
        if (seq !== sidebarRequestSeqRef.current) return
        setProjects(data.projects)
        setRecent(data.recent_conversations)
        setSidebarError('')
      })
      .catch((error: Error) => {
        if (seq !== sidebarRequestSeqRef.current) return
        setSidebarError(error.message)
      })
    if (refreshAllRecent) {
      getConversations()
        .then((data) => {
          if (seq !== sidebarRequestSeqRef.current || !allRecentOpenRef.current) return
          setAllRecent(data.items)
        })
        .catch(() => {
          // 保持当前列表，不覆盖已有数据
        })
    }
    if (activeProjectId) {
      getProjectConversations(activeProjectId)
        .then((data) => {
          if (seq !== sidebarRequestSeqRef.current || expandedProjectIdRef.current !== activeProjectId) return
          setExpandedConversations(data.items)
        })
        .catch(() => {
          // 项目可能已被删除，以侧边栏主列表为准
        })
    }
  }, [])

  useEffect(() => {
    loadSidebar()
    window.addEventListener('bondsense-sidebar-refresh', loadSidebar)
    return () => window.removeEventListener('bondsense-sidebar-refresh', loadSidebar)
  }, [loadSidebar])

  useEffect(() => {
    const showLogin = () => setLoginOpen(true)
    window.addEventListener('bondsense-open-login', showLogin)
    return () => window.removeEventListener('bondsense-open-login', showLogin)
  }, [])

  useEffect(() => {
    function updateTopic(event: Event) {
      const detail = (event as CustomEvent<Conversation>).detail
      if (detail && location.pathname.endsWith('/' + detail.id)) setConversationTopic(detail.title || '新建对话')
    }
    window.addEventListener('bondsense-conversation-topic-change', updateTopic)
    return () => window.removeEventListener('bondsense-conversation-topic-change', updateTopic)
  }, [location.pathname])

  async function toggleProject(projectId: string) {
    if (expandedProjectId === projectId) {
      expandedProjectIdRef.current = null
      setExpandedProjectId(null)
      return
    }
    expandedProjectIdRef.current = projectId
    setExpandedProjectId(projectId)
    const project = projects.find((item) => item.id === projectId)
    setExpandedConversations(project?.recent_conversations || [])
    try {
      const data = await getProjectConversations(projectId)
      if (expandedProjectIdRef.current === projectId) {
        setExpandedConversations(data.items)
      }
    } catch (error) {
      setSidebarError(error instanceof Error ? error.message : '读取项目会话失败')
    }
  }

  async function toggleRecent() {
    if (allRecent) {
      allRecentOpenRef.current = false
      setAllRecent(null)
      return
    }
    try {
      const data = await getConversations()
      allRecentOpenRef.current = true
      setAllRecent(data.items)
    } catch (error) {
      setSidebarError(error instanceof Error ? error.message : '读取历史会话失败')
    }
  }

  async function handleDeleteProject(projectId: string, name: string) {
    if (deletingIds[projectId]) return
    if (!window.confirm(`确定要删除项目「${name}」吗？项目下的所有会话也会一并删除。`)) return
    setDeletingIds((prev) => ({ ...prev, [projectId]: true }))
    try {
      const targetProject = projects.find((item) => item.id === projectId)
      const projectConversationIds = new Set<string>([
        ...(targetProject?.recent_conversations || []).map((item) => item.id),
        ...(expandedProjectId === projectId ? expandedConversations.map((item) => item.id) : []),
      ])
      await deleteProject(projectId)
      setProjects((prev) => prev.filter((item) => item.id !== projectId))
      setRecent((prev) => prev.filter((item) => item.project_id !== projectId && !projectConversationIds.has(item.id)))
      setAllRecent((prev) =>
        prev ? prev.filter((item) => item.project_id !== projectId && !projectConversationIds.has(item.id)) : prev,
      )
      if (expandedProjectId === projectId) {
        expandedProjectIdRef.current = null
        setExpandedProjectId(null)
        setExpandedConversations([])
      }
      setSidebarError('')
      const activeChatId = location.pathname.startsWith('/chat/')
        ? location.pathname.slice('/chat/'.length).split('/')[0]
        : ''
      if (
        location.pathname === `/projects/${projectId}` ||
        location.pathname.startsWith(`/projects/${projectId}/`) ||
        (activeChatId && projectConversationIds.has(activeChatId))
      ) {
        setConversationTopic('新建对话')
        navigate('/chat', { replace: true })
      }
      loadSidebar()
    } catch (error) {
      setSidebarError(error instanceof Error ? error.message : '删除项目失败')
    } finally {
      setDeletingIds((prev) => {
        const next = { ...prev }
        delete next[projectId]
        return next
      })
    }
  }

  async function handleDeleteConversation(conversationId: string, title: string) {
    if (deletingIds[conversationId]) return
    if (!window.confirm(`确定要删除会话「${title || '新建对话'}」吗？`)) return
    setDeletingIds((prev) => ({ ...prev, [conversationId]: true }))
    try {
      await deleteConversation(conversationId)
      setRecent((prev) => prev.filter((item) => item.id !== conversationId))
      setAllRecent((prev) => (prev ? prev.filter((item) => item.id !== conversationId) : prev))
      setExpandedConversations((prev) => prev.filter((item) => item.id !== conversationId))
      setProjects((prev) =>
        prev.map((project) => ({
          ...project,
          recent_conversations: (project.recent_conversations || []).filter((item) => item.id !== conversationId),
        })),
      )
      setSidebarError('')
      if (location.pathname === `/chat/${conversationId}` || location.pathname.startsWith(`/chat/${conversationId}/`)) {
        setConversationTopic('新建对话')
        navigate('/chat', { replace: true })
      }
      loadSidebar()
    } catch (error) {
      setSidebarError(error instanceof Error ? error.message : '删除会话失败')
    } finally {
      setDeletingIds((prev) => {
        const next = { ...prev }
        delete next[conversationId]
        return next
      })
    }
  }

  const conversations = allRecent || recent

  function handleLogout() {
    logout()
    allRecentOpenRef.current = false
    expandedProjectIdRef.current = null
    setProjects([])
    setRecent([])
    setAllRecent(null)
    setExpandedProjectId(null)
    setExpandedConversations([])
    setConversationTopic('新建对话')
    setAccountOpen(false)
    setAccountInfoPanelOpen(false)
    navigate('/chat', { replace: true })
    if (!authEnabled) {
      // 免登录模式：刷新页面重新以 admin 自动登录
      window.location.reload()
    }
  }

  const sidebarToggleLabel = isRailMode ? '展开左侧导航栏' : '收起左侧导航栏'
  const sidebarEdgeToggle = (
    <button
      type="button"
      className={`shell-focus-toggle shell-focus-edge-toggle${isRailMode ? ' is-active' : ''}`}
      onClick={() => {
        if (isInfoTerminal) {
          setTerminalExpanded((expanded) => !expanded)
        } else {
          setSidebarCollapsed((collapsed) => !collapsed)
        }
        setAccountOpen(false)
      }}
      aria-label={sidebarToggleLabel}
      title={sidebarToggleLabel}
      aria-pressed={isRailMode}
      aria-controls="workspace-sidebar"
    >
      <FocusModeIcon showSidebar={isRailMode} />
    </button>
  )

  return (
    <div className={`workbench-shell${isRailMode ? ' rail-mode' : ''}`}>
      <aside className="sidebar" id="workspace-sidebar">
        <div className="sidebar-top">
          <NavLink className="brand" to="/home" onClick={() => setMonitorPanelOpen(false)} title="返回首页">
            <span className="brand-mark">B</span>
            <span className="brand-text">
              <strong>视界</strong>
            </span>
          </NavLink>
        </div>
        <div className="sidebar-scroll">
          <nav className="primary-nav" aria-label="主导航">
            {SIDEBAR_NAV_SECTIONS.map((section, sectionIdx) => (
              <div className="sidebar-nav-group" key={section.id}>
                {sectionIdx > 0 && <div className="sidebar-nav-divider" aria-hidden="true" />}
                {section.items.map((item) => {
                  const active = isSidebarItemActive(item, location.pathname)
                  const target = item.preserveContext ? sectionUrl(item.to) : item.to
                  return (
                    <NavLink
                      key={item.id}
                      to={target}
                      onClick={() => setMonitorPanelOpen(false)}
                      className={`nav-link${active ? ' active' : ''}`}
                      aria-current={active ? 'page' : undefined}
                      aria-label={item.label}
                      title={item.label}
                    >
                      <span className="nav-link-icon">
                        <SidebarNavIcon kind={item.icon} />
                      </span>
                      <span className="nav-link-text">{item.label}</span>
                    </NavLink>
                  )
                })}
              </div>
            ))}
          </nav>
          <section className="sidebar-section">
            <div className="sidebar-section-heading">
              <button
                className="section-heading"
                onClick={() => setProjectsOpen((open) => !open)}
                aria-expanded={projectsOpen}
              >
                <span>
                  项目
                  <i className="section-caret" />
                </span>
              </button>
              <button className="section-create" onClick={() => navigate('/projects/new')} aria-label="新建项目" />
            </div>
            {projectsOpen &&
              projects.map((project) => (
                <div className="project-side-group" key={project.id}>
                  <div className="project-side-row">
                    <NavLink to={`/projects/${project.id}`} className="side-row">
                      <span>◈</span>
                      {project.name}
                    </NavLink>
                    <button
                      className="project-row-caret"
                      onClick={() => void toggleProject(project.id)}
                      aria-label="展开项目会话"
                    >
                      ⌄
                    </button>
                    <span style={{ marginLeft: 'auto', display: 'flex', gap: 0 }}>
                      {(project.role === 'manager' || project.role === 'owner') && (
                        <button
                          className="project-row-delete"
                          onClick={(e) => {
                            e.preventDefault()
                            e.stopPropagation()
                            void handleDeleteProject(project.id, project.name)
                          }}
                          aria-label="删除项目"
                        >
                          🗑
                        </button>
                      )}
                      <button
                        className="project-row-create"
                        onClick={() => navigate(`/chat?project=${project.id}`)}
                        aria-label="新建项目会话"
                        style={{ marginLeft: 0 }}
                      >
                        ＋
                      </button>
                    </span>
                  </div>
                  {expandedProjectId === project.id && (
                    <div className="project-conversation-list">
                      {expandedConversations.map((conversation) => {
                        const displayTitle = formatConversationTitle(conversation.title)
                        return (
                          <div className="conversation-row" key={conversation.id}>
                            <NavLink
                              to={`/chat/${conversation.id}`}
                              className="side-row project-conversation"
                              title={displayTitle}
                            >
                              {displayTitle}
                            </NavLink>
                            <div className="row-action-spacer" />
                            <button
                              className="row-delete"
                              disabled={Boolean(deletingIds[conversation.id])}
                              onClick={(e) => {
                                e.preventDefault()
                                e.stopPropagation()
                                void handleDeleteConversation(conversation.id, displayTitle)
                              }}
                              aria-label="删除会话"
                            >
                              🗑
                            </button>
                          </div>
                        )
                      })}
                    </div>
                  )}
                </div>
              ))}
          </section>
          <section className="sidebar-section conversations">
            <div className="sidebar-section-heading">
              <button
                className="section-heading"
                onClick={() => setConversationsOpen((open) => !open)}
                aria-expanded={conversationsOpen}
              >
                <span>
                  最近会话
                  <i className="section-caret" />
                </span>
              </button>
              <button className="section-create" onClick={() => navigate('/chat')} aria-label="新建普通会话" />
            </div>
            {conversationsOpen && (
              <>
                {conversations.map((conversation) => {
                  const displayTitle = formatConversationTitle(conversation.title)
                  return (
                    <div className="conversation-row" key={conversation.id}>
                      <NavLink to={`/chat/${conversation.id}`} className="side-row conversation" title={displayTitle}>
                        {displayTitle}
                      </NavLink>
                      <button
                        className="row-delete"
                        disabled={Boolean(deletingIds[conversation.id])}
                        onClick={(e) => {
                          e.preventDefault()
                          e.stopPropagation()
                          void handleDeleteConversation(conversation.id, displayTitle)
                        }}
                        aria-label="删除会话"
                      >
                        🗑
                      </button>
                    </div>
                  )
                })}
                {recent.length > 0 && (
                  <button className="more-button" onClick={() => void toggleRecent()}>
                    {allRecent ? '收起会话' : '查看更多'}
                  </button>
                )}
              </>
            )}
            {sidebarError && <small className="sidebar-error">{sidebarError}</small>}
          </section>
        </div>
        <div className="sidebar-bottom">
          {isAuthenticated ? (
            <>
              {accountOpen && (
                <div className="account-menu">
                  <div className="account-menu-profile">
                    <span className="avatar">你</span>
                    <div>
                      <strong>{displayName || username || 'admin'}</strong>
                      <small>{ROLE_LABELS[role] || role} · BondSense 工作台</small>
                    </div>
                  </div>
                  <button
                    className="account-menu-item"
                    onClick={() => {
                      setAccountInfoPanelOpen(true)
                      setAccountOpen(false)
                    }}
                  >
                    <span>◉</span>账户信息
                    <i className="account-menu-caret-right" />
                  </button>
                  <button
                    className="account-menu-item"
                    onClick={() => {
                      setDeletedPanelOpen(true)
                      setAccountOpen(false)
                    }}
                  >
                    <span>🗑</span>最近删除
                    <i className="account-menu-caret-right" />
                  </button>
                  {isAdmin && (
                    <button
                      className="account-menu-item"
                      onClick={() => {
                        setMonitorPanelOpen(true)
                        setAccountOpen(false)
                      }}
                    >
                      <span>▦</span>
                      监控看板
                      <i className="account-menu-caret-right" />
                    </button>
                  )}
                  {isAdmin && (
                    <button
                      className="account-menu-item"
                      onClick={() => {
                        setUserManagementOpen(true)
                        setAccountOpen(false)
                      }}
                    >
                      <span className="account-menu-user-icon" aria-hidden="true">
                        <svg viewBox="0 0 20 20" fill="none">
                          <path
                            d="M7.5 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM2.5 16.5v-1.2c0-2.1 2.2-3.8 5-3.8s5 1.7 5 3.8v1.2M12.5 4.2a2.6 2.6 0 0 1 0 5.1M13.8 11.8c2.1.5 3.7 1.8 3.7 3.5v1.2"
                            stroke="currentColor"
                            strokeWidth="1.35"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          />
                        </svg>
                      </span>
                      用户管理
                      <i className="account-menu-caret-right" />
                    </button>
                  )}
                  <button className="account-menu-item logout" onClick={handleLogout}>
                    <span>↪</span>退出
                  </button>
                </div>
              )}
              <button
                className={'account-button' + (accountOpen ? ' active' : '')}
                onClick={() => setAccountOpen((open) => !open)}
                aria-expanded={accountOpen}
                title={`${displayName || username || 'admin'} · 账户与设置`}
              >
                <span className="avatar">你</span>
                <span className="account-copy">
                  <strong>{displayName || username || 'admin'}</strong>
                  <small>账户与设置</small>
                </span>
                <span className="account-arrow" aria-hidden="true" />
              </button>
            </>
          ) : (
            <button className="login-button" onClick={() => setLoginOpen(true)} title="点击登录">
              <span className="avatar avatar-ghost">未</span>
              <span className="account-copy">
                <strong>未登录</strong>
                <small>点击登录</small>
              </span>
            </button>
          )}
        </div>
      </aside>
      <main
        className="workspace-main"
        style={{
          gridTemplateRows: hideWorkflowDetailTopbar ? 'minmax(0,1fr)' : '48px minmax(0,1fr)',
        }}
      >
        {sidebarEdgeToggle}
        {!hideWorkflowDetailTopbar && (
          <header className="topbar">
            <div className="topbar-title">
              {showWorkflowBack && (
                <button className="topbar-back-button" onClick={() => navigate('/workflow')} aria-label="返回工作流">
                  ←
                </button>
              )}
              <span>{pageTitle}</span>
            </div>
            {activeTopbarTabs && (
              <>
                <span className="topbar-divider" aria-hidden="true" />
                <nav className="topbar-tabs" aria-label={activeTopbarTabs.ariaLabel}>
                  {activeTopbarTabs.tabs.map((tab) => {
                    const active = isTopbarTabActive(tab, location.pathname)
                    const target = tab.preserveContext ? sectionUrl(tab.to) : tab.to
                    return (
                      <NavLink
                        key={tab.to}
                        to={target}
                        onClick={() => setMonitorPanelOpen(false)}
                        className={`topbar-tab${active ? ' active' : ''}`}
                        aria-current={active ? 'page' : undefined}
                      >
                        {tab.label}
                      </NavLink>
                    )
                  })}
                </nav>
              </>
            )}
            <div className="topbar-right-actions">
              <AppearanceMenu />
            </div>
          </header>
        )}
        <div className={`workspace-content${isInfoTerminal ? ' is-terminal-content' : ''}`}>
          <WorkspaceFocusContext.Provider value={false}>
            {authEnabled && requireLoginAll && !isAuthenticated ? (
              <LoginRequiredPage>
                <Outlet />
              </LoginRequiredPage>
            ) : homeChatPlaceholder ? (
              <div className="home-chat-workspace">
                <div className="home-chat-scroll">
                  <Outlet />
                </div>
                <HomeChatDock className="home-agent-chat-dock" placeholder={homeChatPlaceholder} />
              </div>
            ) : (
              <Outlet />
            )}
          </WorkspaceFocusContext.Provider>
        </div>
        {monitorPanelOpen && isAdmin && (
          <Suspense fallback={null}>
            <MonitorDashboardPanel open onClose={() => setMonitorPanelOpen(false)} />
          </Suspense>
        )}
      </main>
      <ComplianceWatermark />
      <AgreementReacceptModal />
      <DeletedItemsPanel open={deletedPanelOpen} onClose={() => setDeletedPanelOpen(false)} />
      <AccountInfoPanel
        open={accountInfoPanelOpen}
        onClose={() => setAccountInfoPanelOpen(false)}
        onLogout={handleLogout}
      />
      <UserManagementPanel open={userManagementOpen} onClose={() => setUserManagementOpen(false)} />
      <LoginModal isOpen={loginOpen} onClose={() => setLoginOpen(false)} onLoggedIn={loadSidebar} />
    </div>
  )
}
