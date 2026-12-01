import { Link, useNavigate } from 'react-router-dom'
import AIMarketSummary from '@/features/market/components/AIMarketSummary'
import { useMarketPanel } from '@/features/market/hooks/useMarketPanel'
import { WidgetEmpty, WidgetError, WidgetLoading } from './common'

export function ForecastSummaryWidget() {
  const navigate = useNavigate()
  const query = useMarketPanel()
  if (query.isLoading) return <WidgetLoading label="正在读取已有预测报告" />
  if (query.isError) return <WidgetError label="预测报告摘要加载失败" onRetry={() => query.refetch()} />
  if (!query.data?.ai_summary) {
    return <WidgetEmpty
      title="暂无预测报告摘要"
      detail="本卡只读取已有 forecast_report，不会在打开首页时调用模型生成。"
      action={<Link className="home-widget-action" to="/forecast">查看预测工作台</Link>}
    />
  }
  return (
    <div className="home-forecast-widget">
      <div className="home-report-source">已有预测报告 · 报告日期 {query.data.ai_summary.date || '未标注'} · 非实时生成</div>
      <AIMarketSummary data={query.data.ai_summary} onClick={() => navigate('/forecast')} />
      <footer className="home-widget-footer"><span>AI 摘要需结合证据复核</span><Link to="/forecast">查看预测与依据 →</Link></footer>
    </div>
  )
}
