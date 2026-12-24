/**
 * 中央路由配置 — 唯一权威来源
 *
 * 纯数据模块：不得 import 任何 React / react-router / feature 页面组件，
 * 否则会与 features 互相循环依赖。组件→元素映射只存在于 src/routes.tsx；
 * features / shell / 行为统计改从此处读取标题、导航、白名单等派生值。
 */

export type PageGroupId = '市场板块' | '首页' | '工作台' | '自定义' | '项目与对话'

export interface RouteMeta {
  path: string
  title: string // 权威标题（行为统计 + 顶栏回退）
  shellTitle?: string // 顶栏覆盖（如 'Computer · 研报生成'）
  dynamicTitle?: (ctx: { conversationTopic?: string }) => string // 仅 /chat/:conversationId
  brandTitle?: boolean // market tab + /home → 品牌标题
  group?: PageGroupId // 行为统计分组（track 行才有）
  tabLabel?: string // 工作台 tab 标签
  navLabel?: string // 侧边栏产品入口标签
  navIcon?: string
  redirect?: string
  track?: boolean // 是否计入 NEW_PAGE_ROUTES 白名单
  inShell?: boolean // 默认 true；false 表示壳外路由（已无使用）
}

export const BRAND_TITLE = '债券市场智能分析'

/** 临时关闭策略生成：保留页面与接口实现，恢复时改回 true。 */
export const STRATEGY_GENERATION_ENABLED = false

/** 路由表（静态路由必须声明在其同路径的动态路由之前，findRoute 取首个匹配） */
export const ROUTES: RouteMeta[] = [
  { path: '/', title: '首页', redirect: '/home' },

  // ── 债券市场智能分析页面（视觉上由 SECTION_GROUPS 二级分组） ──
  { path: '/market', title: '市场资讯', tabLabel: '资讯', brandTitle: true, group: '市场板块', track: true },
  { path: '/info', title: '市场', tabLabel: '市场', brandTitle: true, group: '市场板块', track: true },
  { path: '/factors', title: '因子', tabLabel: '因子', brandTitle: true, group: '市场板块', track: true },
  { path: '/returns', title: '市场表现', brandTitle: true, group: '市场板块', track: true },
  { path: '/forecast', title: '预测', tabLabel: '预测', brandTitle: true, group: '市场板块', track: true },
  { path: '/watchlist', title: '关注列表', tabLabel: '关注列表', brandTitle: true, group: '市场板块', track: true },
  { path: '/portfolio', title: '投资组合', tabLabel: '投资组合', brandTitle: true, group: '市场板块', track: true },
  { path: '/portfolio/:portfolioId', title: '投资组合', brandTitle: true },
  { path: '/backtest', title: '事件研究', tabLabel: '事件研究', brandTitle: true, group: '市场板块', track: true },
  { path: '/strategy', title: '策略生成', tabLabel: '策略生成', brandTitle: true, group: '市场板块', track: true },
  { path: '/strategy/prompt', title: '策略生成', shellTitle: '策略生成' },
  { path: '/strategy/research', title: '策略研究证据', tabLabel: '策略研究', brandTitle: true, group: '市场板块', track: true },
  // ── FICC 扩展（追加于末尾，不打乱既有标签顺序） ──
  { path: '/futures', title: '期货持仓', shellTitle: '期货持仓' },
  { path: '/credit-spread', title: '信用利差', shellTitle: '信用利差' },
  { path: '/treasury-spread', title: '美债', shellTitle: '美债' },

  // ── 首页 ──
  { path: '/home', title: '首页', brandTitle: true, group: '首页', track: true },

  // ── 对话 ──
  { path: '/chat', title: '对话', group: '项目与对话', track: true },
  {
    path: '/chat/:conversationId',
    title: '对话',
    dynamicTitle: ({ conversationTopic }) => (conversationTopic ? `对话 · ${conversationTopic}` : '对话'),
  },
  { path: '/chat/new', title: '对话', redirect: '/chat' },

  // ── 工作流（原 Computer） ──
  {
    path: '/workflow',
    title: '工作流',
    shellTitle: '工作流',
    navLabel: '工作流',
    navIcon: '◉',
    group: '工作台',
    track: true,
  },
  { path: '/computer', title: '工作流', redirect: '/workflow' },
  { path: '/computer/reports', title: '研报分析', shellTitle: '工作流 · 研报分析', group: '工作台', track: true },
  { path: '/computer/reports/library', title: '研报库', shellTitle: '工作流 · 研报库' },
  { path: '/computer/reports/:taskId', title: '研报分析', shellTitle: '工作流 · 研报分析' },
  { path: '/computer/news', title: '新闻总结', shellTitle: '工作流 · 新闻总结', group: '工作台', track: true },
  { path: '/computer/news/:taskId', title: '新闻总结详情', shellTitle: '工作流 · 新闻总结详情' },
  {
    path: '/computer/policy',
    title: '政策文件分析',
    shellTitle: '工作流 · 政策文件分析',
    group: '工作台',
    track: true,
  },
  { path: '/computer/policy/:documentId', title: '政策文件解读', shellTitle: '工作流 · 政策文件解读' },

  // ── 自定义 ──
  {
    path: '/custom',
    title: '自定义',
    shellTitle: '自定义',
    navLabel: '自定义',
    navIcon: '◌',
    group: '自定义',
    redirect: '/custom/mcp',
  },
  { path: '/custom/mcp', title: 'MCP连接', shellTitle: '自定义 · MCP 连接', group: '自定义', track: true },
  { path: '/custom/skills', title: 'Skills', shellTitle: '自定义 · Skills', group: '自定义', track: true },
  { path: '/custom/memory', title: '记忆', shellTitle: '自定义 · 记忆', group: '自定义', track: true },
  {
    path: '/file-library',
    title: '文件库',
    shellTitle: '文件库',
    navLabel: '文件库',
    navIcon: '▤',
    group: '工作台',
    track: true,
  },

  // ── 项目 ──
  { path: '/projects', title: '项目', shellTitle: '项目空间', group: '项目与对话', track: true },
  { path: '/projects/new', title: '项目 · 新建', shellTitle: '项目 · 新建', redirect: undefined },
  { path: '/projects/:projectId', title: '项目', shellTitle: '项目空间' },

  // ── 详情深链 ──
  { path: '/news/:newsId', title: '新闻详情', shellTitle: '新闻详情' },
  { path: '/yield/:period', title: '收益率详情', shellTitle: '收益率详情' },
  { path: '/factor/:factorId', title: '因子详情', shellTitle: '因子详情' },
]

// ========== 路径匹配 ==========

function splitPath(p: string): string[] {
  return p.split('/').filter(Boolean)
}

/** pattern 中 `:param` 段按通配匹配；静态段必须相等 */
function pathMatches(pattern: string, pathname: string): boolean {
  const a = splitPath(pattern)
  const b = splitPath(pathname)
  if (a.length !== b.length) return false
  return a.every((seg, i) => seg.startsWith(':') || seg === b[i])
}

/** 精确/模式匹配优先（静态行先声明者胜），否则最长静态前缀回退 */
export function findRoute(pathname: string): RouteMeta | null {
  for (const r of ROUTES) {
    if (r.path === pathname || pathMatches(r.path, pathname)) return r
  }
  let best: RouteMeta | null = null
  for (const r of ROUTES) {
    if (r.path.indexOf(':') === -1 && (pathname === r.path || pathname.startsWith(r.path + '/'))) {
      if (!best || r.path.length > best.path.length) best = r
    }
  }
  return best
}

// ========== 派生导出 ==========

/** 新版页面白名单（行为统计筛选用） */
export const NEW_PAGE_ROUTES: string[] = ROUTES.filter((r) => r.track).map((r) => r.path)

/** 旭日图分组（顶层分类 → 页面路由列表） */
export const NEW_PAGE_GROUPS: Record<string, string[]> = ROUTES.filter((r) => r.track && r.group).reduce<
  Record<string, string[]>
>((acc, r) => {
  const g = r.group!
  ;(acc[g] ||= []).push(r.path)
  return acc
}, {})

/** 将原始路由归并到新版页面（最长前缀匹配），非新版页面返回 null */
export function matchNewPage(route: string): string | null {
  if (!route) return null
  let best: string | null = null
  for (const r of NEW_PAGE_ROUTES) {
    if (route === r || route.startsWith(r + '/')) {
      if (!best || r.length > best.length) best = r
    }
  }
  return best
}

/** 判断路由是否属于新版页面 */
export function isNewPage(route: string): boolean {
  return matchNewPage(route) !== null
}

/** 路由 → 中文页面标题（行为统计 / 审计日志用） */
export function routeTitle(pathname: string): string {
  return findRoute(pathname)?.title ?? pathname
}

/** 顶栏标题（替代 WorkbenchShell 原 resolveTitle），保留品牌回退与 `对话 · {topic}` */
export function shellTitle(pathname: string, conversationTopic?: string): string {
  const row = findRoute(pathname)
  if (row?.dynamicTitle) return row.dynamicTitle({ conversationTopic })
  if (row?.shellTitle) return row.shellTitle
  if (row?.brandTitle) return BRAND_TITLE
  return row?.title ?? BRAND_TITLE
}

/** 工作台板块 tab（替代 WorkbenchShell 原 SECTIONS） */
export const SECTION_TABS: { name: string; to: string }[] = ROUTES.filter(
  (r) => r.tabLabel && (STRATEGY_GENERATION_ENABLED || r.path !== '/strategy'),
).map((r) => ({
  name: r.tabLabel!,
  to: r.path,
}))

/** 页面与 URL 不变，只按客户研究任务重组导航的视觉层级。 */
export const SECTION_GROUPS: {
  id: 'market' | 'research' | 'portfolio' | 'strategy'
  label: string
  routes: string[]
}[] = [
  { id: 'market', label: '市场洞察', routes: ['/market', '/info'] },
  { id: 'research', label: '研究分析', routes: ['/factors', '/forecast'] },
  { id: 'portfolio', label: '组合管理', routes: ['/watchlist', '/portfolio'] },
  {
    id: 'strategy',
    label: '策略验证',
    routes: ['/backtest', '/strategy/research', ...(STRATEGY_GENERATION_ENABLED ? ['/strategy'] : [])],
  },
]

export function sectionGroupForPath(pathname: string) {
  return (
    SECTION_GROUPS.find((group) =>
      group.routes.some((route) => pathname === route || pathname.startsWith(`${route}/`))
    ) ?? SECTION_GROUPS[0]
  )
}

/** 侧边栏产品入口（替代 WorkbenchShell 原 productLinks） */
export const PRODUCT_LINKS: { to: string; label: string; icon: string }[] = ROUTES.filter((r) => r.navLabel).map(
  (r) => ({ to: r.path, label: r.navLabel!, icon: r.navIcon ?? '' })
)

/** 工作台 tabs 可见的路径集合（tabs + 首页 + 根） */
export const HOME_PATHS: Set<string> = new Set(SECTION_TABS.map((t) => t.to).concat(['/home', '/']))

// ========== 菜单整合：左侧统一主导航 + 顶部单行 48px 内嵌子 Tab ==========

export type SidebarNavIconKey =
  | 'home'
  | 'news'
  | 'terminal'
  | 'factors'
  | 'portfolio'
  | 'strategy'
  | 'chat'
  | 'workflow'
  | 'files'
  | 'custom'

export interface SidebarNavItem {
  id: string
  label: string
  to: string
  icon: SidebarNavIconKey
  /** 匹配此导航项高亮的路径前缀列表 */
  matchPrefixes: string[]
  /** 仅匹配精确路径列表 */
  matchExact?: string[]
  /** 是否保留跨页研究上下文 query 参数 */
  preserveContext?: boolean
}

export interface SidebarNavSection {
  id: 'business' | 'tools'
  items: SidebarNavItem[]
}

/**
 * 左侧统一主导航（不设占高度的分组标题，核心业务与独立工具间用 1px 细线分隔）：
 * - 业务 7 项：首页、市场资讯、多资产看板、因子与预测、组合管理、事件与策略、AI 对话
 * - 工具 3 项（保留各自独立入口，不合并）：工作流、文件库、自定义
 */
export const SIDEBAR_NAV_SECTIONS: SidebarNavSection[] = [
  {
    id: 'business',
    items: [
      {
        id: 'home',
        label: '首页',
        to: '/home',
        icon: 'home',
        matchPrefixes: [],
        matchExact: ['/home', '/'],
      },
      {
        id: 'news',
        label: '市场资讯',
        to: '/market',
        icon: 'news',
        matchPrefixes: ['/market', '/news'],
        preserveContext: true,
      },
      {
        id: 'terminal',
        label: '多资产看板',
        to: '/info',
        icon: 'terminal',
        matchPrefixes: ['/info', '/returns', '/futures', '/credit-spread', '/treasury-spread', '/yield'],
        preserveContext: true,
      },
      {
        id: 'factors',
        label: '因子与预测',
        to: '/factors',
        icon: 'factors',
        matchPrefixes: ['/factors', '/factor', '/forecast'],
        preserveContext: true,
      },
      {
        id: 'portfolio',
        label: '组合管理',
        to: '/watchlist',
        icon: 'portfolio',
        matchPrefixes: ['/watchlist', '/portfolio'],
        preserveContext: true,
      },
      {
        id: 'strategy',
        label: '事件与策略',
        to: '/backtest',
        icon: 'strategy',
        matchPrefixes: ['/backtest', '/strategy'],
        preserveContext: true,
      },
      {
        id: 'chat',
        label: 'AI 对话',
        to: '/chat',
        icon: 'chat',
        matchPrefixes: ['/chat', '/projects'],
      },
    ],
  },
  {
    id: 'tools',
    items: [
      {
        id: 'workflow',
        label: '工作流',
        to: '/workflow',
        icon: 'workflow',
        matchPrefixes: ['/workflow', '/computer'],
      },
      {
        id: 'files',
        label: '文件库',
        to: '/file-library',
        icon: 'files',
        matchPrefixes: ['/file-library'],
      },
      {
        id: 'custom',
        label: '自定义',
        to: '/custom/mcp',
        icon: 'custom',
        matchPrefixes: ['/custom'],
      },
    ],
  },
]

export function isSidebarItemActive(item: SidebarNavItem, pathname: string): boolean {
  if (item.matchExact?.includes(pathname)) return true
  return item.matchPrefixes.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`))
}

export interface TopbarTabItem {
  label: string
  to: string
  matchPrefixes?: string[]
  preserveContext?: boolean
}

export interface TopbarTabGroup {
  id: string
  title: string
  ariaLabel: string
  tabs: TopbarTabItem[]
}

/**
 * 顶部单行 48px 栏内嵌的同级子 Tab（彻底取代原 68px 双行分组菜单与页内重复 tabs）。
 */
export const TOPBAR_TAB_GROUPS: TopbarTabGroup[] = [
  {
    id: 'factors',
    title: '因子与预测',
    ariaLabel: '因子与预测切换',
    tabs: [
      { label: '因子', to: '/factors', preserveContext: true },
      { label: '预测', to: '/forecast', preserveContext: true },
    ],
  },
  {
    id: 'portfolio',
    title: '组合管理',
    ariaLabel: '组合管理切换',
    tabs: [
      { label: '关注列表', to: '/watchlist', preserveContext: true },
      { label: '投资组合', to: '/portfolio', matchPrefixes: ['/portfolio'], preserveContext: true },
    ],
  },
  {
    id: 'strategy',
    title: '事件与策略',
    ariaLabel: '事件与策略切换',
    tabs: [
      { label: '事件研究', to: '/backtest', preserveContext: true },
      { label: '策略研究', to: '/strategy/research', preserveContext: true },
      ...(STRATEGY_GENERATION_ENABLED ? [{ label: '策略生成', to: '/strategy', preserveContext: true }] : []),
    ],
  },
  {
    id: 'custom',
    title: '自定义',
    ariaLabel: '自定义设置切换',
    tabs: [
      { label: 'MCP 连接', to: '/custom/mcp' },
      { label: 'Skills', to: '/custom/skills' },
      { label: '记忆', to: '/custom/memory' },
    ],
  },
]

export function isTopbarTabActive(tab: TopbarTabItem, pathname: string): boolean {
  if (pathname === tab.to) return true
  return (tab.matchPrefixes ?? []).some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`))
}

/** 返回当前路径对应的顶栏内嵌子 Tab 分组；详情深链与单页模块返回 null。 */
export function topbarTabGroupForPath(pathname: string): TopbarTabGroup | null {
  for (const group of TOPBAR_TAB_GROUPS) {
    if (group.tabs.some((tab) => isTopbarTabActive(tab, pathname))) {
      return group
    }
  }
  return null
}
