import { lazy, Suspense, type ReactNode } from 'react'
import { Routes, Route, Navigate, useSearchParams } from 'react-router-dom'
import { ROUTES, STRATEGY_GENERATION_ENABLED } from '@/config/routes'
import { WorkbenchShell } from '@/shell/WorkbenchShell'
import { LoginRequiredPage } from '@/features/auth/LoginRequiredPage'
import { isValidDateKey } from '@/features/market/utils/returnsCalendar'

/** Route-level code splitting keeps the shell immediate without bundling every feature. */
const HomePage = lazy(() => import('@/features/home/HomePage').then((module) => ({ default: module.HomePage })))
const ChatPage = lazy(() => import('@/features/chat/ChatPage').then((module) => ({ default: module.ChatPage })))
const WorkflowHomePage = lazy(() => import('@/features/workflow/pages/WorkflowHomePage').then((module) => ({ default: module.WorkflowHomePage })))
const ReportGenerationPage = lazy(() => import('@/features/workflow/pages/ReportGenerationPage').then((module) => ({ default: module.ReportGenerationPage })))
const ReportGenerationDetailPage = lazy(() => import('@/features/workflow/pages/ReportGenerationDetailPage').then((module) => ({ default: module.ReportGenerationDetailPage })))
const ReportLibraryPage = lazy(() => import('@/features/workflow/pages/ReportLibraryPage').then((module) => ({ default: module.ReportLibraryPage })))
const StrategyPage = lazy(() => import('@/features/workflow/pages/StrategyPage').then((module) => ({ default: module.StrategyPage })))
const StrategyResearchPage = lazy(() => import('@/features/workflow/pages/StrategyResearchPage').then((module) => ({ default: module.StrategyResearchPage })))
const NewsSummaryPage = lazy(() => import('@/features/workflow/pages/NewsSummaryPage').then((module) => ({ default: module.NewsSummaryPage })))
const NewsSummaryDetailPage = lazy(() => import('@/features/workflow/pages/NewsSummaryDetailPage').then((module) => ({ default: module.NewsSummaryDetailPage })))
const StrategyPromptPage = lazy(() => import('@/features/workflow/pages/StrategyPromptPage').then((module) => ({ default: module.StrategyPromptPage })))
const PolicyDocumentsPage = lazy(() => import('@/features/workflow/pages/PolicyDocumentsPage'))
const PolicyDocumentDetailPage = lazy(() => import('@/features/workflow/pages/PolicyDocumentDetailPage'))
const SkillsPage = lazy(() => import('@/features/custom/SkillsPage').then((module) => ({ default: module.SkillsPage })))
const McpPage = lazy(() => import('@/features/custom/McpPage').then((module) => ({ default: module.McpPage })))
const MemoryPage = lazy(() => import('@/features/custom/MemoryPage').then((module) => ({ default: module.MemoryPage })))
const FileLibraryPage = lazy(() => import('@/features/file-library/FileLibraryPage').then((module) => ({ default: module.FileLibraryPage })))
const ProjectManagementPage = lazy(() => import('@/features/project/ProjectManagementPage').then((module) => ({ default: module.ProjectManagementPage })))
const ProjectCreatePage = lazy(() => import('@/features/project/ProjectCreatePage').then((module) => ({ default: module.ProjectCreatePage })))
const MarketPage = lazy(() => import('@/features/market/pages/MarketPage'))
const FactorsPage = lazy(() => import('@/features/market/pages/FactorsPage'))
const ForecastPage = lazy(() => import('@/features/market/pages/ForecastPage'))
const WatchlistPage = lazy(() => import('@/features/market/pages/WatchlistPage'))
const PortfolioPage = lazy(() => import('@/features/market/pages/PortfolioPage'))
const InfoPage = lazy(() => import('@/features/market/pages/InfoPage'))
const BacktestPage = lazy(() => import('@/features/market/pages/BacktestPage'))
const NewsDetailPage = lazy(() => import('@/features/market/pages/NewsDetailPage'))
const YieldDetailPage = lazy(() => import('@/features/market/pages/YieldDetailPage'))
const FactorDetailPage = lazy(() => import('@/features/market/pages/FactorDetailPage'))

/** 旧 /returns（市场表现）统一重定向至多资产看板对应面板并保留日期/品种/周期上下文。 */
function LegacyReturnsRedirect() {
  const [searchParams] = useSearchParams()
  const rawAsset = searchParams.get('asset')
  const rawDate = searchParams.get('date')
  const hasDate = isValidDateKey(rawDate)
  const asset =
    rawAsset === 'cgb' || rawAsset === 'credit' || rawAsset === 'futures' || rawAsset === 'ust'
      ? rawAsset
      : hasDate
        ? 'cgb'
        : null

  const next = new URLSearchParams()
  if (asset) {
    next.set('asset', asset)
    next.set('lowerTab', asset === 'cgb' ? 'calendar' : 'performance')
  }
  if (hasDate && rawDate) next.set('date', rawDate)

  const instrument = searchParams.get('instrument')
  if (instrument) {
    next.set('instrument', instrument)
    if (asset === 'futures') {
      const m = /^(?:FUT_)?(TS|TF|TL|T)(?:_|\d|$)/.exec(instrument)
      if (m) next.set('variety', m[1])
    } else if (asset) {
      const m = instrument.match(/(3M|6M|1Y|2Y|3Y|5Y|7Y|10Y|30Y)$/)
      if (m) next.set('tenor', m[1])
    }
  }
  for (const key of ['horizon', 'target_metric', 'return_to', 'as_of', 'version', 'snapshot']) {
    const val = searchParams.get(key)
    if (val) next.set(key, val)
  }
  const query = next.toString()
  return <Navigate to={query ? `/info?${query}` : '/info'} replace />
}

/** 旧单资产经典路由（/futures、/credit-spread、/treasury-spread）统一重定向至多资产看板。 */
function LegacyAssetRedirect({ asset }: { asset: 'credit' | 'futures' | 'ust' }) {
  const [searchParams] = useSearchParams()
  const next = new URLSearchParams(searchParams)
  next.delete('view')
  next.set('asset', asset)
  const term = next.get('term')
  if (term && asset !== 'futures' && !next.get('tenor')) {
    next.set('tenor', term)
    next.delete('term')
  }
  return <Navigate to={`/info?${next.toString()}`} replace />
}

/**
 * 路由 → 元素映射。
 * 仅此文件持有 React 元素；config/routes.ts 是纯数据（防循环依赖）。
 * 若某条 ROUTES 记录缺少元素，会静默跳过 —— 保持元素映射与路由表一一对应。
 */
const strategyDisabledElement = (
  <div className="route-loading" role="status">策略生成功能暂未开放，已有策略记录与代码均已保留。</div>
)

const ROUTE_ELEMENTS: Record<string, ReactNode> = {
  '/market': <MarketPage />,
  '/info': <InfoPage />,
  '/backtest': <BacktestPage />,
  '/factors': <FactorsPage />,
  '/returns': <LegacyReturnsRedirect />,
  '/forecast': <ForecastPage />,
  '/watchlist': <WatchlistPage />,
  '/portfolio': <PortfolioPage />,
  '/portfolio/:portfolioId': <PortfolioPage />,
  '/futures': <LegacyAssetRedirect asset="futures" />,
  '/credit-spread': <LegacyAssetRedirect asset="credit" />,
  '/treasury-spread': <LegacyAssetRedirect asset="ust" />,
  '/workflow': <WorkflowHomePage />,
  '/home': <HomePage />,
  '/chat': <ChatPage />,
  '/chat/:conversationId': <ChatPage />,
  '/computer/reports': <ReportGenerationPage />,
  '/computer/reports/library': <ReportLibraryPage />,
  '/computer/reports/:taskId': <ReportGenerationDetailPage />,
  '/strategy': STRATEGY_GENERATION_ENABLED ? <StrategyPage /> : strategyDisabledElement,
  '/strategy/prompt': STRATEGY_GENERATION_ENABLED ? <StrategyPromptPage /> : strategyDisabledElement,
  '/strategy/research': <StrategyResearchPage />,
  '/computer/news': <NewsSummaryPage />,
  '/computer/news/:taskId': <NewsSummaryDetailPage />,
  '/computer/policy': <PolicyDocumentsPage />,
  '/computer/policy/:documentId': <PolicyDocumentDetailPage />,
  '/custom/mcp': <McpPage />,
  '/custom/skills': <SkillsPage />,
  '/custom/memory': <MemoryPage />,
  '/file-library': <FileLibraryPage />,
  '/projects/new': <ProjectCreatePage />,
  '/projects/:projectId': <ProjectManagementPage />,
  '/news/:newsId': <NewsDetailPage />,
  '/yield/:period': <YieldDetailPage />,
  '/factor/:factorId': <FactorDetailPage />,
}

export const LOGIN_REQUIRED_ROUTES = new Set([
  '/watchlist',
  '/portfolio',
  '/portfolio/:portfolioId',
  '/workflow',
  '/computer/reports',
  '/computer/reports/library',
  '/computer/reports/:taskId',
  '/strategy',
  '/strategy/prompt',
  '/strategy/research',
  '/computer/news',
  '/computer/news/:taskId',
  '/custom/mcp',
  '/custom/skills',
  '/custom/memory',
  '/file-library',
  '/projects/new',
  '/projects/:projectId',
])

/** 壳内路由：由 config/routes.ts 驱动（含重定向），未匹配路径兜底到 /home */
export function AppRoutes() {
  const shellRoutes = ROUTES.filter((r) => r.inShell !== false)
  return (
    <Suspense fallback={<div className="route-loading" role="status">页面加载中…</div>}>
      <Routes>
        <Route element={<WorkbenchShell />}>
          {shellRoutes.map((r) =>
            r.redirect ? (
              <Route key={r.path} path={r.path} element={<Navigate to={r.redirect} replace />} />
            ) : ROUTE_ELEMENTS[r.path] ? (
              <Route
                key={r.path}
                path={r.path}
                element={LOGIN_REQUIRED_ROUTES.has(r.path) ? <LoginRequiredPage>{ROUTE_ELEMENTS[r.path]}</LoginRequiredPage> : ROUTE_ELEMENTS[r.path]}
              />
            ) : null
          )}
        </Route>
        <Route path="*" element={<Navigate to="/home" replace />} />
      </Routes>
    </Suspense>
  )
}
