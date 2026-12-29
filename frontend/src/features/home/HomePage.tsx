import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { fetchDiscoverNews } from '@/api/market'
import { useMarketPanel } from '@/features/market/hooks/useMarketPanel'
import { useRecommendRankings } from '@/features/market/hooks/useRecommendRankings'
import {
  HOME_LAYOUT_PRESETS,
  HOME_WIDGET_CATALOG,
  HOME_WIDGET_IDS,
  addHomeWidget,
  applyBreakpointLayout,
  cloneHomeLayout,
  createPresetHomeLayout,
  detectPresetId,
  loadLocalHomeLayout,
  removeHomeWidget,
  resetLocalHomeLayout,
  resizeHomeWidget,
  saveLocalHomeLayout,
  visibleHomeWidgetIds,
  type HomeBreakpoint,
  type HomeLayoutConfig,
  type HomeLayoutItem,
  type HomePresetId,
  type HomeWidgetId,
} from './homeLayout'
import { HomeFlexibleGrid } from './HomeFlexibleGrid'
import { MarketSnapshotWidget } from './widgets/MarketSnapshotWidget'
import { YieldChart } from './widgets/YieldChart'
import { ResearchTools } from './widgets/ResearchTools'
import { PortfolioHomeWidget, TasksHomeWidget, WatchlistHomeWidget } from './widgets/PersonalWidgets'
import { Card, Switch, SummaryState } from './widgets/SummaryState'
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
  INDUSTRY: '行业',
  REGULATION: '监管',
  FLOW: '资金',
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

function useBreakpoint(): HomeBreakpoint {
  const [bp, setBp] = useState<HomeBreakpoint>(() =>
    typeof window !== 'undefined' && window.innerWidth <= 1024 ? 'mobile' : 'desktop',
  )
  useEffect(() => {
    const onResize = () => setBp(window.innerWidth <= 1024 ? 'mobile' : 'desktop')
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])
  return bp
}

function NewsWidget({ maxItems = 5 }: { maxItems?: number }) {
  const [latest, setLatest] = useState(false)
  const sort = latest ? 'latest' : 'recommend'
  const pageSize = Math.max(5, maxItems)
  const query = useQuery({
    queryKey: ['home', 'top-news', 7, pageSize, sort],
    queryFn: () => fetchDiscoverNews({ page: 1, page_size: pageSize, days: 7, sort }),
    staleTime: 60_000,
  })
  const items = query.data?.items.slice(0, maxItems)
  return (
    <Card
      title="市场资讯"
      to="/market"
      action="全部资讯"
      controls={<Switch label="资讯排序" options={['推荐', '最新']} second={latest} onChange={setLatest} />}
    >
      {items?.length ? (
        <div className="summary-news" data-count={items.length}>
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

function FactorsWidget({ maxItems = 7 }: { maxItems?: number }) {
  const [monthly, setMonthly] = useState(false)
  const days = monthly ? 30 : 7
  const query = useRecommendRankings(days)
  const items = query.data?.hot_factors.slice(0, maxItems) ?? []
  const maxCount = Math.max(1, ...items.map((item) => item.news_count))
  return (
    <Card
      title="热门因子"
      to="/factors"
      action="因子库"
      controls={<Switch label="因子时间窗口" options={['近7天', '近30天']} second={monthly} onChange={setMonthly} />}
    >
      {items.length ? (
        <div className="summary-factors">
          {items.map((factor, i) => {
            const cat = categoryLabel(factor.category)
            return (
              <Link key={factor.id} to={'/factor/' + factor.id + '?from=home'} title={factor.name}>
                <span className="summary-factor-rank" aria-hidden="true">
                  {String(i + 1).padStart(2, '0')}
                </span>
                <span className="summary-factor-name">
                  <strong>{factor.name}</strong>
                  {cat && <em className="summary-pill is-tag">{cat}</em>}
                </span>
                <i aria-hidden="true">
                  <b style={{ width: (factor.news_count / maxCount) * 100 + '%' }} />
                </i>
                <span className="summary-factor-count">{factor.news_count} 篇</span>
              </Link>
            )
          })}
        </div>
      ) : (
        <SummaryState query={query} empty={`近 ${days} 天暂无活跃因子`} />
      )}
    </Card>
  )
}

function ForecastWidget() {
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
            <span>中债 10Y 核心观点摘要</span>
            <Link to={'/chat?q=' + encodeURIComponent(askPrompt)}>✦ 问 AI 解读 →</Link>
          </div>
        </div>
      ) : (
        <SummaryState query={query} empty="暂无预测报告" />
      )}
    </Card>
  )
}

export function HomePage() {
  const breakpoint = useBreakpoint()
  const [savedConfig, setSavedConfig] = useState<HomeLayoutConfig>(() => loadLocalHomeLayout().config)
  const [draftConfig, setDraftConfig] = useState<HomeLayoutConfig | null>(null)
  const [editing, setEditing] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [presetMenuOpen, setPresetMenuOpen] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  const activeConfig = editing && draftConfig ? draftConfig : savedConfig
  const visibleIds = useMemo(() => new Set(visibleHomeWidgetIds(activeConfig)), [activeConfig])
  const hiddenWidgets = useMemo(
    () => HOME_WIDGET_IDS.filter((id) => !visibleIds.has(id)).map((id) => HOME_WIDGET_CATALOG[id]),
    [visibleIds],
  )
  const activePresetId = useMemo(() => detectPresetId(activeConfig), [activeConfig])
  const activePresetName = useMemo(
    () => HOME_LAYOUT_PRESETS.find((preset) => preset.id === activePresetId)?.name.replace('（默认）', '') ?? '自定义视图',
    [activePresetId],
  )
  const allWidgets = useMemo(() => HOME_WIDGET_IDS.map((id) => HOME_WIDGET_CATALOG[id]), [])
  const canRemoveAny = visibleIds.size > 1

  useEffect(() => {
    if (!notice) return
    const timer = window.setTimeout(() => setNotice(null), 2600)
    return () => window.clearTimeout(timer)
  }, [notice])

  const startEditing = () => {
    setDraftConfig(cloneHomeLayout(savedConfig))
    setEditing(true)
    setDrawerOpen(false)
    setPresetMenuOpen(false)
  }

  const cancelEditing = () => {
    setDraftConfig(null)
    setEditing(false)
    setDrawerOpen(false)
    setPresetMenuOpen(false)
  }

  const handleSave = () => {
    const next = draftConfig ?? savedConfig
    saveLocalHomeLayout(next)
    setSavedConfig(cloneHomeLayout(next))
    setDraftConfig(null)
    setEditing(false)
    setDrawerOpen(false)
    setPresetMenuOpen(false)
    setNotice('已保存首页布局到当前浏览器')
  }

  const handleReset = () => {
    const next = resetLocalHomeLayout()
    setSavedConfig(next)
    if (editing) {
      setDraftConfig(cloneHomeLayout(next))
    }
    setPresetMenuOpen(false)
    setNotice('已恢复默认平衡布局')
  }

  const handleSelectPreset = (presetId: HomePresetId) => {
    const next = createPresetHomeLayout(presetId)
    setDraftConfig(next)
    setPresetMenuOpen(false)
  }

  const handleAddWidget = (id: HomeWidgetId) => {
    setDraftConfig((prev) => addHomeWidget(prev ?? savedConfig, id))
  }

  const handleRemoveWidget = (id: HomeWidgetId) => {
    setDraftConfig((prev) => removeHomeWidget(prev ?? savedConfig, id))
  }

  const handleQuickResize = (id: HomeWidgetId, action: 'taller' | 'shorter' | 'half' | 'full') => {
    setDraftConfig((prev) => resizeHomeWidget(prev ?? savedConfig, breakpoint, id, action))
  }

  const renderWidget = (item: HomeLayoutItem) => {
    switch (item.id) {
      case 'market_snapshot':
        return <MarketSnapshotWidget />
      case 'yield_chart':
        return <YieldChart />
      case 'top_news': {
        const maxNews = Math.max(5, Math.min(12, item.h))
        return <NewsWidget maxItems={maxNews} />
      }
      case 'hot_factors': {
        const maxFactors = Math.max(5, Math.min(12, item.h + 1))
        return <FactorsWidget maxItems={maxFactors} />
      }
      case 'forecast_summary':
        return <ForecastWidget />
      case 'research_tools': {
        const compactBar = breakpoint === 'desktop' && item.h <= 2 && item.w >= 8
        return <ResearchTools compactBar={compactBar} />
      }
      case 'watchlist':
        return <WatchlistHomeWidget maxItems={Math.max(4, item.h + 1)} />
      case 'portfolio':
        return <PortfolioHomeWidget maxItems={Math.max(3, item.h)} />
      case 'tasks':
        return <TasksHomeWidget maxItems={Math.max(4, item.h + 1)} />
    }
  }

  return (
    <section className={`home-page research-home home-overview${editing ? ' is-editing-board' : ''}`} aria-label="投研总览">
      <div className={`home-board-bar${editing ? ' is-editing' : ''}`}>
        {editing ? (
          <>
            <span className="home-board-hint">拖拽标题栏换位 · 拖右/底/右下角或点「半宽/通栏」「−/+」精细调尺寸</span>
            <div className="home-board-actions">
              <button
                type="button"
                className={`home-board-btn${drawerOpen ? ' is-active' : ''}`}
                aria-expanded={drawerOpen}
                onClick={() => {
                  setDrawerOpen((open) => !open)
                  setPresetMenuOpen(false)
                }}
              >
                + 添加模块{hiddenWidgets.length > 0 ? ` (${hiddenWidgets.length})` : ''}
              </button>

              <div className="home-preset-wrap">
                <button
                  type="button"
                  className={`home-board-btn${presetMenuOpen ? ' is-active' : ''}`}
                  aria-expanded={presetMenuOpen}
                  onClick={() => {
                    setPresetMenuOpen((open) => !open)
                    setDrawerOpen(false)
                  }}
                >
                  预设模板 ▾
                </button>
                {presetMenuOpen && (
                  <div className="home-preset-menu" role="menu" aria-label="首页预设模板">
                    {HOME_LAYOUT_PRESETS.map((preset) => (
                      <button
                        key={preset.id}
                        type="button"
                        role="menuitem"
                        className={activePresetId === preset.id ? 'is-active' : ''}
                        onClick={() => handleSelectPreset(preset.id)}
                      >
                        <strong>{preset.name}</strong>
                        <small>{preset.description}</small>
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <button type="button" className="home-board-btn" onClick={handleReset}>
                恢复默认
              </button>
              <button type="button" className="home-board-btn" onClick={cancelEditing}>
                取消
              </button>
              <button type="button" className="home-board-btn is-primary" onClick={handleSave}>
                保存布局
              </button>
            </div>
          </>
        ) : (
          <>
            <div className="home-board-meta">
              <span className="home-board-eyebrow">投研工作台</span>
              <span className="home-board-pill">{activePresetName}</span>
              <span className="home-board-count">{visibleIds.size} 个模块</span>
            </div>
            <div className="home-board-actions home-board-actions-right">
              {notice && (
                <span className="home-board-notice" role="status">
                  {notice}
                </span>
              )}
              <button type="button" className="home-board-btn home-customize-btn" onClick={startEditing}>
                ⊞ 自定义布局
              </button>
            </div>
          </>
        )}
      </div>

      {editing && drawerOpen && (
        <div className="home-module-drawer" aria-label="可添加模块列表">
          <div className="home-module-drawer-head">
            <div>
              <strong>工作台模块管理（已显示 {visibleIds.size}/{allWidgets.length}）</strong>
              <small>一键添加或移除模块，未添加项支持随时加入看板</small>
            </div>
            <button type="button" onClick={() => setDrawerOpen(false)} aria-label="关闭模块选择">
              收起
            </button>
          </div>
          <div className="home-module-grid">
            {allWidgets.map((widget) => {
              const shown = visibleIds.has(widget.id)
              return (
                <div key={widget.id} className={`home-module-option${shown ? ' is-added' : ''}`}>
                  <div>
                    <span className="home-module-title-row">
                      <strong>{widget.title}</strong>
                      <em>{widget.category === 'personal' ? '个人' : '核心'}</em>
                    </span>
                    <small>{widget.description}</small>
                  </div>
                  {shown ? (
                    <button
                      type="button"
                      className="is-remove"
                      disabled={!canRemoveAny}
                      onClick={() => handleRemoveWidget(widget.id)}
                    >
                      已添加 · 移除
                    </button>
                  ) : (
                    <button type="button" onClick={() => handleAddWidget(widget.id)}>
                      + 添加
                    </button>
                  )}
                </div>
              )
            })}
          </div>
        </div>
      )}

      <HomeFlexibleGrid
        config={activeConfig}
        breakpoint={breakpoint}
        editing={editing}
        renderWidget={renderWidget}
        onApplyLayout={(layout) => setDraftConfig((prev) => applyBreakpointLayout(prev ?? savedConfig, breakpoint, layout))}
        onRemove={handleRemoveWidget}
        onQuickResize={handleQuickResize}
      />
    </section>
  )
}
