import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { fetchDiscoverNews } from '@/api/market'
import { useMarketPanel } from '@/features/market/hooks/useMarketPanel'
import { useRecommendRankings } from '@/features/market/hooks/useRecommendRankings'
import { MarketSnapshotWidget } from './widgets/MarketSnapshotWidget'
import { YieldChart } from './widgets/YieldChart'
import { ResearchTools } from './widgets/ResearchTools'
import { Card, Switch, SummaryState } from './widgets/SummaryState'
import './home.css'
import './overview.css'

const beijing = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

const CATEGORY_LABELS: Record<string, string> = {
  POLICY: '政策',
  LIQUIDITY: '资金',
  MACRO: '宏观',
  SUPPLY: '供给',
  SENTIMENT: '情绪',
  CREDIT: '信用',
  MARKET: '市场',
  OVERSEAS: '海外',
  INFLATION: '通胀',
}

const NEWS_DIR_META: Record<string, { label: string; tone: 'pos' | 'neg' | 'neu' }> = {
  positive: { label: '利多', tone: 'pos' },
  bullish: { label: '利多', tone: 'pos' },
  利多: { label: '利多', tone: 'pos' },
  看涨: { label: '利多', tone: 'pos' },
  negative: { label: '利空', tone: 'neg' },
  bearish: { label: '利空', tone: 'neg' },
  利空: { label: '利空', tone: 'neg' },
  看跌: { label: '利空', tone: 'neg' },
  neutral: { label: '中性', tone: 'neu' },
  中性: { label: '中性', tone: 'neu' },
}

function newsTime(value: string) {
  // 无时区的新闻时间已经是北京时间。
  const local = value.match(/^(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d)(?::\d\d(?:\.\d+)?)?$/)
  const stamp = local
    ? local[1] + ' ' + local[2]
    : Number.isFinite(Date.parse(value))
      ? beijing.format(new Date(value))
      : ''
  if (!stamp) return '时间未知'
  return stamp.slice(5).replace('-', '/')
}

function categoryLabel(category: string | null | undefined): string | null {
  if (!category) return null
  return CATEGORY_LABELS[category.toUpperCase()] ?? category
}

function News() {
  const [latest, setLatest] = useState(false)
  const sort = latest ? 'latest' : 'recommend'
  const query = useQuery({
    queryKey: ['home', 'top-news', 7, 5, sort],
    queryFn: () => fetchDiscoverNews({ page: 1, page_size: 5, days: 7, sort }),
    staleTime: 60_000,
  })
  const items = query.data?.items.slice(0, 5)
  return (
    <Card
      title="市场资讯"
      to="/market"
      action="全部资讯"
      controls={<Switch label="资讯排序" options={['推荐', '最新']} second={latest} onChange={setLatest} />}
    >
      {items?.length ? (
        <div className="summary-news">
          {items.map((item) => {
            const dirMeta = item.direction ? NEWS_DIR_META[item.direction] : undefined
            const tag = item.factors?.[0]?.name || categoryLabel(item.top_category)
            const source = !dirMeta && !tag ? item.source_name : null
            return (
              <Link key={item.id} to={'/news/' + item.id + '?from=home'} title={item.title}>
                <time dateTime={item.pub_time}>{newsTime(item.pub_time)}</time>
                <span className="summary-news-title">{item.title}</span>
                {(dirMeta || tag || source) && (
                  <span className="summary-news-meta">
                    {dirMeta && <em className={`summary-pill is-${dirMeta.tone}`}>{dirMeta.label}</em>}
                    {tag && <em className="summary-pill is-tag">{tag}</em>}
                    {source && <em className="summary-news-src">{source}</em>}
                  </span>
                )}
              </Link>
            )
          })}
        </div>
      ) : (
        <SummaryState query={query} empty="近 7 天暂无资讯" />
      )}
    </Card>
  )
}

function Factors() {
  const query = useRecommendRankings(7)
  const items = query.data?.hot_factors.slice(0, 5) ?? []
  const maxCount = Math.max(1, ...items.map((item) => item.news_count))
  return (
    <Card title="热门因子" to="/factors" controls={<small>近 7 天 · 新闻数</small>}>
      {items.length ? (
        <div className="summary-factors">
          {items.map((factor, i) => {
            const cat = categoryLabel(factor.category)
            return (
              <Link key={factor.id} to={'/factor/' + factor.id + '?from=home'} title={factor.name}>
                <span className="summary-factor-rank" aria-hidden="true">
                  0{i + 1}
                </span>
                <span className="summary-factor-name">
                  <strong>{factor.name}</strong>
                  {cat && <em className="summary-pill is-tag">{cat}</em>}
                </span>
                <i aria-hidden="true">
                  <b style={{ width: (factor.news_count / maxCount) * 100 + '%' }} />
                </i>
                <span className="summary-factor-count">{factor.news_count}</span>
              </Link>
            )
          })}
        </div>
      ) : (
        <SummaryState query={query} empty="近 7 天暂无活跃因子" />
      )}
    </Card>
  )
}

function Forecast() {
  const query = useMarketPanel()
  const report = query.data?.ai_summary
  const date = report?.date
  const dirKey = report?.direction ?? ''
  const direction = report && ({ bullish: '看涨', bearish: '看跌', neutral: '中性' } as Record<string, string>)[dirKey]
  const dirTone = dirKey === 'bullish' ? 'pos' : dirKey === 'bearish' ? 'neg' : 'neu'
  const dated =
    date &&
    /^\d{4}-\d{2}-\d{2}$/.test(date) &&
    Number.isFinite(Date.parse(date)) &&
    new Date(date).toISOString().slice(0, 10) === date
  const target = report?.text && dated ? '/forecast?asset=cgb&instrument=CN_GB_10Y&legacy=1&date=' + date : null
  const askPrompt = dated
    ? `请结合 ${date} 债市预测报告的核心观点，帮我拆解当前利率走势的关键驱动与风险点。`
    : '请结合最新债市预测与行情走势，帮我总结当前利率债的核心驱动因素。'
  return (
    <Card title="债市预测" to={target ?? '/forecast'} action={target ? '查看报告' : '进入预测'}>
      {report?.text ? (
        <div className="summary-report-wrap">
          <Link className="summary-report" to={target ?? '/forecast'}>
            <div className="summary-report-meta">
              {direction && <span className={`summary-dir is-${dirTone}`}>{direction}</span>}
              <time>{dated ? date : '报告日期未标注'}</time>
              <small>中债 10Y 基准报告</small>
            </div>
            <p className={`summary-report-body is-${dirTone}`} title={report.text}>
              {report.text}
            </p>
          </Link>
          <div className="summary-report-foot">
            <span>研究参考 · 基于既有报告摘要</span>
            <Link to={'/chat?q=' + encodeURIComponent(askPrompt)}>问 AI 解读 →</Link>
          </div>
        </div>
      ) : (
        <SummaryState query={query} empty="暂无预测报告" />
      )}
    </Card>
  )
}

export function HomePage() {
  return (
    <section className="home-page research-home home-overview" aria-label="投研总览">
      <MarketSnapshotWidget />
      <div className="overview-middle">
        <YieldChart />
        <News />
      </div>
      <div className="overview-bottom">
        <Factors />
        <Forecast />
        <ResearchTools />
      </div>
    </section>
  )
}
