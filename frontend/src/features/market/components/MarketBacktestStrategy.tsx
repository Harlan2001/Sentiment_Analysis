import { useMemo, useState, type FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import ReactECharts from '@/components/ECharts'
import { createStrategyConversation, getStrategyConversations, type StrategyConversationSummary } from '@/api/strategy'
import { Skeleton } from '@/components/ui'
import { STRATEGY_GENERATION_ENABLED } from '@/config/routes'
import type { BacktestOverviewItem, BacktestOverviewResponse } from '@/types'
import type { SingleAssetScope } from './MarketAssetResearchView'

const BT_CHART_OPTS = { renderer: 'svg' as const }
const BT_HIST_STYLE = { height: 176 }
const BT_DONUT_STYLE = { height: 150 }
const BT_TOP_STYLE = { height: 176 }

const MODE_LABELS: Record<string, string> = {
  bar: 'K线',
  tick: 'Tick',
  factor: '因子',
}

const ASSET_PROMPT_HINTS: Record<SingleAssetScope, string> = {
  cgb: '例如：10Y 国债收益率跌破 20 日均线且流动性因子利多时做多国债',
  credit: '例如：信用利差处于历史 75% 分位以上且情绪转暖时逢低配置',
  futures: '例如：国债期货 T 合约前20会员多空比站上 1.05 且趋势上行时顺势做多',
  ust: '例如：中美10Y利差收窄且美债收益率见顶回落时加仓久期',
}

function pct(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return `${(value * 100).toFixed(digits)}%`
}

function bp(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return `${value > 0 ? '+' : ''}${value.toFixed(2)}bp`
}

/* ── 1. 底部 Dock：事件研究完整面板（来自 /backtest） ────────────────── */

export function TerminalBacktestPane({
  data,
  holding,
  onChangeHolding,
  isLoading,
  isError,
  onRetry,
  onOpenFactor,
}: {
  data?: BacktestOverviewResponse
  holding: 1 | 5 | 20
  onChangeHolding: (next: 1 | 5 | 20) => void
  isLoading: boolean
  isError: boolean
  onRetry: () => void
  onOpenFactor: (factorId: number) => void
}) {
  const [search, setSearch] = useState('')
  const [onlySufficient, setOnlySufficient] = useState(true)
  const [page, setPage] = useState(1)
  const [sideChartMode, setSideChartMode] = useState<'top' | 'tiers'>('top')
  const PAGE_SIZE = 10

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return (data?.items ?? []).filter((item) => {
      if (onlySufficient && !item.sufficient) return false
      if (q && !(item.factor_name || '').toLowerCase().includes(q) && !item.factor_code.toLowerCase().includes(q)) {
        return false
      }
      return true
    })
  }, [data, onlySufficient, search])

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages)
  const paged = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  // 1) 命中率分布直方图（5% 分箱 + 平均基准虚线）
  const histOption = useMemo(() => {
    const rates = filtered.map((i) => i.hit_rate).filter((v): v is number => v !== null)
    if (!rates.length) return null
    const buckets = new Map<string, number>()
    for (const rate of rates) {
      const lower = Math.floor(rate * 20) / 20
      const key = `${(lower * 100).toFixed(0)}%`
      buckets.set(key, (buckets.get(key) ?? 0) + 1)
    }
    const entries = [...buckets.entries()].sort((a, b) => parseFloat(a[0]) - parseFloat(b[0]))
    const base = data?.summary?.avg_base ?? null
    return {
      animation: false,
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        confine: true,
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
      },
      grid: { left: 36, right: 16, top: 18, bottom: 24 },
      xAxis: {
        type: 'category',
        data: entries.map((e) => e[0]),
        axisLabel: { color: 'var(--text-muted)', fontSize: 12 },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        axisLabel: { color: 'var(--text-muted)', fontSize: 12 },
        splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
      },
      series: [
        {
          name: '因子数',
          type: 'bar',
          barMaxWidth: 32,
          data: entries.map((e) => e[1]),
          itemStyle: { color: 'var(--chart-1)', borderRadius: [3, 3, 0, 0] },
          markLine:
            base !== null
              ? {
                  silent: true,
                  symbol: 'none',
                  data: [{ xAxis: `${((Math.floor(base * 20) / 20) * 100).toFixed(0)}%` }],
                  lineStyle: { color: 'var(--sem-up)', type: 'dashed', width: 1.5 },
                  label: { show: true, formatter: '平均基准', color: 'var(--sem-up)', fontSize: 12 },
                }
              : undefined,
        },
      ],
    }
  }, [filtered, data?.summary?.avg_base])

  // 2) 相对基准分布环形图
  const donutOption = useMemo(() => {
    const summary = data?.summary
    if (!summary || !summary.sufficient) return null
    const above = summary.above_base
    const below = Math.max(summary.sufficient - above, 0)
    return {
      animation: false,
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'item',
        confine: true,
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
        formatter: '{b}: {c} 个 ({d}%)',
      },
      legend: {
        bottom: 0,
        icon: 'roundRect',
        itemWidth: 9,
        itemHeight: 6,
        textStyle: { color: 'var(--text-secondary)', fontSize: 12 },
      },
      series: [
        {
          type: 'pie',
          radius: ['48%', '70%'],
          center: ['50%', '42%'],
          label: { show: false },
          data: [
            { value: above, name: '高于基准', itemStyle: { color: 'var(--sem-up)' } },
            { value: below, name: '低于基准', itemStyle: { color: 'var(--chart-2)' } },
          ],
        },
      ],
    }
  }, [data?.summary])

  // 3) 样本量 Top 10 横向柱图
  const topSamplesOption = useMemo(() => {
    const top = [...(data?.items ?? [])].sort((a, b) => b.sample_size - a.sample_size).slice(0, 8)
    if (!top.length) return null
    return {
      animation: false,
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        confine: true,
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
      },
      grid: { left: 78, right: 28, top: 6, bottom: 10 },
      xAxis: {
        type: 'value',
        axisLabel: { color: 'var(--text-muted)', fontSize: 12 },
        splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
      },
      yAxis: {
        type: 'category',
        inverse: true,
        data: top.map((i) => (i.factor_name || i.factor_code).slice(0, 7)),
        axisLabel: { color: 'var(--text-secondary)', fontSize: 12 },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      series: [
        {
          name: '样本数',
          type: 'bar',
          barMaxWidth: 10,
          data: top.map((i) => i.sample_size),
          itemStyle: { color: 'var(--chart-1)', borderRadius: [0, 3, 3, 0] },
          label: { show: true, position: 'right', color: 'var(--text-secondary)', fontSize: 12 },
        },
      ],
    }
  }, [data?.items])

  // 命中率三档分布
  const tierStats = useMemo(() => {
    const rates = (data?.items ?? []).map((i) => i.hit_rate).filter((v): v is number => v !== null)
    const total = rates.length
    return {
      total,
      rows: [
        { label: '< 50%', count: rates.filter((r) => r < 0.5).length, color: 'var(--chart-2)' },
        { label: '50–60%', count: rates.filter((r) => r >= 0.5 && r < 0.6).length, color: 'var(--text-muted)' },
        { label: '≥ 60%', count: rates.filter((r) => r >= 0.6).length, color: 'var(--sem-up)' },
      ],
    }
  }, [data?.items])

  if (isLoading) {
    return (
      <div className="tv-chart-skeleton">
        <Skeleton height="180px" variant="rectangular" />
      </div>
    )
  }
  if (isError) {
    return (
      <div className="tv-empty-state">
        事件研究数据加载失败{' '}
        <button type="button" onClick={onRetry}>
          重试
        </button>
      </div>
    )
  }
  if (!data || !data.items.length) {
    return <div className="tv-empty-state">暂无事件研究结果</div>
  }

  const summary = data.summary

  return (
    <div className="tv-bt-pane">
      {/* 顶部控制栏 */}
      <div className="tv-screener-bar">
        <div className="tv-mini-tabs">
          {([1, 5, 20] as const).map((h) => (
            <button
              key={h}
              type="button"
              className={holding === h ? 'active' : ''}
              onClick={() => {
                onChangeHolding(h)
                setPage(1)
              }}
            >
              持有 T+{h}
            </button>
          ))}
        </div>
        <input
          type="text"
          className="tv-screener-input"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value)
            setPage(1)
          }}
          placeholder="搜索因子名称或代码..."
        />
        <button
          type="button"
          className={'tv-inline-action-btn' + (onlySufficient ? ' active' : '')}
          onClick={() => {
            setOnlySufficient((v) => !v)
            setPage(1)
          }}
        >
          {onlySufficient ? `仅样本充足 (≥${data.min_samples})` : '显示全部样本'}
        </button>
        <span className="tv-screener-count">共 {filtered.length} 个因子</span>
      </div>

      {/* 5 项汇总 KPI */}
      <div className="tv-forecast-review-grid">
        <div className="tv-review-stat">
          <span>覆盖因子</span>
          <strong>{summary?.factors ?? 0}</strong>
        </div>
        <div className="tv-review-stat">
          <span>累计样本</span>
          <strong>{(summary?.total_samples ?? 0).toLocaleString('zh-CN')}</strong>
        </div>
        <div className="tv-review-stat">
          <span>平均命中率</span>
          <strong>{pct(summary?.avg_hit_rate)}</strong>
        </div>
        <div className="tv-review-stat">
          <span>平均多数类基准</span>
          <strong>{pct(summary?.avg_base)}</strong>
        </div>
        <div className="tv-review-stat">
          <span>样本充足 (≥{data.min_samples})</span>
          <strong>{summary?.sufficient ?? 0} 个</strong>
        </div>
        <div className="tv-review-stat">
          <span>高于基准因子</span>
          <strong className="tone-up">
            {summary?.above_base ?? 0} / {summary?.sufficient ?? 0}
          </strong>
        </div>
      </div>

      {/* 3 格可视化图表区 */}
      <div className="tv-bt-charts-grid">
        <div className="tv-pf-insight-box">
          <div className="tv-pf-box-head">
            <strong>命中率分布（T+{holding}）</strong>
            <small>5% 分箱 · 虚线为平均基准</small>
          </div>
          {histOption ? (
            <ReactECharts opts={BT_CHART_OPTS} option={histOption} notMerge={true} style={BT_HIST_STYLE} />
          ) : (
            <p className="tv-method-copy">暂无有效分布数据</p>
          )}
        </div>

        <div className="tv-pf-insight-box">
          <div className="tv-pf-box-head">
            <strong>相对基准分布</strong>
            <small>样本充足因子</small>
          </div>
          {donutOption ? (
            <>
              <ReactECharts opts={BT_CHART_OPTS} option={donutOption} notMerge={true} style={BT_DONUT_STYLE} />
              <p className="tv-review-footnote" style={{ textAlign: 'center', marginTop: 2 }}>
                {summary.sufficient} 个充足因子中，{summary.above_base} 个高于其基准
              </p>
            </>
          ) : (
            <p className="tv-method-copy">暂无充足样本</p>
          )}
        </div>

        <div className="tv-pf-insight-box">
          <div className="tv-pf-box-head">
            <strong>{sideChartMode === 'top' ? '样本量 Top 8' : `T+${holding} 命中率分档`}</strong>
            <div className="tv-mini-tabs">
              <button
                type="button"
                className={sideChartMode === 'top' ? 'active' : ''}
                onClick={() => setSideChartMode('top')}
              >
                样本榜
              </button>
              <button
                type="button"
                className={sideChartMode === 'tiers' ? 'active' : ''}
                onClick={() => setSideChartMode('tiers')}
              >
                分档
              </button>
            </div>
          </div>
          {sideChartMode === 'top' ? (
            topSamplesOption ? (
              <ReactECharts opts={BT_CHART_OPTS} option={topSamplesOption} notMerge={true} style={BT_TOP_STYLE} />
            ) : (
              <p className="tv-method-copy">暂无数据</p>
            )
          ) : tierStats.total === 0 ? (
            <p className="tv-method-copy">暂无分档数据</p>
          ) : (
            <ul className="tv-pf-alloc-bars" style={{ marginTop: 14 }}>
              {tierStats.rows.map((r) => (
                <li key={r.label}>
                  <span>{r.label}</span>
                  <div className="tv-pf-alloc-track">
                    <i
                      style={{
                        width: `${Math.round((r.count / tierStats.total) * 100)}%`,
                        background: r.color,
                      }}
                    />
                  </div>
                  <b>{r.count}</b>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* 完整分页明细表 */}
      {filtered.length === 0 ? (
        <div className="tv-empty-state">无匹配因子</div>
      ) : (
        <>
          <div className="tv-table-wrap">
            <table className="tv-table">
              <thead>
                <tr>
                  <th>因子</th>
                  <th>样本数</th>
                  <th>命中率 / 多数基准</th>
                  <th>超额基准</th>
                  <th>T+{holding} 均值变动</th>
                  <th>中位变动</th>
                </tr>
              </thead>
              <tbody>
                {paged.map((item: BacktestOverviewItem) => {
                  const insufficient = item.sample_size < data.min_samples
                  return (
                    <tr key={item.factor_code} onClick={() => item.factor_id && onOpenFactor(item.factor_id)}>
                      <td>
                        <b>{item.factor_name || item.factor_code}</b>
                        <small style={{ display: 'block', fontSize: 12.5, opacity: 0.8 }}>{item.factor_code}</small>
                      </td>
                      <td>
                        {item.sample_size}
                        {insufficient && <small style={{ marginLeft: 4 }}>偏少</small>}
                      </td>
                      <td>
                        {insufficient ? '样本不足' : pct(item.hit_rate)}
                        <small> / 基准 {pct(item.majority_base)}</small>
                      </td>
                      <td className={item.delta != null && item.delta >= 0 ? 'is-up' : 'is-down'}>
                        {item.delta != null ? `${item.delta >= 0 ? '+' : ''}${(item.delta * 100).toFixed(1)}pt` : '—'}
                      </td>
                      <td
                        className={
                          item.avg_move_bp != null && item.avg_move_bp > 0
                            ? 'is-up'
                            : item.avg_move_bp != null && item.avg_move_bp < 0
                              ? 'is-down'
                              : ''
                        }
                      >
                        {bp(item.avg_move_bp)}
                      </td>
                      <td>{bp(item.median_move_bp)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {totalPages > 1 && (
            <div className="tv-pager">
              <span>
                第 {safePage} / {totalPages} 页 · 共 {filtered.length} 个因子
              </span>
              <div className="tv-pager-btns">
                <button type="button" disabled={safePage <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
                  ‹ 上一页
                </button>
                <button
                  type="button"
                  disabled={safePage >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                >
                  下一页 ›
                </button>
              </div>
            </div>
          )}
        </>
      )}

      <p className="tv-review-footnote">
        按交易日对齐，信号日 t 仅使用 t 及之前数据、市场反应从 t+1 起算；对照基准为多数类基准。
      </p>
    </div>
  )
}

/* ── 2. 底部 Dock：升级版策略库（搜索 / 状态结论筛选 / 一句话建策略） ── */

function strategyStatusBadge(summary?: StrategyConversationSummary): {
  text: string
  tone: 'pass' | 'warn' | 'fail' | 'info' | 'flat'
} {
  if (!summary) return { text: '新会话', tone: 'flat' }
  switch (summary.turn_status) {
    case 'pending_confirmation':
      return { text: '待确认', tone: 'warn' }
    case 'running':
      return { text: '生成中', tone: 'info' }
    case 'cancelled':
      return { text: '已放弃', tone: 'flat' }
    case 'failed':
      return { text: '失败', tone: 'fail' }
    case 'timed_out':
      return { text: '已超时', tone: 'fail' }
    case 'succeeded':
      switch (summary.verdict) {
        case 'passed':
          return { text: '验收通过', tone: 'pass' }
        case 'no_trade':
          return { text: '无成交 · 不合格', tone: 'warn' }
        case 'backtest_failed':
          return { text: '回测失败', tone: 'fail' }
        case 'backtest_error':
          return { text: '回测异常', tone: 'fail' }
        default:
          return { text: '已生成', tone: 'flat' }
      }
    default:
      return { text: '新会话', tone: 'flat' }
  }
}

export function TerminalStrategyDockPane({
  asset,
  onOpenStrategy,
}: {
  asset: SingleAssetScope
  onOpenStrategy: (id: number) => void
}) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [keyword, setKeyword] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | 'pending' | 'running' | 'succeeded' | 'failed'>('all')
  const [verdictFilter, setVerdictFilter] = useState<
    'all' | 'passed' | 'no_trade' | 'backtest_failed' | 'backtest_error'
  >('all')
  const [idea, setIdea] = useState('')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState('')

  const strategiesQ = useQuery({
    queryKey: ['market-terminal', 'strategies-dock'],
    queryFn: () => getStrategyConversations(50),
    staleTime: 2 * 60 * 1000,
    retry: false,
  })

  const allItems = strategiesQ.data?.items ?? []

  const filtered = useMemo(() => {
    const q = keyword.trim().toLowerCase()
    return allItems.filter((st) => {
      const s = st.summary
      if (
        q &&
        !(st.title || '').toLowerCase().includes(q) &&
        !(s?.instrument || st.instrument || '').toLowerCase().includes(q)
      ) {
        return false
      }
      if (statusFilter === 'pending' && s?.turn_status !== 'pending_confirmation') return false
      if (statusFilter === 'running' && s?.turn_status !== 'running') return false
      if (statusFilter === 'succeeded' && s?.turn_status !== 'succeeded') return false
      if (statusFilter === 'failed' && s?.turn_status !== 'failed' && s?.turn_status !== 'timed_out') return false
      if (verdictFilter !== 'all' && s?.verdict !== verdictFilter) return false
      return true
    })
  }, [allItems, keyword, statusFilter, verdictFilter])

  const handleQuickCreate = async (e: FormEvent) => {
    e.preventDefault()
    const trimmed = idea.trim()
    if (!trimmed || creating) return
    setCreating(true)
    setCreateError('')
    try {
      const created = await createStrategyConversation(trimmed)
      setIdea('')
      await queryClient.invalidateQueries({ queryKey: ['market-terminal', 'strategies-dock'] })
      navigate(`/strategy/prompt?id=${created.id}`)
    } catch (reason) {
      setCreateError(reason instanceof Error ? reason.message : '创建策略会话失败')
    } finally {
      setCreating(false)
    }
  }

  if (strategiesQ.isLoading) {
    return (
      <div className="tv-chart-skeleton">
        <Skeleton height="140px" variant="rectangular" />
      </div>
    )
  }

  return (
    <div className="tv-portfolio-dock">
      {/* 一句话快捷创建策略；关闭生成时保留历史策略列表。 */}
      {STRATEGY_GENERATION_ENABLED ? (
        <form className="tv-strategy-quick-form" onSubmit={(e) => void handleQuickCreate(e)}>
          <input
            type="text"
            value={idea}
            onChange={(e) => setIdea(e.target.value)}
            placeholder={ASSET_PROMPT_HINTS[asset]}
            aria-label="一句话输入策略想法"
          />
          <button type="submit" disabled={creating || !idea.trim()}>
            {creating ? '创建中…' : '一句话生成策略 →'}
          </button>
        </form>
      ) : (
        <div className="tv-review-warn" style={{ marginTop: 0 }}>
          策略生成功能暂未开放，以下为历史策略记录。
        </div>
      )}
      {createError && (
        <div className="tv-review-warn" style={{ marginTop: 0 }}>
          {createError}
        </div>
      )}

      {/* 搜索与状态/结论筛选 */}
      <div className="tv-screener-bar">
        <input
          type="text"
          className="tv-screener-input"
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          placeholder="搜索策略名称或标的..."
        />
        <select
          className="tv-tool-select"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}
          aria-label="按状态筛选策略"
        >
          <option value="all">全部状态</option>
          <option value="pending">待确认</option>
          <option value="running">生成中</option>
          <option value="succeeded">已完成</option>
          <option value="failed">失败 / 超时</option>
        </select>
        <select
          className="tv-tool-select"
          value={verdictFilter}
          onChange={(e) => setVerdictFilter(e.target.value as typeof verdictFilter)}
          aria-label="按验收结论筛选策略"
        >
          <option value="all">全部结论</option>
          <option value="passed">验收通过</option>
          <option value="no_trade">无成交</option>
          <option value="backtest_failed">回测失败</option>
          <option value="backtest_error">回测异常</option>
        </select>
        <span className="tv-screener-count">共 {filtered.length} 条</span>
        {STRATEGY_GENERATION_ENABLED && (
          <Link to="/strategy" className="tv-review-link">
            完整策略页 ↗
          </Link>
        )}
      </div>

      {filtered.length === 0 ? (
        <div className="tv-empty-state">
          {allItems.length === 0
            ? STRATEGY_GENERATION_ENABLED
              ? '暂无策略会话，可在上方输入一句话思路直接发起 AI 策略生成。'
              : '暂无历史策略记录。'
            : '没有符合当前筛选条件的策略。'}
        </div>
      ) : (
        <div className="tv-table-wrap">
          <table className="tv-table">
            <thead>
              <tr>
                <th>策略名称</th>
                <th>标的</th>
                <th>模式 / 周期</th>
                <th>年化收益</th>
                <th>成交数</th>
                <th>验收状态</th>
                <th>更新时间</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((st) => {
                const badge = strategyStatusBadge(st.summary)
                const modeText = [
                  MODE_LABELS[st.summary?.backtest_mode ?? ''] ?? st.summary?.backtest_mode,
                  st.summary?.candle_interval,
                ]
                  .filter(Boolean)
                  .join(' / ')
                return (
                  <tr key={st.id} onClick={() => onOpenStrategy(st.id)}>
                    <td>
                      <button
                        type="button"
                        className="tv-exposure-name"
                        style={{
                          border: 0,
                          background: 'transparent',
                          padding: 0,
                          cursor: 'pointer',
                          textAlign: 'left',
                        }}
                        onClick={(e) => {
                          e.stopPropagation()
                          onOpenStrategy(st.id)
                        }}
                      >
                        {st.title || '未命名策略'}
                      </button>
                    </td>
                    <td>{st.summary?.instrument || st.instrument || '—'}</td>
                    <td>{modeText || '—'}</td>
                    <td
                      className={
                        st.summary?.annual_return?.startsWith('-')
                          ? 'is-down'
                          : st.summary?.annual_return
                            ? 'is-up'
                            : ''
                      }
                    >
                      {st.summary?.annual_return || '—'}
                    </td>
                    <td>{st.summary?.trade_count ?? '—'}</td>
                    <td>
                      <span className={`tv-st-badge is-${badge.tone}`}>{badge.text}</span>
                    </td>
                    <td>{(st.updated_at || st.created_at || '').slice(0, 16)}</td>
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
