import { lazy, Suspense, type ReactNode } from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import { ROUTES, STRATEGY_GENERATION_ENABLED } from '@/config/routes'
import { WorkbenchShell } from '@/shell/WorkbenchShell'
import { LoginRequiredPage } from '@/features/auth/LoginRequiredPage'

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
const ReturnsPage = lazy(() => import('@/features/market/pages/ReturnsPage'))
const ForecastPage = lazy(() => import('@/features/market/pages/ForecastPage'))
const WatchlistPage = lazy(() => import('@/features/market/pages/WatchlistPage'))
const PortfolioPage = lazy(() => import('@/features/market/pages/PortfolioPage'))
const FuturesPage = lazy(() => import('@/features/market/pages/FuturesPage'))
const CreditSpreadPage = lazy(() => import('@/features/market/pages/CreditSpreadPage'))
const TreasurySpreadPage = lazy(() => import('@/features/market/pages/TreasurySpreadPage'))
const InfoPage = lazy(() => import('@/features/market/pages/InfoPage'))
const BacktestPage = lazy(() => import('@/features/market/pages/BacktestPage'))
const NewsDetailPage = lazy(() => import('@/features/market/pages/NewsDetailPage'))
const YieldDetailPage = lazy(() => import('@/features/market/pages/YieldDetailPage'))
const FactorDetailPage = lazy(() => import('@/features/market/pages/FactorDetailPage'))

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
  '/returns': <ReturnsPage />,
  '/forecast': <ForecastPage />,
  '/watchlist': <WatchlistPage />,
  '/portfolio': <PortfolioPage />,
  '/portfolio/:portfolioId': <PortfolioPage />,
  '/futures': <FuturesPage />,
  '/credit-spread': <CreditSpreadPage />,
  '/treasury-spread': <TreasurySpreadPage />,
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
