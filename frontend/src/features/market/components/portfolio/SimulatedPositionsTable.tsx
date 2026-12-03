import { useEffect, useState, type FormEvent } from 'react'
import {
  addResearchPosition,
  deleteResearchPosition,
  updateResearchPosition,
  type AssetScope,
  type P6Position,
  type P6PositionInput,
  type PortfolioId,
  type PortfolioPositionsContract,
  type PositionDirection,
} from '@/api/portfolio'
import { panelClass, primaryButtonClass, secondaryButtonClass } from './common'

const assetNames: Record<AssetScope, string> = {
  china_government_bond: '中国国债',
  credit_bond: '信用债',
  china_government_bond_futures: '国债期货',
  us_treasury: '美债',
}

export function SimulatedPositionsTable({
  portfolioId,
  contract,
  readOnly,
  onChanged,
}: {
  portfolioId: PortfolioId
  contract: PortfolioPositionsContract
  readOnly: boolean
  onChanged: (contract: PortfolioPositionsContract) => void
}) {
  const [editing, setEditing] = useState<P6Position | null>(null)
  const [showForm, setShowForm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function remove(position: P6Position) {
    if (!window.confirm(`确定删除模拟持仓 ${position.instrument_id} 吗？`)) return
    setBusy(true); setError('')
    try {
      onChanged(await deleteResearchPosition(portfolioId, position.id, contract.portfolio.version))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '删除持仓失败')
    } finally { setBusy(false) }
  }

  return <section className={`${panelClass} overflow-hidden`}>
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#2a2a2e] px-4 py-3.5">
      <div><h2 className="text-sm font-medium text-gray-200">模拟持仓明细</h2><p className="mt-1 text-[11px] text-gray-500">具体标的、方向、币种和数量语义独立保存；不代表真实账户</p></div>
      {!readOnly && <button type="button" className={primaryButtonClass} disabled={busy} onClick={() => { setEditing(null); setShowForm(true) }}>新增模拟持仓</button>}
    </div>
    {error && <p role="alert" className="m-4 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-200">{error}</p>}
    {showForm && <PositionForm portfolioId={portfolioId} contract={contract} position={editing} onCancel={() => setShowForm(false)} onSaved={(next) => { onChanged(next); setShowForm(false); setEditing(null) }} />}
    {!contract.positions.length ? <div className="flex min-h-36 items-center justify-center p-6 text-xs text-gray-500">暂无模拟持仓。添加至少两类资产可开展多资产研究。</div> : <div className="overflow-x-auto"><table className="w-full min-w-[900px] text-left text-xs"><thead className="bg-[#0d0d0d] text-[11px] text-gray-400"><tr>{['标的', '资产', '方向', '币种', '数量/面值/手数', '假设市值', '数据状态', ...(!readOnly ? ['操作'] : [])].map(label => <th key={label} className="px-4 py-2.5 font-medium">{label}</th>)}</tr></thead><tbody className="divide-y divide-[#252529]">{contract.positions.map(position => <tr key={String(position.id)}><td className="px-4 py-3 font-mono text-gray-200">{position.instrument_id}</td><td className="px-4 py-3 text-gray-300">{assetNames[position.asset_scope]}</td><td className="px-4 py-3 text-gray-300">{position.position_direction === 'long' ? '多头' : '空头'}</td><td className="px-4 py-3 text-gray-300">{position.original_currency}</td><td className="px-4 py-3 font-mono text-gray-300">{position.contract_count != null ? `${position.contract_count} 手` : position.face_value != null ? `面值 ${position.face_value.toLocaleString('zh-CN')}` : position.quantity != null ? `数量 ${position.quantity.toLocaleString('zh-CN')}` : '—'}</td><td className="px-4 py-3 font-mono text-gray-300">{position.market_value == null ? '—' : position.market_value.toLocaleString('zh-CN')}</td><td className="px-4 py-3 text-gray-400">{position.data_quality}</td>{!readOnly && <td className="px-4 py-3"><div className="flex gap-2"><button className="text-[#9eb5ff]" disabled={busy} onClick={() => { setEditing(position); setShowForm(true) }}>编辑</button><button className="text-red-300" disabled={busy} onClick={() => void remove(position)}>删除</button></div></td>}</tr>)}</tbody></table></div>}
  </section>
}

function PositionForm({ portfolioId, contract, position, onCancel, onSaved }: { portfolioId: PortfolioId; contract: PortfolioPositionsContract; position: P6Position | null; onCancel: () => void; onSaved: (contract: PortfolioPositionsContract) => void }) {
  const [asset, setAsset] = useState<AssetScope>('china_government_bond')
  const [instrument, setInstrument] = useState('')
  const [direction, setDirection] = useState<PositionDirection>('long')
  const [currency, setCurrency] = useState('CNY')
  const [quantity, setQuantity] = useState('')
  const [faceValue, setFaceValue] = useState('')
  const [marketValue, setMarketValue] = useState('')
  const [contractCount, setContractCount] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    setAsset(position?.asset_scope ?? 'china_government_bond')
    setInstrument(position?.instrument_id ?? '')
    setDirection(position?.position_direction === 'short' ? 'short' : 'long')
    setCurrency(position?.original_currency ?? 'CNY')
    setQuantity(position?.quantity == null ? '' : String(position.quantity))
    setFaceValue(position?.face_value == null ? '' : String(position.face_value))
    setMarketValue(position?.market_value == null ? '' : String(position.market_value))
    setContractCount(position?.contract_count == null ? '' : String(position.contract_count))
  }, [position])

  async function submit(event: FormEvent) {
    event.preventDefault()
    const code = instrument.trim().toUpperCase()
    if (!code) return setError('请输入具体标的。')
    if (asset === 'china_government_bond_futures') {
      if (!/^(TS|TF|T|TL)\d{4}$/.test(code)) return setError('期货必须填写具体 TS/TF/T/TL 合约。')
      if (!(Number(contractCount) > 0)) return setError('期货必须填写大于 0 的合约手数。')
    } else if (![quantity, faceValue, marketValue].some(value => Number(value) > 0)) {
      return setError('债券持仓至少填写数量、面值或假设市值之一。')
    }
    const input: P6PositionInput = {
      asset_scope: asset,
      instrument_id: code,
      position_direction: direction,
      original_currency: currency.trim().toUpperCase(),
      target_weight: null,
      quantity: quantity ? Number(quantity) : null,
      face_value: faceValue ? Number(faceValue) : null,
      market_value: marketValue ? Number(marketValue) : null,
      cost_basis: null,
      contract_count: contractCount ? Number(contractCount) : null,
      data_as_of: new Date().toISOString(),
      input_source: 'manual',
      data_quality: 'insufficient',
    }
    setPending(true); setError('')
    try {
      const next = position
        ? await updateResearchPosition(portfolioId, position.id, input, contract.portfolio.version)
        : await addResearchPosition(portfolioId, input, contract.portfolio.version)
      onSaved(next)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '保存持仓失败')
    } finally { setPending(false) }
  }

  return <form onSubmit={submit} className="border-b border-[#2a2a2e] bg-[#111] p-4"><div className="grid gap-3 md:grid-cols-4"><label className="grid gap-1 text-[11px] text-gray-400">资产类型<select value={asset} onChange={event => setAsset(event.target.value as AssetScope)} className="rounded border border-[#3a3a40] bg-[#0d0d0d] px-2.5 py-2 text-xs text-white"><option value="china_government_bond">中国国债</option><option value="credit_bond">信用债</option><option value="china_government_bond_futures">国债期货</option><option value="us_treasury">美债</option></select></label><Field label="具体标的"><input value={instrument} onChange={event => setInstrument(event.target.value)} required /></Field><label className="grid gap-1 text-[11px] text-gray-400">方向<select value={direction} onChange={event => setDirection(event.target.value as PositionDirection)} className="rounded border border-[#3a3a40] bg-[#0d0d0d] px-2.5 py-2 text-xs text-white"><option value="long">多头</option><option value="short">空头</option></select></label><Field label="币种"><input value={currency} maxLength={3} onChange={event => setCurrency(event.target.value.toUpperCase())} required /></Field>{asset === 'china_government_bond_futures' ? <Field label="合约手数"><input type="number" min="1" step="1" value={contractCount} onChange={event => setContractCount(event.target.value)} required /></Field> : <><Field label="数量（可选）"><input type="number" min="0" value={quantity} onChange={event => setQuantity(event.target.value)} /></Field><Field label="面值（可选）"><input type="number" min="0" value={faceValue} onChange={event => setFaceValue(event.target.value)} /></Field><Field label="假设市值（可选）"><input type="number" min="0" value={marketValue} onChange={event => setMarketValue(event.target.value)} /></Field></>}</div>{error && <p role="alert" className="mt-3 text-xs text-red-300">{error}</p>}<div className="mt-4 flex justify-end gap-2"><button type="button" className={secondaryButtonClass} disabled={pending} onClick={onCancel}>取消</button><button type="submit" className={primaryButtonClass} disabled={pending}>{pending ? '保存中…' : '保存持仓'}</button></div></form>
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="grid gap-1 text-[11px] text-gray-400">{label}<div className="[&_input]:w-full [&_input]:rounded [&_input]:border [&_input]:border-[#3a3a40] [&_input]:bg-[#0d0d0d] [&_input]:px-2.5 [&_input]:py-2 [&_input]:text-xs [&_input]:text-white">{children}</div></label>
}
