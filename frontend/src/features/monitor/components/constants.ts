/**
 * 看板常量定义
 */

// 新闻源名称映射（脱敏）
export const NEWS_SOURCES: Record<string, string> = {
  wallstreetcn: '数据源1',
  yicai: '数据源2',
}

// 告警阈值
export const ALERT = {
  PENDING_NEWS_YELLOW: 100,
  PENDING_NEWS_RED: 500,
  COVERAGE_YELLOW: 80,
  COVERAGE_RED: 50,
  VECTOR_PENDING_YELLOW: 200,
  VECTOR_PENDING_RED: 1000,
  VECTOR_COVERAGE_YELLOW: 90,
  VALID_ANALYSIS_YELLOW: 90,
  FACTOR_ASSOC_COVERAGE_YELLOW: 80,
  TIMELINESS_ANALYSIS_YELLOW: 2, // 小时
  TIMELINESS_FACTOR_YELLOW: 2, // 小时
  TIMELINESS_REPORT_YELLOW: 1, // 天
}

// 因子类别颜色（统一指向语义主题变量，由 ECharts / DOM 动态解析）
export const CATEGORY_COLORS: Record<string, string> = {
  POLICY: 'var(--chart-1)',
  MACRO: 'var(--chart-3)',
  LIQUIDITY: 'var(--chart-2)',
  RISK: 'var(--sem-up)',
  SENTIMENT: 'var(--chart-4)',
  INDUSTRY: 'var(--chart-6)',
}

// 因子类别中文映射（与后端 config.py FACTOR_CATEGORY_MAP 保持一致）
export const CATEGORY_NAME_MAP: Record<string, string> = {
  POLICY: '政策',
  MACRO: '宏观',
  LIQUIDITY: '流动性',
  RISK: '风险',
  SENTIMENT: '情绪',
  INDUSTRY: '行业',
}

// 期限色阶（用于收益率sparkline，统一由主题色板解析）
export const PERIOD_COLORS = [
  'var(--chart-1)',
  'var(--chart-2)',
  'var(--chart-3)',
  'var(--chart-4)',
  'var(--chart-5)',
  'var(--chart-6)',
  'var(--sem-warn)',
  'var(--sem-down)',
  'var(--sem-up)',
]
