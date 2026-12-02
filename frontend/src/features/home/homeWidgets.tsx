import type { ComponentType } from 'react'
import type { HomeWidgetId } from './homeLayout'
import { MarketSnapshotWidget } from './widgets/MarketSnapshotWidget'
import { TopNewsWidget } from './widgets/TopNewsWidget'
import { ResearchRankingsWidget } from './widgets/ResearchRankingsWidget'
import { ForecastSummaryWidget } from './widgets/ForecastSummaryWidget'
import { WatchlistWidget } from './widgets/WatchlistWidget'
import { PortfolioWidget } from './widgets/PortfolioWidget'
import { TasksWidget } from './widgets/TasksWidget'

export const HOME_WIDGET_REGISTRY: Record<HomeWidgetId, {
  title: string
  description: string
  Component: ComponentType
}> = {
  market_snapshot: { title: '市场有什么变化？', description: '四资产最近有效快照', Component: MarketSnapshotWidget },
  top_news: { title: '哪些事件值得关注？', description: '新闻原文与证据入口', Component: TopNewsWidget },
  research_rankings: { title: '哪些因素在推动？', description: '活跃因子与多空证据', Component: ResearchRankingsWidget },
  forecast_summary: { title: '已有研究如何判断？', description: '已有预测报告摘要', Component: ForecastSummaryWidget },
  watchlist: { title: '我的关注', description: '从已保存对象继续研究', Component: WatchlistWidget },
  portfolio: { title: '我的研究组合', description: '研究配置，不是真实账户', Component: PortfolioWidget },
  tasks: { title: '继续我的研究', description: '统一任务中心摘要', Component: TasksWidget },
}
