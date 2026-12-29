import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import ReactECharts from '@/components/ECharts'
import { fetchFactorDetail, fetchMacroData, fetchNewsById } from '@/api/market'
import {
  addWatchlistItem,
  createMonitoringRule,
  getWatchlistItems,
  listMonitoringRules,
  markResearchAlertRead,
  removeWatchlistItem,
  updateMonitoringRule,
  type MonitoringRule,
  type ResearchAlert,
  type WatchlistAssetType,
  type WatchlistItem,
  type WatchlistObjectType,
} from '@/api/watchlist'
import {
  calculatePortfolioRisk,
  getPortfolio,
  getPortfolioRunHistory,
  getResearchPortfolioContract,
  listPortfolios,
  runPortfolioScenario,
  type AssetScope as PortfolioAssetScope,
  type P6Position,
  type PortfolioDetail,
  type PortfolioPositionsContract,
  type PortfolioRunHistory,
  type ResearchRiskResult,
  type RiskCalculationResponse,
  type ScenarioRunResponse,
} from '@/api/portfolio'
import { Skeleton } from '@/components/ui'
import type { SingleAssetScope } from './MarketAssetResearchView'

const ASSET_TYPE_MAP: Record<SingleAssetScope, WatchlistAssetType> = {
  cgb: 'cn_gov_bond',
  credit: 'credit_bond',
  futures: 'cn_treasury_futures',
  ust: 'us_treasury',
}

const ASSET_TYPE_LABELS: Record<string, string> = {
  cn_gov_bond: '中国国债',
  credit_bond: '信用债',
  cn_treasury_futures: '国债期货',
  us_treasury: '美债',
}

const PORTFOLIO_SCOPE_MAP: Record<SingleAssetScope, PortfolioAssetScope> = {
  cgb: 'china_government_bond',
  credit: 'credit_bond',
  futures: 'china_government_bond_futures',
  ust: 'us_treasury',
}

const PORTFOLIO_SCOPE_LABELS: Record<PortfolioAssetScope, string> = {
  china_government_bond: '中国国债',
  credit_bond: '信用债',
  china_government_bond_futures: '国债期货',
  us_treasury: '美债',
}

const BOARD_HOLDING_KEYWORDS: Record<SingleAssetScope, string[]> = {
  cgb: ['国债', '利率', '政金', '国开', '农发', '口行'],
  credit: ['信用', '城投', '公司债', '企业债', '中票', '短融', '金融债', '二永'],
  futures: ['期货', 'TS', 'TF', 'T主力', 'TL'],
  ust: ['美债', '美元', '海外', 'US'],
}

const BOARD_DEFAULT_RISK_FACTOR: Record<SingleAssetScope, string> = {
  cgb: 'cny.government_yield',
  credit: 'cny.credit_spread',
  futures: 'cffex.futures_price',
  ust: 'usd.treasury_yield',
}

const OBJECT_TYPE_LABELS: Record<WatchlistObjectType, string> = {
  news: '新闻',
  event: '事件',
  factor: '因子',
  asset: '资产',
  instrument: '标的',
  macro_signal: '宏观',
}

const RISK_STATE_LABELS: Record<string, string> = {
  normal: '已计算',
  partial: '部分覆盖',
  degraded: '降级结果',
  not_calculable: '暂不可计算',
  not_applicable: '不适用',
  not_enabled: '未开放',
  failed: '计算失败',
}

const OP_LABELS: Record<string, string> = {
  gte: '≥',
  lte: '≤',
  gt: '>',
  lt: '<',
}

function formatShortTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value.slice(0, 16)
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

function formatSecondsCompact(seconds: number): string {
  if (seconds >= 86400 && seconds % 86400 === 0) return `${seconds / 86400}天`
  if (seconds >= 3600 && seconds % 3600 === 0) return `${seconds / 3600}小时`
  if (seconds >= 60 && seconds % 60 === 0) return `${seconds / 60}分`
  return `${seconds}秒`
}

function formatPct(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return `${value.toFixed(digits)}%`
}

function formatAmountShort(amount: number | null | undefined): string {
  if (amount === null || amount === undefined || !Number.isFinite(amount) || amount <= 0) return '—'
  if (amount >= 1e8) return `${(amount / 1e8).toFixed(2)}亿`
  if (amount >= 1e4) return `${(amount / 1e4).toFixed(0)}万`
  return amount.toLocaleString('zh-CN')
}

function formatYearsVal(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return `${value.toFixed(2)}Y`
}

function normalizeRiskLevel(level: string): { label: string; tone: 'high' | 'mid' | 'low' } {
  const low = (level || '').toLowerCase()
  if (low === 'high' || level === '高') return { label: '高风险', tone: 'high' }
  if (low === 'medium' || low === 'warning' || level === '中') return { label: '中风险', tone: 'mid' }
  if (low === 'low' || level === '低') return { label: '低风险', tone: 'low' }
  return { label: '提示', tone: 'low' }
}

function inferAssetScope(category: string): PortfolioAssetScope | null {
  const value = (category || '').toLowerCase()
  if (/期货|futures/.test(value)) return 'china_government_bond_futures'
  if (/美债|us\s*treasury/.test(value)) return 'us_treasury'
  if (/信用|credit/.test(value)) return 'credit_bond'
  if (/国债|government|利率/.test(value)) return 'china_government_bond'
  return null
}

function buildPortfolioContract(portfolio: PortfolioDetail): {
  contract: PortfolioPositionsContract | null
  missing: string[]
} {
  const mode = portfolio.portfolio_mode ?? 'target_allocation'
  const missing: string[] = []
  const positions = portfolio.holdings.flatMap<P6Position>((holding) => {
    const assetScope = holding.asset_scope ?? inferAssetScope(holding.asset_category)
    if (!assetScope) {
      missing.push(`${holding.bond_name}：缺少资产类型`)
      return []
    }
    const instrument = holding.instrument_id || holding.bond_code
    if (mode === 'target_allocation') {
      return [
        {
          id: holding.id,
          asset_scope: assetScope,
          instrument_id: instrument,
          position_direction: 'neutral_or_not_applicable' as const,
          original_currency: holding.original_currency || portfolio.base_currency || 'CNY',
          target_weight: holding.weight_pct,
          input_source: 'legacy_csv' as const,
          data_quality: 'insufficient' as const,
          version: portfolio.version,
        },
      ]
    }
    const direction = holding.position_direction
    const currency = holding.original_currency
    if (!holding.asset_scope) missing.push(`${holding.bond_name}：缺少正式资产类型`)
    if (!direction || direction === 'neutral_or_not_applicable') missing.push(`${holding.bond_name}：缺少多空方向`)
    if (!currency) missing.push(`${holding.bond_name}：缺少原始币种`)
    if (assetScope === 'china_government_bond_futures') {
      if (!holding.contract_count) missing.push(`${holding.bond_name}：缺少合约手数`)
      if (!/^(TS|TF|T|TL)\d{4}$/i.test(instrument)) missing.push(`${holding.bond_name}：必须使用具体期货合约`)
    } else if (!holding.quantity && !holding.face_value && !holding.market_value) {
      missing.push(`${holding.bond_name}：缺少数量、面值或假设市值`)
    }
    return [
      {
        id: holding.id,
        asset_scope: assetScope,
        instrument_id: instrument,
        position_direction: direction || 'neutral_or_not_applicable',
        original_currency: currency || 'CNY',
        quantity: holding.quantity,
        face_value: holding.face_value,
        market_value: holding.market_value,
        cost_basis: holding.cost_basis,
        contract_count: holding.contract_count,
        data_as_of: holding.data_as_of,
        input_source: 'manual' as const,
        data_quality: 'insufficient' as const,
        version: portfolio.version,
      },
    ]
  })
  if (mode === 'simulated_position' && missing.length) return { contract: null, missing }
  return {
    contract: {
      portfolio: {
        id: String(portfolio.id),
        mode,
        name: portfolio.name,
        base_currency: portfolio.base_currency || 'CNY',
        hypothetical_capital: portfolio.size_amount || null,
        as_of: `${portfolio.as_of_date}T00:00:00+08:00`,
        input_source: 'manual',
        version: portfolio.version,
      },
      positions,
    },
    missing,
  }
}

/* ── 1. 顶栏三合一预警弹窗（提醒已读 / 规则启停 / 快捷设预警） ──────────── */

export function TerminalAlertsPopover({
  asset,
  assetLabel,
  instrumentId,
  latestDisplay,
  unit,
  dataSource,
  alerts,
  onRefreshAlerts,
  onClose,
}: {
  asset: SingleAssetScope
  assetLabel: string
  instrumentId: string
  latestDisplay?: string
  unit?: string
  dataSource?: string
  alerts: ResearchAlert[]
  onRefreshAlerts: () => void
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<'alerts' | 'rules' | 'create'>('alerts')
  const [alertOp, setAlertOp] = useState<'gte' | 'lte'>('gte')
  const [alertThreshold, setAlertThreshold] = useState('')
  const [saving, setSaving] = useState(false)
  const [busyId, setBusyId] = useState('')
  const [feedback, setFeedback] = useState('')

  const rulesQ = useQuery({
    queryKey: ['market-terminal', 'monitoring-rules'],
    queryFn: listMonitoringRules,
    enabled: tab === 'rules',
    staleTime: 60 * 1000,
    retry: false,
  })

  const currentAssetType = ASSET_TYPE_MAP[asset]
  const unreadCount = alerts.filter((a) => !a.read_at && a.status !== 'read').length

  const sortedRules = useMemo(() => {
    const raw = rulesQ.data?.items ?? []
    return [...raw].sort((a, b) => {
      const aMatch = a.asset_type === currentAssetType ? 0 : 1
      const bMatch = b.asset_type === currentAssetType ? 0 : 1
      if (aMatch !== bMatch) return aMatch - bMatch
      return Number(b.enabled) - Number(a.enabled)
    })
  }, [rulesQ.data, currentAssetType])

  const handleMarkRead = async (alert: ResearchAlert) => {
    setBusyId(alert.id)
    setFeedback('')
    try {
      await markResearchAlertRead(alert.id)
      onRefreshAlerts()
    } catch {
      setFeedback('标记已读失败，请稍后重试')
    } finally {
      setBusyId('')
    }
  }

  const handleToggleRule = async (rule: MonitoringRule) => {
    setBusyId(rule.id)
    setFeedback('')
    try {
      await updateMonitoringRule(rule.id, {
        asset_type: rule.asset_type,
        instrument_id: rule.instrument_id,
        metric_key: rule.metric_key,
        condition_type: rule.condition_type,
        operator: rule.operator,
        threshold_value: rule.threshold_value,
        threshold_unit: rule.threshold_unit,
        data_source: rule.data_source,
        source_frequency_seconds: rule.source_frequency_seconds,
        check_frequency_seconds: rule.check_frequency_seconds,
        maximum_data_age_seconds: rule.maximum_data_age_seconds,
        user_timezone: rule.user_timezone,
        cooldown_seconds: rule.cooldown_seconds,
        enabled: !rule.enabled,
      })
      setFeedback(rule.enabled ? '规则已停用' : '规则已启用')
      await queryClient.invalidateQueries({ queryKey: ['market-terminal', 'monitoring-rules'] })
    } catch {
      setFeedback('规则状态更新失败')
    } finally {
      setBusyId('')
    }
  }

  const handleCreateRule = async (e: FormEvent) => {
    e.preventDefault()
    const num = Number(alertThreshold)
    if (!Number.isFinite(num) || saving) return
    setSaving(true)
    setFeedback('')
    try {
      const metricKeyMap: Record<SingleAssetScope, string> = {
        cgb: 'yield',
        credit: 'credit_spread_bp',
        futures: 'member_long_short_ratio',
        ust: 'us_yield',
      }
      const wl = await addWatchlistItem({
        object_type: 'instrument',
        object_id: `${asset}:${instrumentId}`,
        title: `${assetLabel} ${instrumentId}`,
        source_url: `/info?asset=${asset}`,
        asset_type: currentAssetType,
        instrument_id: instrumentId,
      })
      await createMonitoringRule({
        watchlist_item_id: wl.id,
        asset_type: currentAssetType,
        instrument_id: instrumentId,
        metric_key: metricKeyMap[asset],
        condition_type: 'threshold',
        operator: alertOp,
        threshold_value: num,
        threshold_unit: unit || null,
        data_source: dataSource || 'market',
        source_frequency_seconds: 3600,
        check_frequency_seconds: 3600,
        maximum_data_age_seconds: 86400,
        user_timezone: 'Asia/Shanghai',
        cooldown_seconds: 3600,
        enabled: true,
      })
      setAlertThreshold('')
      setFeedback('已创建预警规则 ✓')
      onRefreshAlerts()
      await queryClient.invalidateQueries({ queryKey: ['market-terminal', 'monitoring-rules'] })
      await queryClient.invalidateQueries({ queryKey: ['market-terminal', 'watchlist'] })
      window.dispatchEvent(new Event('bondsense-watchlist-changed'))
    } catch {
      setFeedback('创建失败，请前往关注列表页设置')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="tv-alert-popover tv-alert-popover-wide" role="dialog" aria-label="监控预警与规则中心">
      <header>
        <strong>监控预警中心</strong>
        <Link to="/watchlist" onClick={onClose}>
          完整管理 ↗
        </Link>
      </header>

      <div className="tv-alert-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'alerts'}
          className={tab === 'alerts' ? 'active' : ''}
          onClick={() => {
            setTab('alerts')
            setFeedback('')
          }}
        >
          研究提醒{unreadCount > 0 ? ` (${unreadCount})` : ''}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'rules'}
          className={tab === 'rules' ? 'active' : ''}
          onClick={() => {
            setTab('rules')
            setFeedback('')
          }}
        >
          监测规则
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'create'}
          className={tab === 'create' ? 'active' : ''}
          onClick={() => {
            setTab('create')
            setFeedback('')
          }}
        >
          + 设预警
        </button>
      </div>

      {feedback && <div className="tv-alert-notice">{feedback}</div>}

      {tab === 'alerts' && (
        <div className="tv-alert-body">
          {alerts.length === 0 ? (
            <p className="tv-alert-empty">暂无研究提醒；仅当数据新鲜且满足规则条件时触发。</p>
          ) : (
            <ul className="tv-alert-items">
              {alerts.slice(0, 12).map((alert) => {
                const unread = !alert.read_at && alert.status !== 'read'
                return (
                  <li key={alert.id} className={unread ? 'is-unread' : ''}>
                    <div className="tv-alert-item-top">
                      <strong>{alert.instrument_id || ASSET_TYPE_LABELS[alert.asset_type || ''] || '监控预警'}</strong>
                      <span>
                        v{alert.rule_version} · {formatShortTime(alert.triggered_at)}
                      </span>
                    </div>
                    <p>
                      {alert.message || `观测 ${alert.observed_value ?? '—'} vs 阈值 ${alert.comparison_value ?? '—'}`}
                    </p>
                    <div className="tv-alert-item-foot">
                      <small>数据 {formatShortTime(alert.data_at)}</small>
                      <div className="tv-alert-item-actions">
                        {alert.detail_url && (
                          <Link to={alert.detail_url} onClick={onClose}>
                            查看 ↗
                          </Link>
                        )}
                        {unread && (
                          <button
                            type="button"
                            disabled={busyId === alert.id}
                            onClick={() => void handleMarkRead(alert)}
                          >
                            {busyId === alert.id ? '...' : '标记已读'}
                          </button>
                        )}
                      </div>
                    </div>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      )}

      {tab === 'rules' && (
        <div className="tv-alert-body">
          {rulesQ.isLoading ? (
            <div style={{ padding: 10 }}>
              <Skeleton height="72px" variant="rectangular" />
            </div>
          ) : sortedRules.length === 0 ? (
            <p className="tv-alert-empty">暂无监测规则，可点「+ 设预警」为当前标的快速添加。</p>
          ) : (
            <ul className="tv-alert-items">
              {sortedRules.slice(0, 12).map((rule) => (
                <li key={rule.id} className={rule.enabled ? '' : 'is-disabled'}>
                  <div className="tv-alert-item-top">
                    <strong>
                      {rule.instrument_id || rule.metric_key}
                      {rule.asset_type === currentAssetType && <em className="tv-alert-cur-tag">本看板</em>}
                    </strong>
                    <span className={rule.enabled ? 'tone-down' : 'tone-flat'}>
                      {rule.enabled ? '已启用' : '已停用'} · v{rule.current_version}
                    </span>
                  </div>
                  <p className="tv-alert-cond">
                    {rule.metric_key} {OP_LABELS[rule.operator] ?? rule.operator} {rule.threshold_value ?? '—'}{' '}
                    {rule.threshold_unit || ''}
                  </p>
                  <div className="tv-alert-item-foot">
                    <small>
                      {ASSET_TYPE_LABELS[rule.asset_type] || rule.asset_type} · 查/
                      {formatSecondsCompact(rule.check_frequency_seconds)} · 冷/
                      {formatSecondsCompact(rule.cooldown_seconds)}
                    </small>
                    <button type="button" disabled={busyId === rule.id} onClick={() => void handleToggleRule(rule)}>
                      {busyId === rule.id ? '...' : rule.enabled ? '停用' : '启用'}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {tab === 'create' && (
        <form className="tv-alert-quick-form" onSubmit={(e) => void handleCreateRule(e)}>
          <div className="tv-alert-quick-title">
            为 {assetLabel} {instrumentId} 设置阈值监测规则
          </div>
          <div className="tv-alert-quick-row">
            <select value={alertOp} onChange={(e) => setAlertOp(e.target.value as 'gte' | 'lte')} aria-label="预警条件">
              <option value="gte">≥ 上穿</option>
              <option value="lte">≤ 下破</option>
            </select>
            <input
              type="number"
              step="any"
              value={alertThreshold}
              onChange={(e) => setAlertThreshold(e.target.value)}
              placeholder={latestDisplay || '输入阈值'}
              aria-label="预警阈值"
            />
            <button type="submit" disabled={saving || !alertThreshold.trim()}>
              {saving ? '...' : '添加'}
            </button>
          </div>
          <small className="tv-alert-hint">自动加入关注列表，触发冷却 1 小时。</small>
        </form>
      )}
    </div>
  )
}

/* ── 2. 右栏：我的关注（分类筛选 + 原位直开 + 取消关注） ──────────────── */

export function TerminalWatchlistPanel({
  items,
  isLoading,
  onOpenNews,
  onOpenFactor,
  onOpenResearchFactor,
  onPinMacroSubPane,
  onSelectInstrument,
}: {
  items: WatchlistItem[]
  isLoading: boolean
  onOpenNews: (newsId: number) => void
  onOpenFactor: (factorId: number) => void
  onOpenResearchFactor?: (factorId: string) => void
  onPinMacroSubPane: (code: string) => void
  onSelectInstrument?: (asset: SingleAssetScope, opts: { tenor?: string; variety?: string }) => void
}) {
  const queryClient = useQueryClient()
  const [filterType, setFilterType] = useState<'all' | 'factor' | 'news' | 'macro_signal' | 'instrument'>('all')
  const [removingId, setRemovingId] = useState('')

  const filtered = useMemo(() => {
    if (filterType === 'all') return items
    if (filterType === 'instrument') {
      return items.filter((i) => i.object_type === 'instrument' || i.object_type === 'asset')
    }
    return items.filter((i) => i.object_type === filterType)
  }, [items, filterType])

  const handleOpen = (item: WatchlistItem): boolean => {
    if (item.object_type === 'news') {
      const nid = Number(item.object_id)
      if (Number.isFinite(nid) && nid > 0) {
        onOpenNews(nid)
        return true
      }
    }
    if (item.object_type === 'factor') {
      if (item.object_id.startsWith('r-') && onOpenResearchFactor) {
        onOpenResearchFactor(item.object_id)
        return true
      }
      const fid = Number(item.object_id)
      if (Number.isFinite(fid) && fid > 0) {
        onOpenFactor(fid)
        return true
      }
    }
    if (item.object_type === 'macro_signal' && item.object_id) {
      onPinMacroSubPane(item.object_id)
      return true
    }
    if ((item.object_type === 'instrument' || item.object_type === 'asset') && onSelectInstrument) {
      const parts = item.object_id.split(':')
      const scope = parts[0]
      const target = parts[1] || item.instrument_id || ''
      if (scope === 'cgb' || scope === 'credit' || scope === 'ust') {
        onSelectInstrument(scope, { tenor: target || '10Y' })
        return true
      }
      if (scope === 'futures') {
        onSelectInstrument('futures', { variety: target || 'T' })
        return true
      }
    }
    return false
  }

  const handleRemove = async (id: string) => {
    setRemovingId(id)
    try {
      await removeWatchlistItem(id)
      await queryClient.invalidateQueries({ queryKey: ['market-terminal', 'watchlist'] })
      window.dispatchEvent(new Event('bondsense-watchlist-changed'))
    } finally {
      setRemovingId('')
    }
  }

  if (isLoading) return <Skeleton height="72px" variant="rectangular" />
  if (items.length === 0) {
    return <p className="tv-method-copy">暂无关注对象；可在因子筛选、宏观对比或行情页一键加入关注。</p>
  }

  return (
    <div className="tv-wl-panel">
      <div className="tv-mini-tabs" style={{ marginBottom: 6 }}>
        {(
          [
            ['all', `全部(${items.length})`],
            ['factor', '因子'],
            ['news', '新闻'],
            ['macro_signal', '宏观'],
            ['instrument', '标的'],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            className={filterType === key ? 'active' : ''}
            onClick={() => setFilterType(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {filtered.length === 0 ? (
        <p className="tv-method-copy">该分类下暂无关注对象。</p>
      ) : (
        <ul className="tv-wl-list">
          {filtered.slice(0, 10).map((item) => {
            const actionHint =
              item.object_type === 'macro_signal'
                ? '点击设为主图宏观副图'
                : item.object_type === 'factor' || item.object_type === 'news'
                  ? '点击原位查看详情'
                  : '点击切换或查看'
            return (
              <li key={item.id} className="tv-wl-row">
                <button
                  type="button"
                  className="tv-wl-open-btn"
                  title={actionHint}
                  onClick={() => {
                    const handled = handleOpen(item)
                    if (!handled && item.source_url) {
                      window.location.assign(item.source_url)
                    }
                  }}
                >
                  <strong>{item.title}</strong>
                  <span>
                    <em>{OBJECT_TYPE_LABELS[item.object_type] || item.object_type}</em>
                    {item.asset_type ? ` · ${ASSET_TYPE_LABELS[item.asset_type] || item.asset_type}` : ''}
                    {item.object_type === 'macro_signal' ? ' · 设副图' : ''}
                  </span>
                </button>
                <button
                  type="button"
                  className="tv-wl-remove-btn"
                  disabled={removingId === item.id}
                  onClick={() => void handleRemove(item.id)}
                  title="取消关注"
                  aria-label={`取消关注 ${item.title}`}
                >
                  {removingId === item.id ? '…' : '×'}
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

/* ── 3. 底部 Dock：组合持仓升级版（结构透视 + 风险覆盖与情景测算） ─────── */

export function TerminalPortfolioDockPane({ asset }: { asset: SingleAssetScope }) {
  const [selectedId, setSelectedId] = useState<string>('')
  const [subView, setSubView] = useState<'structure' | 'risk'>('structure')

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

  const detail = detailQ.data
  const isSimulated = detail?.portfolio_mode === 'simulated_position'

  const simContractQ = useQuery({
    queryKey: ['market-terminal', 'portfolio-contract', activeId, detail?.version ?? 0],
    queryFn: () => getResearchPortfolioContract(activeId),
    enabled: Boolean(activeId) && isSimulated,
    staleTime: 2 * 60 * 1000,
    retry: false,
  })

  if (listQ.isLoading) {
    return (
      <div className="tv-chart-skeleton">
        <Skeleton height="140px" variant="rectangular" />
      </div>
    )
  }
  if (portfolios.length === 0) {
    return (
      <div className="tv-empty-state">
        暂无研究组合 <Link to="/portfolio">前往创建 ↗</Link>
      </div>
    )
  }

  const metrics = detail?.metrics
  const targetScope = PORTFOLIO_SCOPE_MAP[asset]
  const keywords = BOARD_HOLDING_KEYWORDS[asset]

  const isBoardHolding = (h: PortfolioDetail['holdings'][number]): boolean => {
    if (h.asset_scope && h.asset_scope === targetScope) return true
    const text = `${h.asset_category || ''} ${h.bond_name || ''}`
    return keywords.some((kw) => text.includes(kw))
  }

  const simPositions = simContractQ.data?.positions ?? []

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

        <div className="tv-mini-tabs">
          <button
            type="button"
            className={subView === 'structure' ? 'active' : ''}
            onClick={() => setSubView('structure')}
          >
            持仓与结构
          </button>
          <button type="button" className={subView === 'risk' ? 'active' : ''} onClick={() => setSubView('risk')}>
            风险与情景测算
          </button>
        </div>

        {detail && (
          <div className="tv-dock-kpis">
            <span className={`tv-pf-mode-badge ${isSimulated ? 'is-sim' : 'is-target'}`}>
              {isSimulated ? '模拟持仓' : '目标配置'}
            </span>
            {detail.size_amount ? (
              <span>
                规模 <b>{formatAmountShort(detail.size_amount)}</b>
              </span>
            ) : null}
            {!isSimulated && (
              <>
                <span>
                  已投 <b>{formatPct(metrics?.invested_weight ?? detail.invested_weight, 0)}</b>
                </span>
                <span>
                  现金 <b>{formatPct(metrics?.cash_weight ?? detail.cash_weight, 0)}</b>
                </span>
                <span>
                  久期 <b>{formatYearsVal(metrics?.weighted_duration)}</b>
                </span>
                <span>
                  收益 <b>{formatPct(metrics?.weighted_yield, 2)}</b>
                </span>
                <span>
                  目标 <b>{detail.target_duration != null ? `${detail.target_duration}Y` : '—'}</b>
                </span>
              </>
            )}
            {isSimulated && (
              <span>
                标的数 <b>{simPositions.length}</b>
              </span>
            )}
          </div>
        )}

        <Link to={activeId ? `/portfolio/${activeId}` : '/portfolio'} className="tv-review-link">
          编辑组合 ↗
        </Link>
      </div>

      {detailQ.isLoading || !detail ? (
        <div className="tv-chart-skeleton">
          <Skeleton height="130px" variant="rectangular" />
        </div>
      ) : subView === 'structure' ? (
        <div className="tv-pf-structure-grid">
          <div className="tv-pf-holdings-col">
            {isSimulated ? (
              simContractQ.isLoading ? (
                <Skeleton height="120px" variant="rectangular" />
              ) : simPositions.length === 0 ? (
                <div className="tv-empty-state">该模拟持仓组合暂无持仓标的</div>
              ) : (
                <div className="tv-table-wrap">
                  <table className="tv-table">
                    <thead>
                      <tr>
                        <th>标的</th>
                        <th>资产</th>
                        <th>方向</th>
                        <th>币种</th>
                        <th>数量 / 面值 / 手数</th>
                        <th>假设市值</th>
                        <th>数据状态</th>
                      </tr>
                    </thead>
                    <tbody>
                      {simPositions.map((pos) => {
                        const matched = pos.asset_scope === targetScope
                        const sizeText =
                          pos.contract_count != null
                            ? `${pos.contract_count} 手`
                            : pos.face_value != null
                              ? `面值 ${pos.face_value.toLocaleString('zh-CN')}`
                              : pos.quantity != null
                                ? `数量 ${pos.quantity.toLocaleString('zh-CN')}`
                                : '—'
                        return (
                          <tr key={String(pos.id)} className={matched ? 'is-active' : ''}>
                            <td>
                              <b>{pos.instrument_id}</b>
                              {matched && <em className="tv-pf-board-badge">本看板</em>}
                            </td>
                            <td>{PORTFOLIO_SCOPE_LABELS[pos.asset_scope] || pos.asset_scope}</td>
                            <td
                              className={
                                pos.position_direction === 'long'
                                  ? 'is-up'
                                  : pos.position_direction === 'short'
                                    ? 'is-down'
                                    : ''
                              }
                            >
                              {pos.position_direction === 'long'
                                ? '多头'
                                : pos.position_direction === 'short'
                                  ? '空头'
                                  : '中性'}
                            </td>
                            <td>{pos.original_currency}</td>
                            <td>{sizeText}</td>
                            <td>{pos.market_value == null ? '—' : pos.market_value.toLocaleString('zh-CN')}</td>
                            <td>{pos.data_quality || '—'}</td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )
            ) : detail.holdings.length === 0 ? (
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
                    {detail.holdings.map((h) => {
                      const matched = isBoardHolding(h)
                      return (
                        <tr key={String(h.id)} className={matched ? 'is-active' : ''}>
                          <td>
                            <b>{h.bond_name || '—'}</b>
                            {matched && <em className="tv-pf-board-badge">本看板</em>}
                          </td>
                          <td>{h.bond_code || '—'}</td>
                          <td>{h.asset_category || '—'}</td>
                          <td>{h.weight_pct != null ? `${h.weight_pct.toFixed(1)}%` : '—'}</td>
                          <td>{h.duration_years != null ? `${h.duration_years.toFixed(2)}Y` : '—'}</td>
                          <td>{h.yield_pct != null ? `${h.yield_pct.toFixed(2)}%` : '—'}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="tv-pf-insights-col">
            <div className="tv-pf-insight-box">
              <div className="tv-pf-box-head">
                <strong>资产分类权重</strong>
                <small>指标日 {detail.as_of_date}</small>
              </div>
              {(metrics?.asset_allocations ?? []).length === 0 ? (
                <p className="tv-method-copy">暂无资产分类数据</p>
              ) : (
                <ul className="tv-pf-alloc-bars">
                  {metrics!.asset_allocations.map((a) => {
                    const w = a.weight !== null && Number.isFinite(a.weight) ? Math.max(0, Math.min(100, a.weight)) : 0
                    return (
                      <li key={a.category}>
                        <span>{a.category}</span>
                        <div className="tv-pf-alloc-track">
                          <i style={{ width: `${w}%` }} />
                        </div>
                        <b>{formatPct(a.weight)}</b>
                      </li>
                    )
                  })}
                </ul>
              )}
              <div className="tv-pf-cov-grid">
                <span>
                  最大持仓 <b>{formatPct(metrics?.max_holding_weight)}</b>
                </span>
                <span>
                  占已投 <b>{formatPct(metrics?.max_holding_share_of_invested)}</b>
                </span>
                <span>
                  久期覆盖 <b>{formatPct(metrics?.duration_coverage, 0)}</b>
                </span>
                <span>
                  收益覆盖 <b>{formatPct(metrics?.yield_coverage, 0)}</b>
                </span>
              </div>
            </div>

            <div className="tv-pf-insight-box">
              <div className="tv-pf-box-head">
                <strong>规则风险诊断</strong>
                <small>{metrics?.risk_items.length ?? 0} 项</small>
              </div>
              {(metrics?.risk_items ?? []).length === 0 ? (
                <p className="tv-method-copy">当前无规则风险项。</p>
              ) : (
                <ul className="tv-pf-risk-list">
                  {metrics!.risk_items.map((r) => {
                    const lv = normalizeRiskLevel(r.level)
                    return (
                      <li key={`${r.code}-${r.title}`}>
                        <div className="tv-pf-risk-top">
                          <span className={`tv-pf-risk-lvl is-${lv.tone}`}>{lv.label}</span>
                          <b>{r.title}</b>
                        </div>
                        <p>{r.detail}</p>
                      </li>
                    )
                  })}
                </ul>
              )}
            </div>
          </div>
        </div>
      ) : (
        <PortfolioRiskScenarioSubPane portfolio={detail} asset={asset} />
      )}
    </div>
  )
}

function PortfolioRiskScenarioSubPane({ portfolio, asset }: { portfolio: PortfolioDetail; asset: SingleAssetScope }) {
  const [risk, setRisk] = useState<RiskCalculationResponse | null>(null)
  const [scenario, setScenario] = useState<ScenarioRunResponse | null>(null)
  const [history, setHistory] = useState<PortfolioRunHistory>({ risk_runs: [], scenario_runs: [] })
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [scenarioName, setScenarioName] = useState('收益率/利差平行冲击')
  const [factor, setFactor] = useState(BOARD_DEFAULT_RISK_FACTOR[asset])
  const [shock, setShock] = useState('10')

  useEffect(() => {
    setFactor(BOARD_DEFAULT_RISK_FACTOR[asset])
  }, [asset])

  useEffect(() => {
    setRisk(null)
    setScenario(null)
    setError('')
  }, [portfolio.id, portfolio.version])

  const contractQ = useQuery({
    queryKey: ['market-terminal', 'portfolio-contract', portfolio.id, portfolio.version],
    queryFn: () => getResearchPortfolioContract(portfolio.id),
    enabled: portfolio.portfolio_mode === 'simulated_position',
    staleTime: 2 * 60 * 1000,
    retry: false,
  })

  const built = useMemo(
    () => (contractQ.data ? { contract: contractQ.data, missing: [] as string[] } : buildPortfolioContract(portfolio)),
    [contractQ.data, portfolio]
  )

  useEffect(() => {
    let active = true
    void getPortfolioRunHistory(portfolio.id)
      .then((res) => {
        if (active) setHistory(res)
      })
      .catch(() => {
        if (active) setHistory({ risk_runs: [], scenario_runs: [] })
      })
    return () => {
      active = false
    }
  }, [portfolio.id, portfolio.version, risk?.run_id, scenario?.run_id])

  const shockUnit = factor === 'cffex.futures_price' || factor === 'fx.usdcny_spot' ? 'percent' : 'bp'

  const handleCalculateRisk = async () => {
    if (!built.contract) return
    setLoading(true)
    setError('')
    try {
      const res = await calculatePortfolioRisk(portfolio.id, built.contract, new Date().toISOString())
      setRisk(res)
      setScenario(null)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '风险计算失败')
    } finally {
      setLoading(false)
    }
  }

  const handleRunScenario = async (e: FormEvent) => {
    e.preventDefault()
    if (!risk) return
    setLoading(true)
    setError('')
    try {
      const res = await runPortfolioScenario(portfolio.id, {
        portfolio_version: portfolio.version,
        valuation_as_of: risk.valuation_as_of,
        risk_run_id: risk.run_id,
        risk_parameter_snapshot_id: `no-qualified-parameters:${portfolio.version}`,
        scenario: {
          scenario_type: 'user_defined',
          name: scenarioName,
          version: 1,
          shocks: [{ risk_factor: factor, shock_value: Number(shock), shock_unit: shockUnit }],
          parameter_source: 'user_assumption',
          validation_state: 'confirmed',
          effective_from: new Date().toISOString().slice(0, 10),
        },
      })
      setScenario(res)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '情景计算失败')
    } finally {
      setLoading(false)
    }
  }

  const riskRows: ResearchRiskResult[] = risk ? (risk.summaries.length ? risk.summaries : risk.results) : []
  const recentRuns = [
    ...history.risk_runs.map((item) => ({ ...item, kind: '风险' })),
    ...history.scenario_runs.map((item) => ({ ...item, kind: '情景' })),
  ]
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)))
    .slice(0, 5)

  return (
    <div className="tv-pf-risk-pane">
      {built.missing.length > 0 && (
        <div className="tv-review-warn">风险契约不完整：{built.missing.slice(0, 4).join('；')}</div>
      )}
      {error && <div className="tv-review-warn">{error}</div>}

      <div className="tv-pf-risk-grid">
        <div className="tv-pf-insight-box">
          <div className="tv-pf-box-head">
            <strong>1. 风险覆盖检查（DV01 / CS01）</strong>
            <button
              type="button"
              className="tv-inline-action-btn"
              disabled={!built.contract || loading}
              onClick={() => void handleCalculateRisk()}
            >
              {loading ? '计算中…' : risk ? '重新检查' : '检查风险覆盖'}
            </button>
          </div>
          {!risk ? (
            <p className="tv-method-copy">
              {(portfolio.portfolio_mode ?? 'target_allocation') === 'target_allocation'
                ? '目标配置组合仅分析配置结构；点击「检查风险覆盖」可核验确定性风险参数状态（缺失参数不会补零）。'
                : '模拟持仓按可验证参数计算净敞口与总绝对敞口；点击「检查风险覆盖」开始。'}
            </p>
          ) : riskRows.length === 0 ? (
            <p className="tv-method-copy">
              当前为目标配置组合，不生成绝对持仓风险金额；如需计算
              DV01/CS01，请在组合页新建包含面值/手数的模拟持仓组合。
            </p>
          ) : (
            <div className="tv-table-wrap">
              <table className="tv-table">
                <thead>
                  <tr>
                    <th>资产 / 因子</th>
                    <th>指标</th>
                    <th>口径</th>
                    <th>结果</th>
                    <th>覆盖</th>
                    <th>状态</th>
                  </tr>
                </thead>
                <tbody>
                  {riskRows.map((item, idx) => {
                    const cov = item.coverage
                    const covText = cov ? `${cov.covered_instrument_count}/${cov.total_instrument_count}` : '—'
                    return (
                      <tr key={`${item.risk_factor}-${item.risk_direction}-${idx}`}>
                        <td>
                          <b>{PORTFOLIO_SCOPE_LABELS[item.asset_scope] || item.asset_scope}</b>
                          <small style={{ display: 'block', fontSize: 12.5, opacity: 0.8 }}>{item.risk_factor}</small>
                        </td>
                        <td>{item.risk_type}</td>
                        <td>
                          {item.risk_direction === 'net_exposure'
                            ? '净敞口'
                            : item.risk_direction === 'gross_absolute_exposure'
                              ? '总绝对敞口'
                              : item.risk_direction}
                        </td>
                        <td>{item.value === null ? '—' : `${item.value.toLocaleString('zh-CN')} ${item.unit}`}</td>
                        <td>{covText}</td>
                        <td title={item.missing_reason || ''}>
                          {RISK_STATE_LABELS[item.result_state] || item.result_state}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
          {risk && risk.limitations.length > 0 && (
            <p className="tv-review-footnote">限制：{risk.limitations.join('；')}</p>
          )}
        </div>

        <div className="tv-pf-insight-box">
          <div className="tv-pf-box-head">
            <strong>2. 利率 / 利差情景冲击测算</strong>
            <small>一阶确定性近似</small>
          </div>
          {!risk ? (
            <p className="tv-method-copy">请先在左侧执行「检查风险覆盖」，情景冲击只使用服务端已核验的敏感度参数。</p>
          ) : (
            <form className="tv-pf-scenario-form" onSubmit={(e) => void handleRunScenario(e)}>
              <div className="tv-pf-scenario-row">
                <input
                  type="text"
                  className="tv-screener-input"
                  value={scenarioName}
                  onChange={(e) => setScenarioName(e.target.value)}
                  placeholder="情景名称"
                  required
                />
                <select
                  className="tv-tool-select"
                  value={factor}
                  onChange={(e) => setFactor(e.target.value)}
                  aria-label="选择冲击风险因子"
                >
                  <option value="cny.government_yield">中国国债收益率 (bp)</option>
                  <option value="cny.credit_spread">信用利差 (bp)</option>
                  <option value="cffex.futures_yield">国债期货隐含利率 (bp)</option>
                  <option value="cffex.futures_price">国债期货价格 (%)</option>
                  <option value="usd.treasury_yield">美债收益率 (bp)</option>
                  <option value="fx.usdcny_spot">USD/CNY 即期 (%)</option>
                </select>
                <input
                  type="number"
                  step="any"
                  className="tv-pf-shock-input"
                  value={shock}
                  onChange={(e) => setShock(e.target.value)}
                  aria-label={`冲击幅度 (${shockUnit})`}
                  required
                />
                <span className="tv-pf-shock-unit">{shockUnit}</span>
                <button type="submit" className="tv-inline-action-btn active" disabled={loading}>
                  {loading ? '测算中…' : '执行情景'}
                </button>
              </div>
            </form>
          )}

          {scenario && (
            <div className="tv-pf-scenario-out">
              <div className="tv-pf-box-head">
                <strong>情景结果 · {RISK_STATE_LABELS[scenario.status] || scenario.status}</strong>
                <small>{scenario.calculation_version}</small>
              </div>
              {Object.keys(scenario.totals_by_currency).length > 0 ? (
                <div className="tv-pf-ccy-grid">
                  {Object.entries(scenario.totals_by_currency).map(([ccy, val]) => (
                    <div key={ccy} className="tv-pf-ccy-card">
                      <span>已覆盖 · {ccy}</span>
                      <b>{val.toLocaleString('zh-CN')}</b>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="tv-method-copy">当前风险参数不足，未生成情景损益；缺失部分未按零处理。</p>
              )}
              {scenario.limitations.length > 0 && (
                <p className="tv-review-footnote">限制：{scenario.limitations.join('；')}</p>
              )}
            </div>
          )}

          {recentRuns.length > 0 && (
            <div className="tv-pf-runs">
              <small>最近运行记录</small>
              <ul>
                {recentRuns.map((r) => (
                  <li key={`${r.kind}-${r.id}`}>
                    <span>
                      {r.kind} · v{r.portfolio_version} · {RISK_STATE_LABELS[r.status] || r.status}
                    </span>
                    <em>{formatShortTime(r.created_at)}</em>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

/* ── 4. 底部 Dock：关注透视（新闻多空叙事 + 关注因子/宏观首期=100 多序列对比） ── */

type WatchlistAnalyticsView = 'overview' | 'news' | 'factor' | 'macro_signal'
type NewsAICacheItem = { direction?: string; reason?: string }

const WL_PALETTE = ['var(--chart-2)', 'var(--chart-1)', 'var(--chart-3)', 'var(--sem-up)', 'var(--chart-4)', 'var(--chart-6)']
const WL_DIR_MAP: Record<string, '利多' | '利空' | '中性'> = {
  positive: '利多',
  bullish: '利多',
  negative: '利空',
  bearish: '利空',
  neutral: '中性',
}
const WL_CHART_OPTS = { renderer: 'svg' as const }
const WL_CHART_STYLE = { height: 230 }
const wlNewsAICache = new Map<string, NewsAICacheItem>()

export function TerminalWatchlistAnalyticsPane({
  onOpenNews,
  onOpenFactor,
  onOpenResearchFactor,
  onPinMacroSubPane,
}: {
  onOpenNews: (newsId: number) => void
  onOpenFactor: (factorId: number) => void
  onOpenResearchFactor?: (factorId: string) => void
  onPinMacroSubPane: (code: string) => void
}) {
  const queryClient = useQueryClient()
  const [view, setView] = useState<WatchlistAnalyticsView>('overview')
  const [newsAI, setNewsAI] = useState<Record<string, NewsAICacheItem>>({})
  const [newsReady, setNewsReady] = useState(false)
  const [factorData, setFactorData] = useState<
    Record<string, { daily_counts?: Array<{ date: string; count: number }> }>
  >({})
  const [macroData, setMacroData] = useState<
    Record<
      string,
      { zbcode?: string; code?: string; name?: string; data?: Array<{ datestr: string; value: number | null }> }
    >
  >({})
  const [selectedFactors, setSelectedFactors] = useState<string[]>([])
  const [selectedMacros, setSelectedMacros] = useState<string[]>([])

  const wlQ = useQuery({
    queryKey: ['market-terminal', 'watchlist'],
    queryFn: getWatchlistItems,
    staleTime: 2 * 60 * 1000,
    retry: false,
  })

  const items = wlQ.data?.items ?? []
  const newsItems = useMemo(() => items.filter((i) => i.object_type === 'news'), [items])
  const factorItems = useMemo(() => items.filter((i) => i.object_type === 'factor'), [items])
  const macroItems = useMemo(() => items.filter((i) => i.object_type === 'macro_signal'), [items])

  // 加载关注新闻 AI 多空与理由
  useEffect(() => {
    if (view !== 'news') return
    let active = true
    const cached = Object.fromEntries(
      newsItems.flatMap((it) => (wlNewsAICache.has(it.object_id) ? [[it.id, wlNewsAICache.get(it.object_id)!]] : []))
    )
    setNewsAI(cached)
    const missing = newsItems.filter((it) => !wlNewsAICache.has(it.object_id))
    if (!missing.length) {
      setNewsReady(true)
      return () => {
        active = false
      }
    }
    setNewsReady(false)
    Promise.all(
      missing.map(async (it) => {
        try {
          const detail: any = await fetchNewsById(Number(it.object_id), undefined, true)
          const analysis = detail?.analyses?.[0] || detail || {}
          return [
            it.object_id,
            {
              direction: detail?.direction || analysis.direction,
              reason: detail?.reason || analysis.reason,
            },
          ] as const
        } catch {
          return [it.object_id, {}] as const
        }
      })
    ).then((rows) => {
      if (!active) return
      rows.forEach(([oid, info]) => wlNewsAICache.set(oid, info))
      setNewsAI(Object.fromEntries(newsItems.map((it) => [it.id, wlNewsAICache.get(it.object_id) || {}])))
      setNewsReady(true)
    })
    return () => {
      active = false
    }
  }, [view, newsItems])

  // 加载关注因子日度走势
  useEffect(() => {
    if (view !== 'factor') return
    let active = true
    const numericFactors = factorItems.filter(
      (it) => !it.object_id.startsWith('r-') && Number.isFinite(Number(it.object_id))
    )
    Promise.all(
      numericFactors.map(async (it) => {
        try {
          return [it.object_id, await fetchFactorDetail(Number(it.object_id))] as const
        } catch {
          return [it.object_id, { daily_counts: [] }] as const
        }
      })
    ).then((rows) => {
      if (active) setFactorData(Object.fromEntries(rows))
    })
    setSelectedFactors((curr) => {
      const kept = curr.filter((id) => numericFactors.some((it) => it.object_id === id)).slice(0, 6)
      return kept.length ? kept : numericFactors.slice(0, 3).map((it) => it.object_id)
    })
    return () => {
      active = false
    }
  }, [view, factorItems])

  // 加载关注宏观指标（首期=100 对比）
  useEffect(() => {
    if (view !== 'macro_signal') return
    let active = true
    const codes = macroItems.map((it) => it.object_id)
    if (codes.length) {
      fetchMacroData(codes)
        .then((res: any) => {
          if (!active) return
          const map: Record<string, any> = {}
          for (const row of res?.indicators ?? []) {
            const key = row.zbcode || row.code
            if (key) map[key] = row
          }
          setMacroData(map)
        })
        .catch(() => {
          if (active) setMacroData({})
        })
    } else {
      setMacroData({})
    }
    setSelectedMacros((curr) => {
      const kept = curr.filter((id) => codes.includes(id)).slice(0, 6)
      return kept.length ? kept : codes.slice(0, 3)
    })
    return () => {
      active = false
    }
  }, [view, macroItems])

  const togglePick = (id: string) => {
    const setter = view === 'factor' ? setSelectedFactors : setSelectedMacros
    setter((curr) => (curr.includes(id) ? curr.filter((x) => x !== id) : curr.length < 6 ? [...curr, id] : curr))
  }

  const handleRemove = async (id: string) => {
    await removeWatchlistItem(id)
    await queryClient.invalidateQueries({ queryKey: ['market-terminal', 'watchlist'] })
    window.dispatchEvent(new Event('bondsense-watchlist-changed'))
  }

  // 新闻多空柱图 option
  const newsCounts = useMemo(() => {
    const acc = { 利多: 0, 中性: 0, 利空: 0 }
    for (const it of newsItems) {
      const dir = WL_DIR_MAP[newsAI[it.id]?.direction || 'neutral'] || '中性'
      acc[dir] += 1
    }
    return acc
  }, [newsItems, newsAI])

  const newsBarOption = useMemo(
    () => ({
      animation: false,
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'item',
        confine: true,
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
        formatter: '{b}：{c} 条',
      },
      grid: { left: 40, right: 20, top: 26, bottom: 28 },
      xAxis: {
        type: 'category',
        data: ['利多', '中性', '利空'],
        axisLabel: { color: 'var(--text-secondary)', fontSize: 12 },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        axisLabel: { color: 'var(--text-muted)', fontSize: 12 },
        splitLine: { lineStyle: { color: 'var(--border-subtle)', type: 'dashed' } },
      },
      series: [
        {
          type: 'bar',
          barMaxWidth: 44,
          label: { show: true, position: 'top', color: 'var(--text-primary)', fontSize: 12 },
          data: [
            { value: newsCounts.利多, itemStyle: { color: 'var(--sem-up)', borderRadius: [4, 4, 0, 0] } },
            { value: newsCounts.中性, itemStyle: { color: 'var(--text-muted)', borderRadius: [4, 4, 0, 0] } },
            { value: newsCounts.利空, itemStyle: { color: 'var(--chart-2)', borderRadius: [4, 4, 0, 0] } },
          ],
        },
      ],
    }),
    [newsCounts]
  )

  // 关注因子/宏观多序列对比图 option
  const multiChartOption = useMemo(() => {
    if (view !== 'factor' && view !== 'macro_signal') return null
    const pool = view === 'factor' ? factorItems : macroItems
    const selected = view === 'factor' ? selectedFactors : selectedMacros
    const shown = pool.filter((it) => selected.includes(it.object_id)).slice(0, 6)
    if (!shown.length) return null

    const allDates = Array.from(
      new Set(
        shown.flatMap((it) => {
          if (view === 'factor') {
            return (factorData[it.object_id]?.daily_counts ?? []).map((p) => p.date).filter(Boolean)
          }
          return (macroData[it.object_id]?.data ?? []).map((p) => p.datestr).filter(Boolean)
        })
      )
    ).sort()

    if (!allDates.length) return null

    const series = shown.map((it, idx) => {
      const map = new Map<string, number | null>(
        view === 'factor'
          ? (factorData[it.object_id]?.daily_counts ?? []).map((p) => [p.date, p.count] as const)
          : (macroData[it.object_id]?.data ?? []).map((p) => [p.datestr, p.value] as const)
      )
      const rawVals = allDates.map((d) => map.get(d) ?? null)
      const first = rawVals.find((v) => typeof v === 'number' && v !== 0)
      const data =
        view === 'macro_signal' && typeof first === 'number'
          ? rawVals.map((v) => (typeof v === 'number' ? Number(((v / first) * 100).toFixed(2)) : null))
          : rawVals
      const color = WL_PALETTE[idx % WL_PALETTE.length]
      return {
        name: it.title,
        type: 'line',
        smooth: 0.25,
        showSymbol: allDates.length <= 16,
        connectNulls: true,
        lineStyle: { width: 1.8, color },
        itemStyle: { color },
        data,
      }
    })

    return {
      animation: false,
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        confine: true,
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12, fontFamily: 'ui-monospace, Consolas, monospace' },
      },
      legend: {
        top: 2,
        left: 8,
        right: 8,
        type: 'scroll',
        itemWidth: 12,
        itemHeight: 4,
        textStyle: { color: 'var(--text-secondary)', fontSize: 12 },
      },
      grid: { left: 48, right: 16, top: 32, bottom: allDates.length > 18 ? 40 : 24 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: allDates,
        axisLabel: { color: 'var(--text-muted)', fontSize: 12, hideOverlap: true },
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
      },
      yAxis: {
        type: 'value',
        scale: true,
        name: view === 'macro_signal' ? '首期=100' : '关联新闻数',
        nameTextStyle: { color: 'var(--text-muted)', fontSize: 12 },
        axisLabel: { color: 'var(--text-muted)', fontSize: 12 },
        splitLine: { lineStyle: { color: 'var(--border-subtle)', type: 'dashed' } },
      },
      dataZoom:
        allDates.length > 18
          ? [
              { type: 'inside', start: 40, end: 100 },
              {
                type: 'slider',
                height: 12,
                bottom: 4,
                borderColor: 'transparent',
                backgroundColor: 'var(--bg-elevated)',
                fillerColor: 'var(--sem-down)/20',
                showDetail: false,
              },
            ]
          : [],
      series,
    }
  }, [view, factorItems, macroItems, selectedFactors, selectedMacros, factorData, macroData])

  if (wlQ.isLoading) {
    return (
      <div className="tv-chart-skeleton">
        <Skeleton height="150px" variant="rectangular" />
      </div>
    )
  }
  if (items.length === 0) {
    return (
      <div className="tv-empty-state">
        暂无关注对象；可在因子筛选、宏观对比或新闻详情中点「+ 关注」收藏。 <Link to="/watchlist">前往关注中心 ↗</Link>
      </div>
    )
  }

  const objectCounts = items.reduce<Record<string, number>>((acc, it) => {
    acc[it.object_type] = (acc[it.object_type] || 0) + 1
    return acc
  }, {})
  const assetCounts = items.reduce<Record<string, number>>((acc, it) => {
    const key = it.asset_type || String(it.metadata?.asset_type || '未标注资产')
    acc[key] = (acc[key] || 0) + 1
    return acc
  }, {})

  const narrativeItems = newsItems.filter((it) => newsAI[it.id]?.reason).slice(0, 8)
  const pickList = view === 'factor' ? factorItems : macroItems
  const selectedIds = view === 'factor' ? selectedFactors : selectedMacros

  return (
    <div className="tv-wl-analytics">
      <div className="tv-portfolio-dock-head">
        <div className="tv-mini-tabs">
          {(
            [
              ['overview', `关注概览 (${items.length})`],
              ['news', `新闻情绪 (${newsItems.length})`],
              ['factor', `因子走势 (${factorItems.length})`],
              ['macro_signal', `宏观对比 (${macroItems.length})`],
            ] as const
          ).map(([key, label]) => (
            <button key={key} type="button" className={view === key ? 'active' : ''} onClick={() => setView(key)}>
              {label}
            </button>
          ))}
        </div>
        <Link to="/watchlist" className="tv-review-link">
          完整关注中心 ↗
        </Link>
      </div>

      {view === 'overview' && (
        <div className="tv-pf-risk-grid">
          <div className="tv-pf-insight-box">
            <div className="tv-pf-box-head">
              <strong>按对象类型分布</strong>
              <small>共 {items.length} 项</small>
            </div>
            <ul className="tv-pf-alloc-bars">
              {Object.entries(objectCounts).map(([key, cnt]) => (
                <li key={key}>
                  <span>{OBJECT_TYPE_LABELS[key as WatchlistObjectType] || key}</span>
                  <div className="tv-pf-alloc-track">
                    <i style={{ width: `${Math.round((cnt / items.length) * 100)}%` }} />
                  </div>
                  <b>{cnt}</b>
                </li>
              ))}
            </ul>
          </div>

          <div className="tv-pf-insight-box">
            <div className="tv-pf-box-head">
              <strong>按资产范围分布</strong>
              <small>覆盖跨资产研究对象</small>
            </div>
            <ul className="tv-pf-alloc-bars">
              {Object.entries(assetCounts).map(([key, cnt]) => (
                <li key={key}>
                  <span>{ASSET_TYPE_LABELS[key] || key}</span>
                  <div className="tv-pf-alloc-track">
                    <i style={{ width: `${Math.round((cnt / items.length) * 100)}%` }} />
                  </div>
                  <b>{cnt}</b>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {view === 'news' &&
        (newsItems.length === 0 ? (
          <div className="tv-empty-state">尚未关注新闻；在新闻详情中点击「+ 关注」即可生成个人多空情绪与叙事汇总。</div>
        ) : (
          <div className="tv-pf-structure-grid">
            <div className="tv-pf-insight-box">
              <div className="tv-pf-box-head">
                <strong>关注新闻多空统计</strong>
                <small>
                  利多 {newsCounts.利多} · 中性 {newsCounts.中性} · 利空 {newsCounts.利空}
                </small>
              </div>
              {newsReady ? (
                <ReactECharts opts={WL_CHART_OPTS} option={newsBarOption} notMerge={true} style={WL_CHART_STYLE} />
              ) : (
                <Skeleton height="230px" variant="rectangular" />
              )}
            </div>

            <div className="tv-pf-insight-box">
              <div className="tv-pf-box-head">
                <strong>今日关注叙事（AI 摘要）</strong>
                <small>点击原位打开原文</small>
              </div>
              {narrativeItems.length === 0 ? (
                <p className="tv-method-copy">暂无已保存的新闻 AI 分析摘要。</p>
              ) : (
                <ul className="tv-wl-narrative-list">
                  {narrativeItems.map((it) => {
                    const dir = WL_DIR_MAP[newsAI[it.id]?.direction || 'neutral'] || '中性'
                    const tone = dir === '利多' ? 'tone-up' : dir === '利空' ? 'tone-down' : 'tone-flat'
                    return (
                      <li key={it.id}>
                        <button
                          type="button"
                          onClick={() => {
                            const nid = Number(it.object_id)
                            if (Number.isFinite(nid) && nid > 0) onOpenNews(nid)
                          }}
                        >
                          <em className={tone}>{dir}</em>
                          <span>{newsAI[it.id]?.reason}</span>
                        </button>
                      </li>
                    )
                  })}
                </ul>
              )}
            </div>
          </div>
        ))}

      {(view === 'factor' || view === 'macro_signal') &&
        (pickList.length === 0 ? (
          <div className="tv-empty-state">
            尚未关注{view === 'factor' ? '因子' : '宏观指标'}；可在「{view === 'factor' ? '因子筛选' : '宏观对比'}
            」中点击「+ 关注」添加。
          </div>
        ) : (
          <div className="tv-macro-compare-pane" style={{ padding: 0 }}>
            <div className="tv-macro-compare-main">
              <div className="tv-macro-compare-head">
                <div>
                  <strong>
                    {view === 'factor' ? '关注因子活跃度多序列对比' : '关注宏观指标归一化对比（首期=100）'}
                  </strong>
                  <small>已选 {selectedIds.length} / 6 项</small>
                </div>
              </div>
              {multiChartOption ? (
                <ReactECharts opts={WL_CHART_OPTS} option={multiChartOption} notMerge={true} style={WL_CHART_STYLE} />
              ) : (
                <div className="tv-empty-state">暂无可绘制的历史序列数据（研究型 r-* 因子请在详情中查看事件记录）</div>
              )}
            </div>

            <div className="tv-macro-compare-side">
              <div className="tv-pf-box-head" style={{ marginBottom: 4 }}>
                <strong>已关注{view === 'factor' ? '因子' : '宏观'}</strong>
                <small>最多勾选 6 项</small>
              </div>
              <div className="tv-macro-pick-list">
                {pickList.map((it) => {
                  const isResearch = view === 'factor' && it.object_id.startsWith('r-')
                  const checked = selectedIds.includes(it.object_id)
                  const disabled = isResearch || (!checked && selectedIds.length >= 6)
                  return (
                    <div key={it.id} className={'tv-macro-pick-row' + (checked ? ' is-checked' : '')}>
                      <label>
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={disabled}
                          onChange={() => togglePick(it.object_id)}
                        />
                        <span>
                          <b>{it.title}</b>
                          <small>{it.object_id}</small>
                        </span>
                      </label>
                      <div style={{ display: 'inline-flex', gap: 4, flexShrink: 0 }}>
                        {view === 'factor' ? (
                          <button
                            type="button"
                            className="tv-inline-action-btn"
                            onClick={() => {
                              if (isResearch) onOpenResearchFactor?.(it.object_id)
                              else {
                                const fid = Number(it.object_id)
                                if (Number.isFinite(fid)) onOpenFactor(fid)
                              }
                            }}
                          >
                            详情
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="tv-inline-action-btn"
                            onClick={() => onPinMacroSubPane(it.object_id)}
                          >
                            设副图
                          </button>
                        )}
                        <button
                          type="button"
                          className="tv-wl-remove-btn"
                          onClick={() => void handleRemove(it.id)}
                          title="取消关注"
                        >
                          ×
                        </button>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          </div>
        ))}
    </div>
  )
}
