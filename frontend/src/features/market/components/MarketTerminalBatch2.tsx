import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import ReactECharts from '@/components/ECharts'
import { fetchAllFactors, fetchMarketPanel, fetchReturnsCalendar } from '@/api/market'
import { fetchCreditSpreadOverview } from '@/api/creditSpread'
import { fetchFuturesTrend } from '@/api/futures'
import { fetchTreasurySpread } from '@/api/treasury'
import { getPortfolio, listPortfolios } from '@/api/portfolio'
import { Skeleton } from '@/components/ui'
import type { CompareSymbolKey } from './MarketTerminalBatch1'

const CATEGORY_LABELS: Record<string, string> = {
  ALL: '全部分类',
  MACRO: '宏观经济',
  POLICY: '政策监管',
  LIQUIDITY: '资金流动',
  CREDIT: '信用风险',
  MARKET: '市场交易',
  GLOBAL: '海外市场',
  SENTIMENT: '市场情绪',
}

/* ── 1. 底部 Dock：全量因子筛选器（Screener） ─────────────────────── */

export function FactorScreenerPane({
  pinnedFactorId,
  onPinFactor,
  onOpenFactor,
}: {
  pinnedFactorId: number | null
  onPinFactor: (id: number, name: string) => void
  onOpenFactor: (id: number) => void
}) {
  const [category, setCategory] = useState('ALL')
  const [direction, setDirection] = useState<'ALL' | '利多' | '利空'>('ALL')
  const [keyword, setKeyword] = useState('')

  const factorsQ = useQuery({
    queryKey: ['market-terminal', 'all-factors'],
    queryFn: fetchAllFactors,
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  const filtered = useMemo(() => {
    const q = keyword.trim().toLowerCase()
    return (factorsQ.data?.factors ?? [])
      .filter((f) => {
        if (category !== 'ALL' && f.category !== category) return false
        if (direction !== 'ALL' && f.current_direction !== direction) return false
        if (q && !f.name.toLowerCase().includes(q) && !f.code.toLowerCase().includes(q)) return false
        return true
      })
      .sort((a, b) => (b.activity_7d ?? 0) - (a.activity_7d ?? 0))
  }, [factorsQ.data, category, direction, keyword])

  if (factorsQ.isLoading) return <div className="tv-chart-skeleton"><Skeleton height="150px" variant="rectangular" /></div>

  return (
    <div className="tv-screener-pane">
      <div className="tv-screener-bar">
        <input
          type="text"
          className="tv-screener-input"
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          placeholder="搜索因子名称或代码..."
        />
        <select
          className="tv-tool-select"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          aria-label="按分类筛选因子"
        >
          {Object.entries(CATEGORY_LABELS).map(([k, label]) => (
            <option key={k} value={k}>{label}</option>
          ))}
        </select>
        <div className="tv-mini-tabs">
          {(['ALL', '利多', '利空'] as const).map((dir) => (
            <button
              key={dir}
              type="button"
              className={direction === dir ? 'active' : ''}
              onClick={() => setDirection(dir)}
            >
              {dir === 'ALL' ? '全部方向' : dir}
            </button>
          ))}
        </div>
        <span className="tv-screener-count">共 {filtered.length} 个因子</span>
      </div>

      {filtered.length === 0 ? (
        <div className="tv-empty-state">无匹配因子</div>
      ) : (
        <div className="tv-table-wrap">
          <table className="tv-table">
            <thead>
              <tr>
                <th>因子</th>
                <th>分类</th>
                <th>方向</th>
                <th>热度</th>
                <th>近30日提及</th>
                <th>7日活跃</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {filtered.slice(0, 15).map((f) => {
                const numId = typeof f.id === 'number' ? f.id : Number(f.id)
                const isPinned = Number.isFinite(numId) && pinnedFactorId === numId
                return (
                  <tr
                    key={String(f.id)}
                    className={isPinned ? 'is-active' : ''}
                    onClick={() => {
                      if (Number.isFinite(numId)) onPinFactor(numId, f.name)
                    }}
                  >
                    <td><b>{f.name}</b></td>
                    <td>{CATEGORY_LABELS[f.category] || f.category}</td>
                    <td className={f.current_direction === '利多' ? 'is-up' : f.current_direction === '利空' ? 'is-down' : ''}>
                      {f.current_direction}
                    </td>
                    <td>{f.heat_level}</td>
                    <td>{f.recent_news_count ?? f.news_count}</td>
                    <td>{(f.activity_7d ?? 0).toFixed(2)}</td>
                    <td>
                      {Number.isFinite(numId) && (
                        <button
                          type="button"
                          className="tv-inline-action-btn"
                          onClick={(e) => {
                            e.stopPropagation()
                            onOpenFactor(numId)
                          }}
                        >
                          详情 ↗
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

/* ── 2. 底部 Dock：我的组合明细与风险诊断 ────────────────────────── */

export function PortfolioDockPane() {
  const [selectedId, setSelectedId] = useState<string>('')

  const listQ = useQuery({
    queryKey: ['market-terminal', 'portfolios-dock'],
    queryFn: () => listPortfolios({ page: 1, pageSize: 10 }),
    staleTime: 2 * 60 * 1000,
    retry: false,
  })
  const portfolios = listQ.data?.items ?? []
  const activeId = selectedId || (portfolios[0] ? String(portfolios[0].id) : '')

  const detailQ = useQuery({
    queryKey: ['market-terminal', 'portfolio-dock-detail', activeId],
    queryFn: () => getPortfolio(activeId),
    enabled: Boolean(activeId),
    staleTime: 2 * 60 * 1000,
    retry: false,
  })

  if (listQ.isLoading) return <div className="tv-chart-skeleton"><Skeleton height="140px" variant="rectangular" /></div>
  if (portfolios.length === 0) {
    return (
      <div className="tv-empty-state">
        暂无研究组合 <Link to="/portfolio">前往创建 ↗</Link>
      </div>
    )
  }

  const detail = detailQ.data
  const metrics = detail?.metrics

  return (
    <div className="tv-portfolio-dock">
      <div className="tv-portfolio-dock-head">
        <div className="tv-mini-tabs">
          {portfolios.slice(0, 5).map((p) => (
            <button
              key={String(p.id)}
              type="button"
              className={String(p.id) === activeId ? 'active' : ''}
              onClick={() => setSelectedId(String(p.id))}
            >
              {p.name}
            </button>
          ))}
        </div>
        {detail && (
          <div className="tv-dock-kpis">
            <span>久期 <b>{metrics?.weighted_duration != null ? `${metrics.weighted_duration.toFixed(2)}Y` : '—'}</b></span>
            <span>目标 <b>{detail.target_duration != null ? `${detail.target_duration}Y` : '—'}</b></span>
            <span>仓位 <b>{(detail.invested_weight ?? 0).toFixed(0)}%</b></span>
            <span>加权收益 <b>{metrics?.weighted_yield != null ? `${metrics.weighted_yield.toFixed(2)}%` : '—'}</b></span>
          </div>
        )}
        <Link to={activeId ? `/portfolio/${activeId}` : '/portfolio'} className="tv-review-link">
          编辑组合 ↗
        </Link>
      </div>

      {metrics && metrics.risk_items.length > 0 && (
        <div className="tv-dock-risks">
          {metrics.risk_items.slice(0, 3).map((r) => (
            <span key={r.code} className="tv-risk-chip" title={r.detail}>
              ⚠ {r.title}
            </span>
          ))}
        </div>
      )}

      {detailQ.isLoading ? (
        <div className="tv-chart-skeleton"><Skeleton height="110px" variant="rectangular" /></div>
      ) : (detail?.holdings ?? []).length === 0 ? (
        <div className="tv-empty-state">该组合暂无持仓明细</div>
      ) : (
        <div className="tv-table-wrap">
          <table className="tv-table">
            <thead>
              <tr>
                <th>债券名称</th>
                <th>代码</th>
                <th>类别</th>
                <th>权重</th>
                <th>久期</th>
                <th>收益率</th>
              </tr>
            </thead>
            <tbody>
              {(detail?.holdings ?? []).map((h) => (
                <tr key={String(h.id)}>
                  <td><b>{h.bond_name || '—'}</b></td>
                  <td>{h.bond_code || '—'}</td>
                  <td>{h.asset_category || '—'}</td>
                  <td>{h.weight_pct != null ? `${h.weight_pct.toFixed(1)}%` : '—'}</td>
                  <td>{h.duration_years != null ? `${h.duration_years.toFixed(2)}Y` : '—'}</td>
                  <td>{h.yield_pct != null ? `${h.yield_pct.toFixed(2)}%` : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

/* ── 3. 底部 Dock：收益日历热力图（CGB 10Y 月历） ────────────────── */

export function ReturnsCalendarPane({
  onOpenNews,
}: {
  onOpenNews: (newsId: number) => void
}) {
  const [cursor, setCursor] = useState(() => {
    const now = new Date()
    return new Date(now.getFullYear(), now.getMonth(), 1)
  })

  const year = cursor.getFullYear()
  const month = cursor.getMonth()
  const start = `${year}-${String(month + 1).padStart(2, '0')}-01`
  const lastDay = new Date(year, month + 1, 0).getDate()
  const end = `${year}-${String(month + 1).padStart(2, '0')}-${String(lastDay).padStart(2, '0')}`

  const calQ = useQuery({
    queryKey: ['market-terminal', 'returns-cal', start, end],
    queryFn: () => fetchReturnsCalendar({ start, end }),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  const firstWeekday = (new Date(year, month, 1).getDay() + 6) % 7
  const cells: Array<number | null> = [
    ...Array.from({ length: firstWeekday }, () => null),
    ...Array.from({ length: lastDay }, (_, i) => i + 1),
  ]

  const yieldsByDate = calQ.data?.yields_by_date ?? {}
  const newsByDate = calQ.data?.news_by_date ?? {}

  return (
    <div className="tv-cal-pane">
      <div className="tv-cal-head">
        <div className="tv-mini-tabs">
          <button type="button" onClick={() => setCursor(new Date(year, month - 1, 1))}>‹ 上月</button>
          <span className="tv-cal-title">{year}年{month + 1}月</span>
          <button type="button" onClick={() => setCursor(new Date(year, month + 1, 1))}>下月 ›</button>
        </div>
        <span className="tv-cal-legend">10Y 国债日变动 (bp) · 点击带事件日期可查看新闻</span>
        <Link to="/returns" className="tv-review-link">完整市场表现 ↗</Link>
      </div>

      {calQ.isLoading ? (
        <Skeleton height="160px" variant="rectangular" />
      ) : (
        <div className="tv-cal-grid">
          {['一', '二', '三', '四', '五', '六', '日'].map((w) => (
            <div key={w} className="tv-cal-weekday">{w}</div>
          ))}
          {cells.map((day, idx) => {
            if (day === null) return <div key={`e-${idx}`} className="tv-cal-cell is-empty" />
            const ds = `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`
            const y10 = yieldsByDate[ds]?.['10Y'] || yieldsByDate[ds]?.['10年']
            const news = newsByDate[ds] ?? []
            const bp = y10?.diff_bp ?? null
            const tone = bp === null || bp === 0 ? 'flat' : bp > 0 ? 'up' : 'down'
            return (
              <button
                key={ds}
                type="button"
                className={`tv-cal-cell tone-${tone}${news.length ? ' has-news' : ''}`}
                disabled={!news.length}
                onClick={() => news[0] && onOpenNews(news[0].id)}
                title={news[0] ? `${ds}：${news[0].title}` : ds}
              >
                <span className="tv-cal-day">{day}</span>
                {bp !== null && (
                  <strong className={`tone-${tone}`}>
                    {bp > 0 ? '+' : ''}{bp.toFixed(1)}
                  </strong>
                )}
                {news.length > 0 && <i className="tv-cal-dot" />}
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}

/* ── 4. 双图分屏副图（Split View） ───────────────────────────────── */

const SPLIT_CHOICES: Array<{ key: Exclude<CompareSymbolKey, ''>; label: string; unit: string; color: string }> = [
  { key: 'ust:10Y', label: '美债 10Y 收益率', unit: '%', color: '#7dcfff' },
  { key: 'cgb:10Y', label: '中国国债 10Y 收益率', unit: '%', color: '#65c9b2' },
  { key: 'cgb:30Y', label: '中国国债 30Y 收益率', unit: '%', color: '#c792ea' },
  { key: 'credit:10Y', label: '信用利差 10Y', unit: 'bp', color: '#e7b66f' },
  { key: 'futures:T', label: '国债期货 T 多空比', unit: '', color: '#f7768e' },
]

export function SplitCompareChartPane({
  symbol,
  onChangeSymbol,
  onClose,
}: {
  symbol: Exclude<CompareSymbolKey, ''>
  onChangeSymbol: (next: Exclude<CompareSymbolKey, ''>) => void
  onClose: () => void
}) {
  const choice = SPLIT_CHOICES.find((c) => c.key === symbol) ?? SPLIT_CHOICES[0]

  const cgbQ = useQuery({
    queryKey: ['market-split', 'cgb'],
    queryFn: fetchMarketPanel,
    enabled: symbol === 'cgb:10Y' || symbol === 'cgb:30Y',
    staleTime: 5 * 60 * 1000,
  })
  const creditQ = useQuery({
    queryKey: ['market-split', 'credit-10Y'],
    queryFn: () => fetchCreditSpreadOverview('10Y'),
    enabled: symbol === 'credit:10Y',
    staleTime: 5 * 60 * 1000,
  })
  const futuresQ = useQuery({
    queryKey: ['market-split', 'futures-T'],
    queryFn: () => fetchFuturesTrend('T', 60),
    enabled: symbol === 'futures:T',
    staleTime: 5 * 60 * 1000,
  })
  const ustQ = useQuery({
    queryKey: ['market-split', 'ust-10Y'],
    queryFn: () => fetchTreasurySpread('10Y'),
    enabled: symbol === 'ust:10Y',
    staleTime: 5 * 60 * 1000,
  })

  const seriesData = useMemo(() => {
    if (symbol === 'cgb:10Y' || symbol === 'cgb:30Y') {
      const term = symbol === 'cgb:30Y' ? '30Y' : '10Y'
      const item = cgbQ.data?.yields.items.find((r) => r.period === term)
      return item ? { dates: item.sparkline.dates.slice(-60), values: item.sparkline.values.slice(-60) } : null
    }
    if (symbol === 'credit:10Y') {
      const s = (creditQ.data?.series ?? []).slice(-60)
      return s.length ? { dates: s.map((p) => p.date), values: s.map((p) => p.spread_bp) } : null
    }
    if (symbol === 'futures:T') {
      const s = (futuresQ.data?.series ?? []).slice(-60)
      return s.length ? { dates: s.map((p) => p.date), values: s.map((p) => p.ratio) } : null
    }
    const s = (ustQ.data?.series ?? []).slice(-60)
    return s.length ? { dates: s.map((p) => p.date), values: s.map((p) => p.us) } : null
  }, [symbol, cgbQ.data, creditQ.data, futuresQ.data, ustQ.data])

  const option = useMemo(() => {
    if (!seriesData || seriesData.dates.length < 2) return null
    return {
      animationDuration: 220,
      tooltip: {
        trigger: 'axis',
        confine: true,
        backgroundColor: 'rgba(20, 20, 24, 0.96)',
        borderColor: '#363740',
        textStyle: { color: '#f0f0f2', fontSize: 11 },
      },
      grid: { left: 10, right: 54, top: 14, bottom: 26 },
      xAxis: {
        type: 'category',
        data: seriesData.dates,
        boundaryGap: false,
        axisLine: { lineStyle: { color: '#26272e' } },
        axisTick: { show: false },
        axisLabel: { color: '#7c7e88', fontSize: 10, hideOverlap: true },
      },
      yAxis: {
        type: 'value',
        position: 'right',
        scale: true,
        splitNumber: 4,
        axisLabel: {
          color: '#7c7e88',
          fontSize: 10,
          formatter: (v: number) => (choice.unit === '%' ? `${v.toFixed(2)}%` : `${v}${choice.unit}`),
        },
        axisTick: { show: false },
        axisLine: { show: true, lineStyle: { color: '#26272e' } },
        splitLine: { lineStyle: { color: '#1b1c22' } },
      },
      series: [
        {
          name: choice.label,
          type: 'line',
          smooth: 0.12,
          showSymbol: false,
          data: seriesData.values,
          lineStyle: { color: choice.color, width: 1.8 },
          itemStyle: { color: choice.color },
        },
      ],
    }
  }, [seriesData, choice])

  const latestVal = seriesData?.values.filter((v): v is number => v != null).slice(-1)[0]

  return (
    <div className="tv-split-pane">
      <div className="tv-split-head">
        <select
          className="tv-tool-select"
          value={symbol}
          onChange={(e) => onChangeSymbol(e.target.value as Exclude<CompareSymbolKey, ''>)}
          aria-label="选择分屏对照品种"
        >
          {SPLIT_CHOICES.map((c) => (
            <option key={c.key} value={c.key}>{c.label}</option>
          ))}
        </select>
        {latestVal !== undefined && (
          <strong className="tv-split-val">
            {choice.unit === '%' ? `${latestVal.toFixed(3)}%` : choice.unit ? `${latestVal.toFixed(1)}${choice.unit}` : latestVal.toFixed(3)}
          </strong>
        )}
        <button type="button" className="tv-subpane-close" onClick={onClose} aria-label="关闭分屏">
          ×
        </button>
      </div>
      {option ? (
        <ReactECharts opts={{ renderer: 'svg' }} option={option} style={{ height: 350 }} />
      ) : (
        <div className="tv-chart-skeleton"><Skeleton height="340px" variant="rectangular" /></div>
      )}
    </div>
  )
}
