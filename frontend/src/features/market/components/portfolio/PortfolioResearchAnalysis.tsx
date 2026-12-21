import { useEffect, useMemo, useState, type FormEvent } from 'react'
import {
  calculatePortfolioRisk,
  getPortfolioRunHistory,
  runPortfolioScenario,
  type AssetScope,
  type PortfolioDetail,
  type PortfolioPositionsContract,
  type PortfolioRunHistory,
  type P6Position,
  type ResearchRiskResult,
  type RiskCalculationResponse,
  type ScenarioRunResponse,
} from '@/api/portfolio'
import { formatPercent, panelClass, primaryButtonClass, secondaryButtonClass } from './common'

const assetNames: Record<AssetScope, string> = {
  china_government_bond: '中国国债',
  credit_bond: '信用债',
  china_government_bond_futures: '国债期货',
  us_treasury: '美债',
}
const stateNames: Record<string, string> = {
  missing_data: '缺少合格数据',
  normal: '已计算', partial: '部分覆盖', degraded: '降级结果', not_calculable: '暂不可计算',
  not_applicable: '不适用', not_enabled: '未开放', failed: '计算失败',
}

function inferAssetScope(category: string): AssetScope | null {
  const value = category.toLowerCase()
  if (/期货|futures/.test(value)) return 'china_government_bond_futures'
  if (/美债|us\s*treasury/.test(value)) return 'us_treasury'
  if (/信用|credit/.test(value)) return 'credit_bond'
  if (/国债|government/.test(value)) return 'china_government_bond'
  return null
}

function buildContract(portfolio: PortfolioDetail): { contract: PortfolioPositionsContract | null; missing: string[] } {
  const mode = portfolio.portfolio_mode ?? 'target_allocation'
  const missing: string[] = []
  const positions = portfolio.holdings.flatMap<P6Position>((holding) => {
    const assetScope = holding.asset_scope ?? inferAssetScope(holding.asset_category)
    if (!assetScope) { missing.push(`${holding.bond_name}：缺少资产类型`); return [] }
    const instrument = holding.instrument_id || holding.bond_code
    if (mode === 'target_allocation') return [{
      id: holding.id,
      asset_scope: assetScope,
      instrument_id: instrument,
      position_direction: 'neutral_or_not_applicable' as const,
      original_currency: holding.original_currency || portfolio.base_currency || 'CNY',
      target_weight: holding.weight_pct,
      input_source: 'legacy_csv' as const,
      data_quality: 'insufficient' as const,
      version: portfolio.version,
    }]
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
    return [{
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
    }]
  })
  if (mode === 'simulated_position' && missing.length) return { contract: null, missing }
  return {
    contract: {
      portfolio: {
        id: String(portfolio.id), mode, name: portfolio.name,
        base_currency: portfolio.base_currency || 'CNY', hypothetical_capital: portfolio.size_amount || null,
        as_of: `${portfolio.as_of_date}T00:00:00+08:00`, input_source: 'manual', version: portfolio.version,
      },
      positions,
    },
    missing,
  }
}

export function PortfolioResearchAnalysis({ portfolio, contract }: { portfolio: PortfolioDetail; contract?: PortfolioPositionsContract }) {
  const [tab, setTab] = useState<'risk' | 'scenario'>('risk')
  const [risk, setRisk] = useState<RiskCalculationResponse | null>(null)
  const [scenario, setScenario] = useState<ScenarioRunResponse | null>(null)
  const [history, setHistory] = useState<PortfolioRunHistory>({ risk_runs: [], scenario_runs: [] })
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const built = useMemo(
    () => contract ? { contract, missing: [] as string[] } : buildContract(portfolio),
    [contract, portfolio],
  )

  useEffect(() => {
    let active = true
    void getPortfolioRunHistory(portfolio.id)
      .then(value => { if (active) setHistory(value) })
      .catch(() => { if (active) setHistory({ risk_runs: [], scenario_runs: [] }) })
    return () => { active = false }
  }, [portfolio.id, portfolio.version, risk?.run_id, scenario?.run_id])

  async function calculateRisk() {
    if (!built.contract) return
    setLoading(true); setError('')
    try {
      const result = await calculatePortfolioRisk(portfolio.id, built.contract, new Date().toISOString())
      setRisk(result); setScenario(null)
    } catch (reason) { setError(reason instanceof Error ? reason.message : '风险计算失败') }
    finally { setLoading(false) }
  }

  const tabs = [{ key: 'risk' as const, label: '风险分析' }, { key: 'scenario' as const, label: '情景分析' }]
  return <section className={`${panelClass} overflow-hidden`}>
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#2a2a2e] px-4 py-3"><div><h2 className="text-sm font-medium text-gray-200">风险与情景研究</h2><p className="mt-1 text-[11px] text-gray-500">{(portfolio.portfolio_mode ?? 'target_allocation') === 'target_allocation' ? '目标配置组合仅分析配置结构，不生成绝对持仓风险金额。' : '模拟持仓按可验证参数计算；缺失风险不会补零。'}</p></div><nav className="flex rounded-lg border border-[#343438] p-0.5">{tabs.map(item => <button key={item.key} type="button" onClick={() => setTab(item.key)} className={`rounded-md px-3 py-1.5 text-xs ${tab === item.key ? 'bg-white text-black' : 'text-gray-500'}`}>{item.label}</button>)}</nav></div>
    <div className="space-y-4 p-4">
      <p className="text-xs text-amber-200">仅供研究，不代表真实持仓，未获得正式使用资格。测试参数计算仅用于公式验证。</p>
      {built.missing.length > 0 && <div className="rounded-lg border border-amber-500/25 bg-amber-500/5 p-3"><strong className="text-xs text-amber-200">风险契约不完整</strong><ul className="mt-2 space-y-1 text-[11px] text-gray-400">{built.missing.map(item => <li key={item}>• {item}</li>)}</ul></div>}
      {error && <p role="alert" className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-200">{error}</p>}
      {tab === 'risk' ? <RiskPanel risk={risk} canCalculate={Boolean(built.contract)} loading={loading} onCalculate={() => void calculateRisk()} /> : <ScenarioPanel portfolio={portfolio} risk={risk} result={scenario} loading={loading} onLoading={setLoading} onError={setError} onResult={setScenario} />}
      <RunHistory history={history} />
    </div>
  </section>
}

function RunHistory({ history }: { history: PortfolioRunHistory }) {
  const runs = [
    ...history.risk_runs.map(item => ({ ...item, kind: '风险' })),
    ...history.scenario_runs.map(item => ({ ...item, kind: '情景' })),
  ].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))).slice(0, 5)
  if (!runs.length) return null
  return <div className="border-t border-[#2a2a2e] pt-3"><div className="mb-2 text-[11px] text-gray-500">最近运行记录（可追溯组合版本）</div><div className="space-y-1">{runs.map(item => <div key={`${item.kind}-${item.id}`} className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-[#0d0d0d] px-3 py-2 text-[10px]"><span className="text-gray-400">{item.kind} · v{item.portfolio_version} · {stateNames[item.status] || item.status}</span><span className="font-mono text-gray-600">{formatDateTime(item.created_at)}</span></div>)}</div></div>
}

function RiskPanel({ risk, canCalculate, loading, onCalculate }: { risk: RiskCalculationResponse | null; canCalculate: boolean; loading: boolean; onCalculate: () => void }) {
  if (!risk) return <div className="flex min-h-40 flex-col items-center justify-center gap-3 text-center"><p className="max-w-lg text-xs leading-5 text-gray-500">需要可追溯现金流、久期、凸性及适用的利差久期、CTD、转换因子、保证金和汇率。没有合格风险参数时将返回“缺少合格数据”（missing_data）。</p><button type="button" disabled={!canCalculate || loading} onClick={onCalculate} className={primaryButtonClass}>{loading ? '计算中…' : '检查风险覆盖'}</button></div>
  const rows = risk.summaries.length ? risk.summaries : risk.results
  return <><div className="flex flex-wrap items-center justify-between gap-2"><p className="text-[11px] text-gray-500">计算版本 {risk.calculation_version} · 估值时点 {formatDateTime(risk.valuation_as_of)}</p><button type="button" disabled={loading} onClick={onCalculate} className={secondaryButtonClass}>重新检查</button></div>{rows.length ? <div className="overflow-x-auto"><table className="w-full min-w-[880px] text-left text-xs"><thead className="text-[10px] text-gray-500"><tr><th className="px-3 py-2">资产 / 因子</th><th className="px-3 py-2">指标</th><th className="px-3 py-2">方向口径</th><th className="px-3 py-2">结果</th><th className="px-3 py-2">覆盖</th><th className="px-3 py-2">状态 / 原因</th></tr></thead><tbody className="divide-y divide-[#252529]">{rows.map((item, index) => <RiskRow key={`${item.risk_factor}-${item.risk_direction}-${index}`} item={item} />)}</tbody></table></div> : <div className="rounded-lg border border-[#303034] bg-[#0d0d0d] p-4 text-xs text-gray-400">目标配置组合没有绝对持仓风险金额。可继续查看资产配置与集中度；若要计算 DV01/CS01，请创建包含具体标的、方向、面值或手数及合格参数的模拟持仓组合。</div>}{risk.limitations.length > 0 && <p className="text-[10px] leading-4 text-gray-600">限制：{risk.limitations.join('；')}</p>}</>
}

function RiskRow({ item }: { item: ResearchRiskResult }) {
  const coverage = item.coverage
  const coverageText = coverage ? `${coverage.covered_instrument_count}/${coverage.total_instrument_count}${coverage.denominator ? ` · ${formatPercent((coverage.numerator || 0) / coverage.denominator * 100)}` : ''}` : '—'
  return <tr><td className="px-3 py-3"><div className="text-gray-300">{assetNames[item.asset_scope]}</div><div className="mt-1 font-mono text-[10px] text-gray-600">{item.risk_factor}</div></td><td className="px-3 py-3 text-gray-300">{item.risk_type}</td><td className="px-3 py-3 text-gray-400">{item.risk_direction === 'net_exposure' ? '净敞口' : item.risk_direction === 'gross_absolute_exposure' ? '总绝对敞口' : item.risk_direction}</td><td className="px-3 py-3 font-mono text-gray-200">{item.value === null ? '—' : `${item.value.toLocaleString('zh-CN')} ${item.unit}`}</td><td className="px-3 py-3 text-gray-400">{coverageText}</td><td className="px-3 py-3"><span className="text-gray-300">{stateNames[item.result_state] || item.result_state}</span>{item.missing_reason && <div className="mt-1 max-w-72 text-[10px] text-amber-200">{item.missing_reason}</div>}</td></tr>
}

function ScenarioPanel({ portfolio, risk, result, loading, onLoading, onError, onResult }: { portfolio: PortfolioDetail; risk: RiskCalculationResponse | null; result: ScenarioRunResponse | null; loading: boolean; onLoading: (value: boolean) => void; onError: (value: string) => void; onResult: (value: ScenarioRunResponse) => void }) {
  const [name, setName] = useState('收益率平行上移')
  const [factor, setFactor] = useState('cny.government_yield')
  const [shock, setShock] = useState('10')
  const unit = factor === 'cffex.futures_price' || factor === 'fx.usdcny_spot' ? 'percent' : 'bp'
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!risk) return
    onLoading(true); onError('')
    try {
      onResult(await runPortfolioScenario(portfolio.id, {
        portfolio_version: portfolio.version,
        valuation_as_of: risk.valuation_as_of,
        risk_run_id: risk.run_id,
        risk_parameter_snapshot_id: `no-qualified-parameters:${portfolio.version}`,
        scenario: { scenario_type: 'user_defined', name, version: 1, shocks: [{ risk_factor: factor, shock_value: Number(shock), shock_unit: unit }], parameter_source: 'user_assumption', validation_state: 'confirmed', effective_from: new Date().toISOString().slice(0, 10) },
      }))
    } catch (reason) { onError(reason instanceof Error ? reason.message : '情景计算失败') }
    finally { onLoading(false) }
  }
  if (!risk) return <div className="flex min-h-40 items-center justify-center text-center text-xs text-gray-500">请先在“风险分析”中检查覆盖，情景计算只使用已返回的确定性敏感度。</div>
  return <><form onSubmit={submit} className="grid gap-3 md:grid-cols-4"><label className="grid gap-1 text-[11px] text-gray-500">情景名称<input value={name} onChange={e => setName(e.target.value)} className="rounded-lg border border-[#343438] bg-[#0d0d0d] px-3 py-2 text-xs text-white" required /></label><label className="grid gap-1 text-[11px] text-gray-500 md:col-span-2">风险因子<select value={factor} onChange={e => setFactor(e.target.value)} className="rounded-lg border border-[#343438] bg-[#0d0d0d] px-3 py-2 text-xs text-white"><option value="cny.government_yield">中国国债收益率</option><option value="cny.credit_spread">信用利差</option><option value="cffex.futures_yield">国债期货隐含利率</option><option value="cffex.futures_price">国债期货价格</option><option value="usd.treasury_yield">美债收益率</option><option value="fx.usdcny_spot">USD/CNY 即期</option></select></label><label className="grid gap-1 text-[11px] text-gray-500">冲击（{unit}）<input type="number" step="any" value={shock} onChange={e => setShock(e.target.value)} className="rounded-lg border border-[#343438] bg-[#0d0d0d] px-3 py-2 text-xs text-white" required /></label><div className="md:col-span-4 flex items-center justify-between gap-3"><p className="text-[10px] text-gray-600">用户确认的规则冲击；结果是一阶近似，不是预测、完整重估或实际 PnL。</p><button type="submit" disabled={loading} className={primaryButtonClass}>{loading ? '计算中…' : '执行情景'}</button></div></form>{result && <div className="space-y-3 border-t border-[#2a2a2e] pt-4"><div className="flex items-center justify-between"><strong className="text-xs text-gray-300">情景结果 · {stateNames[result.status] || result.status}</strong><span className="text-[10px] text-gray-600">{result.calculation_version}</span></div><div className="grid gap-2 md:grid-cols-3">{Object.entries(result.totals_by_currency).map(([currency, value]) => <div key={currency} className="rounded-lg border border-[#303034] bg-[#0d0d0d] p-3"><div className="text-[10px] text-gray-600">已覆盖部分 · {currency}</div><div className="mt-1 font-mono text-sm text-gray-200">{value.toLocaleString('zh-CN')}</div></div>)}</div>{!Object.keys(result.totals_by_currency).length && <p className="rounded-lg border border-amber-500/25 bg-amber-500/5 p-3 text-xs text-amber-100">当前风险参数不足，未生成情景损益；缺失部分没有按零处理。</p>}<p className="text-[10px] leading-4 text-gray-600">限制：{result.limitations.join('；')}</p></div>}</>
}

function formatDateTime(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}
