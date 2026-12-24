import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import {
  createMonitoringRule,
  getWatchlistItems,
  listMonitoringRules,
  listResearchAlerts,
  markResearchAlertRead,
  updateMonitoringRule,
  type MonitoringRule,
  type ResearchAlert,
  type WatchlistItem,
  type WatchlistAssetType,
} from '@/api/watchlist'

export type WatchlistSection = 'saved' | 'rules' | 'alerts'

const assetNames: Record<string, string> = {
  cn_gov_bond: '中国国债',
  credit_bond: '信用债',
  cn_treasury_futures: '国债期货',
  us_treasury: '美债',
}

export function WatchlistTabs({ section, onChange }: { section: WatchlistSection; onChange: (section: WatchlistSection) => void }) {
  const labels: Record<WatchlistSection, string> = { saved: '关注对象', rules: '监测规则', alerts: '研究提醒' }
  return <nav aria-label="关注中心视图" className="flex rounded-lg border border-[#32415d] bg-[#131824] p-0.5">{(Object.keys(labels) as WatchlistSection[]).map(key => <button key={key} type="button" onClick={() => onChange(key)} className={`rounded-md px-3 py-1.5 text-xs ${section === key ? 'bg-[#60a5fa] font-semibold text-[#071326]' : 'text-[#8c9cb8] hover:text-[#f5f8ff]'}`}>{labels[key]}</button>)}</nav>
}

export function WatchlistMonitoringPanel({ section, onSectionChange }: { section: Exclude<WatchlistSection, 'saved'>; onSectionChange: (section: WatchlistSection) => void }) {
  const [rules, setRules] = useState<MonitoringRule[]>([])
  const [alerts, setAlerts] = useState<ResearchAlert[]>([])
  const [items, setItems] = useState<WatchlistItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [showForm, setShowForm] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      if (section === 'rules') {
        const [ruleResponse, itemResponse] = await Promise.all([listMonitoringRules(), getWatchlistItems()])
        setRules(ruleResponse.items)
        setItems(itemResponse.items)
      } else {
        setAlerts((await listResearchAlerts()).items)
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '数据加载失败')
    } finally {
      setLoading(false)
    }
  }, [section])

  useEffect(() => { void load() }, [load])

  async function toggleRule(rule: MonitoringRule) {
    setNotice('')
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
      setNotice(rule.enabled ? '规则已停用，新版本已保存。' : '规则已启用，新版本已保存。')
      await load()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '规则更新失败')
    }
  }

  async function markRead(alert: ResearchAlert) {
    try {
      await markResearchAlertRead(alert.id)
      await load()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '提醒更新失败')
    }
  }

  return <div className="watchlist-workspace flex min-w-0">
    <main className="min-w-0 flex-1 space-y-4 px-4 py-3">
      <header className="flex flex-wrap items-end justify-between gap-3"><div><h1 className="text-lg font-semibold text-white">研究关注</h1><p className="mt-1 text-xs text-gray-500">管理关注对象的异动监测规则与研究提醒</p></div><WatchlistTabs section={section} onChange={onSectionChange} /></header>
      {notice && <div role="status" className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">{notice}</div>}
      {error && <div role="alert" className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-200">{error}</div>}
      {section === 'rules' && <>
        <div className="flex justify-end"><button type="button" onClick={() => setShowForm(value => !value)} className="rounded-lg bg-[#60a5fa] px-3 py-2 text-xs font-semibold text-[#071326] hover:bg-[#93c5fd]">{showForm ? '取消新建' : '新建监测规则'}</button></div>
        {showForm && <RuleForm items={items} onCreated={async () => { setShowForm(false); setNotice('监测规则已创建。'); await load() }} />}
        {loading ? <Loading /> : rules.length ? <div className="grid gap-3 xl:grid-cols-2">{rules.map(rule => <RuleCard key={rule.id} rule={rule} item={items.find(item => item.id === rule.watchlist_item_id)} onToggle={() => void toggleRule(rule)} />)}</div> : <Empty text="还没有监测规则。先关注研究对象，再为其设置与数据频率匹配的条件。" />}
      </>}
      {section === 'alerts' && (loading ? <Loading /> : alerts.length ? <div className="space-y-3">{alerts.map(alert => <AlertCard key={alert.id} alert={alert} onRead={() => void markRead(alert)} />)}</div> : <Empty text="暂无研究提醒。只有数据新鲜且满足规则条件时才会触发。" />)}
    </main>
    <aside className="sticky top-0 h-full w-[21rem] shrink-0 border-l border-[#28344c] bg-[#131824] p-4">
      <section className="rounded-xl border border-[#28344c] bg-[#0f131c] p-4"><h2 className="text-sm font-medium text-gray-200">监测口径</h2><ul className="mt-3 space-y-2 text-xs leading-5 text-gray-500"><li>评估频率不得高于可靠数据更新频率。</li><li>重复触发按数据批次、规则版本和冷却期去重。</li><li>观测值同时记录数据日期、获取时间与评估时间。</li><li>数据过期或证据不足时不生成误导性提醒。</li></ul></section>
    </aside>
  </div>
}

function RuleForm({ items, onCreated }: { items: WatchlistItem[]; onCreated: () => Promise<void> }) {
  const eligible = useMemo(() => items.filter(item => item.asset_type), [items])
  const [itemId, setItemId] = useState(eligible[0]?.id ?? '')
  const [metric, setMetric] = useState('yield')
  const [operator, setOperator] = useState('gte')
  const [threshold, setThreshold] = useState('')
  const [unit, setUnit] = useState('bp')
  const [source, setSource] = useState('market_data')
  const [sourceFrequency, setSourceFrequency] = useState('86400')
  const [checkFrequency, setCheckFrequency] = useState('86400')
  const [cooldown, setCooldown] = useState('86400')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const selected = eligible.find(item => item.id === itemId)

  useEffect(() => { if (!itemId && eligible[0]) setItemId(eligible[0].id) }, [eligible, itemId])

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!selected?.asset_type) return setError('请选择具有资产语义的关注对象。')
    const thresholdValue = Number(threshold)
    const sourceSeconds = Number(sourceFrequency)
    const checkSeconds = Number(checkFrequency)
    if (!Number.isFinite(thresholdValue)) return setError('请输入有效阈值。')
    if (!Number.isFinite(sourceSeconds) || !Number.isFinite(checkSeconds) || checkSeconds < sourceSeconds) return setError('检查频率不得高于数据来源更新频率。')
    setPending(true); setError('')
    try {
      await createMonitoringRule({
        watchlist_item_id: selected.id,
        asset_type: selected.asset_type as WatchlistAssetType,
        instrument_id: selected.instrument_id ?? null,
        metric_key: metric,
        condition_type: 'threshold',
        operator,
        threshold_value: thresholdValue,
        threshold_unit: unit,
        data_source: source,
        source_frequency_seconds: sourceSeconds,
        check_frequency_seconds: checkSeconds,
        maximum_data_age_seconds: sourceSeconds * 2,
        user_timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Shanghai',
        cooldown_seconds: Number(cooldown),
        enabled: true,
      })
      await onCreated()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '规则创建失败')
    } finally { setPending(false) }
  }

  return <form onSubmit={submit} className="rounded-xl border border-[#32415d] bg-[#171e2d] p-4"><div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4"><Field label="关注对象"><select value={itemId} onChange={e => setItemId(e.target.value)} required>{eligible.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}</select></Field><Field label="监测指标"><input value={metric} onChange={e => setMetric(e.target.value)} required /></Field><Field label="判断条件"><select value={operator} onChange={e => setOperator(e.target.value)}><option value="gte">达到或高于</option><option value="lte">达到或低于</option><option value="gt">高于</option><option value="lt">低于</option></select></Field><Field label="阈值"><div className="flex gap-2"><input className="min-w-0 flex-1" type="number" step="any" value={threshold} onChange={e => setThreshold(e.target.value)} required /><input className="w-20" value={unit} onChange={e => setUnit(e.target.value)} required /></div></Field><Field label="数据来源"><input value={source} onChange={e => setSource(e.target.value)} required /></Field><Field label="来源频率（秒）"><input type="number" min="1" value={sourceFrequency} onChange={e => setSourceFrequency(e.target.value)} required /></Field><Field label="检查频率（秒）"><input type="number" min="1" value={checkFrequency} onChange={e => setCheckFrequency(e.target.value)} required /></Field><Field label="冷却时间（秒）"><input type="number" min="0" value={cooldown} onChange={e => setCooldown(e.target.value)} required /></Field></div>{error && <p role="alert" className="mt-3 text-xs text-red-300">{error}</p>}<div className="mt-4 flex justify-end"><button type="submit" disabled={pending || !eligible.length} className="rounded-lg bg-[#60a5fa] px-3 py-2 text-xs font-semibold text-[#071326] hover:bg-[#93c5fd] disabled:opacity-40">{pending ? '保存中…' : '保存规则'}</button></div></form>
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="grid gap-1 text-xs text-gray-400">{label}<div className="[&_input]:w-full [&_input]:rounded-md [&_input]:border [&_input]:border-[#32415d] [&_input]:bg-[#0f131c] [&_input]:px-2.5 [&_input]:py-2 [&_input]:text-xs [&_input]:text-white [&_select]:w-full [&_select]:rounded-md [&_select]:border [&_select]:border-[#32415d] [&_select]:bg-[#0f131c] [&_select]:px-2.5 [&_select]:py-2 [&_select]:text-xs [&_select]:text-white">{children}</div></label>
}

function RuleCard({ rule, item, onToggle }: { rule: MonitoringRule; item?: WatchlistItem; onToggle: () => void }) {
  return <article className="rounded-xl border border-[#28344c] bg-[#171e2d] p-4"><div className="flex items-start justify-between gap-3"><div><div className="flex flex-wrap items-center gap-2"><strong className="text-sm text-gray-200">{item?.title || rule.instrument_id || rule.metric_key}</strong><span className="rounded border border-[#32415d] px-1.5 py-0.5 text-xs text-gray-500">v{rule.current_version}</span><span className={`rounded px-1.5 py-0.5 text-xs ${rule.enabled ? 'bg-emerald-500/10 text-emerald-200' : 'bg-gray-500/10 text-gray-400'}`}>{rule.enabled ? '已启用' : '已停用'}</span></div><p className="mt-2 font-mono text-xs text-gray-300">{rule.metric_key} {rule.operator} {rule.threshold_value ?? '—'} {rule.threshold_unit || ''}</p></div><span className="text-xs text-gray-500">{assetNames[rule.asset_type] || rule.asset_type}</span></div><dl className="mt-4 grid grid-cols-2 gap-2 text-xs"><div><dt className="text-gray-600">数据来源</dt><dd className="mt-1 text-gray-400">{rule.data_source}</dd></div><div><dt className="text-gray-600">用户时区</dt><dd className="mt-1 text-gray-400">{rule.user_timezone}</dd></div><div><dt className="text-gray-600">检查频率</dt><dd className="mt-1 text-gray-400">每 {formatSeconds(rule.check_frequency_seconds)}</dd></div><div><dt className="text-gray-600">冷却时间</dt><dd className="mt-1 text-gray-400">{formatSeconds(rule.cooldown_seconds)}</dd></div></dl><div className="mt-4 flex justify-end gap-2 border-t border-[#28344c] pt-3"><button type="button" onClick={onToggle} className="rounded border border-[#32415d] px-2.5 py-1.5 text-xs text-gray-300">{rule.enabled ? '停用' : '启用'}</button></div></article>
}

function AlertCard({ alert, onRead }: { alert: ResearchAlert; onRead: () => void }) {
  const unread = !alert.read_at && alert.status !== 'read'
  return <article className={`rounded-xl border p-4 ${unread ? 'border-amber-500/30 bg-amber-500/5' : 'border-[#28344c] bg-[#131824]'}`}><div className="flex flex-wrap items-start justify-between gap-3"><div><div className="flex items-center gap-2"><strong className="text-sm text-gray-200">监测规则触发</strong><span className="rounded border border-[#32415d] px-1.5 py-0.5 text-xs text-gray-500">规则 v{alert.rule_version}</span>{unread && <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-xs text-amber-200">未读</span>}</div><p className="mt-2 text-xs text-gray-400">{alert.message || `观测值 ${alert.observed_value ?? '—'}，比较值 ${alert.comparison_value ?? '—'}`}</p><p className="mt-2 text-xs text-gray-600">数据时间 {formatDateTime(alert.data_at)} · 评估时间 {formatDateTime(alert.evaluated_at)} · 触发时间 {formatDateTime(alert.triggered_at)}</p></div><span className="text-xs text-gray-500">{assetNames[alert.asset_type || ''] || alert.asset_type || '多资产'}</span></div><div className="mt-3 flex gap-3 text-xs">{alert.detail_url && <Link to={alert.detail_url} className="text-[#9eb5ff] hover:text-white">查看研究详情</Link>}{unread && <button type="button" onClick={onRead} className="text-gray-400 hover:text-white">标记已读</button>}</div></article>
}

function formatSeconds(seconds: number): string {
  if (seconds >= 86400 && seconds % 86400 === 0) return `${seconds / 86400} 天`
  if (seconds >= 3600 && seconds % 3600 === 0) return `${seconds / 3600} 小时`
  if (seconds >= 60 && seconds % 60 === 0) return `${seconds / 60} 分钟`
  return `${seconds} 秒`
}

function formatDateTime(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function Loading() { return <div className="flex min-h-48 items-center justify-center text-xs text-gray-600">正在加载…</div> }
function Empty({ text }: { text: string }) { return <div className="flex min-h-48 items-center justify-center rounded-xl border border-[#28344c] bg-[#171e2d] p-6 text-center text-xs text-gray-500">{text}</div> }
