import { useEffect, useState, type FormEvent } from 'react'
import { Input, Modal } from '@/components/ui'
import { isPortfolioConflict, type AssetScope, type Holding, type HoldingInput, type PortfolioDetail, type PortfolioMode, type PositionDirection } from '@/api/portfolio'
import { errorMessage, primaryButtonClass, secondaryButtonClass } from './common'

type Props = {
  isOpen: boolean
  onClose: () => void
  holding?: Holding | null
  onSubmit: (input: HoldingInput) => Promise<PortfolioDetail>
  onSuccess: (detail: PortfolioDetail) => void
  portfolioMode?: PortfolioMode
}

export function HoldingFormModal({ isOpen, onClose, holding, onSubmit, onSuccess, portfolioMode = 'target_allocation' }: Props) {
  const editing = Boolean(holding)
  const [bondCode, setBondCode] = useState('')
  const [bondName, setBondName] = useState('')
  const [category, setCategory] = useState('')
  const [weight, setWeight] = useState('')
  const [yieldPct, setYieldPct] = useState('')
  const [duration, setDuration] = useState('')
  const [note, setNote] = useState('')
  const [assetScope, setAssetScope] = useState<AssetScope>('china_government_bond')
  const [direction, setDirection] = useState<PositionDirection>('long')
  const [currency, setCurrency] = useState('CNY')
  const [quantity, setQuantity] = useState('')
  const [faceValue, setFaceValue] = useState('')
  const [marketValue, setMarketValue] = useState('')
  const [contractCount, setContractCount] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!isOpen) return
    setBondCode(holding?.bond_code ?? '')
    setBondName(holding?.bond_name ?? '')
    setCategory(holding?.asset_category ?? '')
    setWeight(holding ? String(holding.weight_pct) : '')
    setYieldPct(holding?.yield_pct === null || holding?.yield_pct === undefined ? '' : String(holding.yield_pct))
    setDuration(holding?.duration_years === null || holding?.duration_years === undefined ? '' : String(holding.duration_years))
    setNote(holding?.note ?? '')
    setAssetScope(holding?.asset_scope ?? 'china_government_bond')
    setDirection(holding?.position_direction ?? 'long')
    setCurrency(holding?.original_currency ?? 'CNY')
    setQuantity(holding?.quantity == null ? '' : String(holding.quantity))
    setFaceValue(holding?.face_value == null ? '' : String(holding.face_value))
    setMarketValue(holding?.market_value == null ? '' : String(holding.market_value))
    setContractCount(holding?.contract_count == null ? '' : String(holding.contract_count))
    setPending(false)
    setError('')
  }, [isOpen, holding?.id])

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    const weightValue = Number(weight)
    const yieldValue = yieldPct.trim() === '' ? null : Number(yieldPct)
    const durationValue = duration.trim() === '' ? null : Number(duration)
    if (!bondCode.trim() || !bondName.trim()) return setError('请输入债券代码和债券名称。')
    if (!category.trim()) return setError('请输入资产分类。')
    if (portfolioMode === 'target_allocation' && (weight.trim() === '' || !Number.isFinite(weightValue) || weightValue <= 0)) {
      return setError('权重须为不小于 0 的百分数。')
    }
    if (portfolioMode === 'simulated_position') {
      if (!currency.trim()) return setError('请输入持仓原始币种。')
      if (assetScope === 'china_government_bond_futures') {
        if (!/^(TS|TF|T|TL)\d{4}$/i.test(bondCode.trim())) return setError('期货模拟持仓必须填写具体 TS/TF/T/TL 合约。')
        if (!Number.isFinite(Number(contractCount)) || Number(contractCount) <= 0) return setError('期货模拟持仓必须填写大于 0 的合约手数。')
      } else if (![quantity, faceValue, marketValue].some(value => Number.isFinite(Number(value)) && Number(value) > 0)) {
        return setError('债券模拟持仓至少需要数量、面值或假设市值之一。')
      }
    }
    if (yieldValue !== null && !Number.isFinite(yieldValue)) return setError('收益率格式不正确。')
    if (durationValue !== null && (!Number.isFinite(durationValue) || durationValue < 0)) {
      return setError('久期须为不小于 0 的数字，也可留空。')
    }

    setPending(true)
    setError('')
    try {
      const detail = await onSubmit({
        bond_code: bondCode.trim(),
        bond_name: bondName.trim(),
        asset_category: category.trim(),
        weight_pct: portfolioMode === 'target_allocation' ? weightValue : undefined,
        yield_pct: yieldValue,
        duration_years: durationValue,
        note: note.trim() || null,
        asset_scope: assetScope,
        instrument_id: bondCode.trim(),
        position_direction: portfolioMode === 'target_allocation' ? 'neutral_or_not_applicable' : direction,
        original_currency: currency.trim().toUpperCase(),
        quantity: quantity ? Number(quantity) : null,
        face_value: faceValue ? Number(faceValue) : null,
        market_value: marketValue ? Number(marketValue) : null,
        contract_count: contractCount ? Number(contractCount) : null,
        input_source: 'manual',
        data_as_of: new Date().toISOString(),
      })
      onSuccess(detail)
    } catch (reason) {
      setError(
        isPortfolioConflict(reason)
          ? '组合版本冲突，请关闭弹窗并刷新组合后重新操作。'
          : errorMessage(reason, editing ? '保存持仓失败' : '新增持仓失败'),
      )
    } finally {
      setPending(false)
    }
  }

  return (
    <Modal isOpen={isOpen} onClose={() => { if (!pending) onClose() }} title={editing ? '编辑持仓' : '新增持仓'} size="md">
      <form className="space-y-4 text-left" onSubmit={handleSubmit} noValidate>
        <div className="grid gap-4 sm:grid-cols-2">
          <Input aria-label="债券代码" label="具体标的代码" value={bondCode} onChange={(event) => setBondCode(event.target.value)} placeholder={assetScope === 'china_government_bond_futures' ? '例如：T2612' : '例如：240004'} required />
          <Input aria-label="债券名称" label="标的名称" value={bondName} onChange={(event) => setBondName(event.target.value)} placeholder="例如：24附息国债04" required />
          <label className="grid gap-1 text-sm font-medium text-gray-300">资产类型<select aria-label="资产类型" value={assetScope} onChange={event => setAssetScope(event.target.value as AssetScope)} className="rounded-lg border border-[#32415d] bg-[#131824] px-3.5 py-2.5 text-sm font-normal text-white"><option value="china_government_bond">中国国债</option><option value="credit_bond">信用债</option><option value="china_government_bond_futures">国债期货</option><option value="us_treasury">美债</option></select></label>
          <Input aria-label="资产分类" label="资产分类" value={category} onChange={(event) => setCategory(event.target.value)} placeholder="例如：国债、政策性金融债" required />
          {portfolioMode === 'target_allocation' && <Input
            aria-label="持仓权重（%）"
            label="持仓权重（%）"
            type="number"
            min="0"
            step="0.01"
            value={weight}
            onChange={(event) => setWeight(event.target.value)}
            helperText="按组合配置金额的百分数填写。"
            required
          />}
          {portfolioMode === 'simulated_position' && <><label className="grid gap-1 text-sm font-medium text-gray-300">持仓方向<select aria-label="持仓方向" value={direction} onChange={event => setDirection(event.target.value as PositionDirection)} className="rounded-lg border border-[#32415d] bg-[#131824] px-3.5 py-2.5 text-sm font-normal text-white"><option value="long">多头</option><option value="short">空头</option></select></label><Input aria-label="原始币种" label="原始币种" value={currency} onChange={event => setCurrency(event.target.value.toUpperCase())} required />{assetScope === 'china_government_bond_futures' ? <Input aria-label="合约手数" label="合约手数" type="number" min="1" step="1" value={contractCount} onChange={event => setContractCount(event.target.value)} required /> : <><Input aria-label="持仓数量" label="持仓数量（可选）" type="number" min="0" value={quantity} onChange={event => setQuantity(event.target.value)} /><Input aria-label="持仓面值" label="持仓面值（可选）" type="number" min="0" value={faceValue} onChange={event => setFaceValue(event.target.value)} /><Input aria-label="假设市值" label="假设市值（可选）" type="number" min="0" value={marketValue} onChange={event => setMarketValue(event.target.value)} /></>}</>}
          <Input aria-label="到期收益率（%）" label="到期收益率（%，可选）" type="number" step="0.0001" value={yieldPct} onChange={(event) => setYieldPct(event.target.value)} placeholder="缺失时留空" />
          <Input aria-label="持仓久期（年）" label="久期（年，可选）" type="number" min="0" step="0.01" value={duration} onChange={(event) => setDuration(event.target.value)} placeholder="缺失时留空" />
          <label className="grid gap-1 text-sm font-medium text-gray-300 sm:col-span-2">
            备注（可选）
            <textarea aria-label="持仓备注" value={note} onChange={(event) => setNote(event.target.value)} rows={2} className="rounded-lg border border-[#32415d] bg-[#131824] px-3.5 py-2.5 text-sm font-normal text-white outline-none focus:border-[#60a5fa]" />
          </label>
        </div>
        <p className="text-xs leading-5 text-gray-500">
          {portfolioMode === 'target_allocation' ? '目标权重合计不得超过 100%；未配置部分为现金。' : '模拟持仓仅用于研究。期货必须是具体合约、方向和手数；会员持仓排名不会作为用户持仓。'}
        </p>
        {error && <p role="alert" className="text-xs leading-5 text-red-300">{error}</p>}
        <div className="flex justify-end gap-2 border-t border-[#28344c] pt-4">
          <button type="button" className={secondaryButtonClass} onClick={onClose} disabled={pending}>取消</button>
          <button type="submit" className={primaryButtonClass} disabled={pending}>
            {pending ? '提交中…' : editing ? '保存持仓' : '添加持仓'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
