import React, { useEffect, useMemo, useRef, useState } from 'react'
import type { MarketDataAsset } from './MarketDataOverview'
import './market-alpha.css'

export interface QuickSymbolItem {
  id: string
  code: string
  label: string
  asset: MarketDataAsset
  assetLabel: string
  tenor?: string
  variety?: string
  keywords: string
}

export const FIXED_INCOME_SYMBOLS: QuickSymbolItem[] = [
  // 中国国债（9 个期限）
  ...(['3M', '6M', '1Y', '2Y', '3Y', '5Y', '7Y', '10Y', '30Y'] as const).map((tenor) => ({
    id: `cgb:${tenor}`,
    code: `CGB ${tenor}`,
    label: `${tenor} 中国国债收益率`,
    asset: 'cgb' as const,
    assetLabel: '中国国债',
    tenor,
    keywords: `cgb 中国国债 国债 利率债 收益率 ${tenor.toLowerCase()}`,
  })),
  // 信用债（6 个期限）
  ...(['1Y', '2Y', '3Y', '5Y', '7Y', '10Y'] as const).map((tenor) => ({
    id: `credit:${tenor}`,
    code: `CRD ${tenor}`,
    label: `${tenor} 信用利差`,
    asset: 'credit' as const,
    assetLabel: '信用债',
    tenor,
    keywords: `credit 信用债 信用利差 利差 aaa aa+ ${tenor.toLowerCase()}`,
  })),
  // 国债期货（4 个品种）
  {
    id: 'futures:TS',
    code: 'TS',
    label: '2年期国债期货（会员多空结构）',
    asset: 'futures',
    assetLabel: '国债期货',
    variety: 'TS',
    keywords: 'futures ts 2y 2年期 国债期货 期货 持仓 多空比',
  },
  {
    id: 'futures:TF',
    code: 'TF',
    label: '5年期国债期货（会员多空结构）',
    asset: 'futures',
    assetLabel: '国债期货',
    variety: 'TF',
    keywords: 'futures tf 5y 5年期 国债期货 期货 持仓 多空比',
  },
  {
    id: 'futures:T',
    code: 'T',
    label: '10年期国债期货（会员多空结构）',
    asset: 'futures',
    assetLabel: '国债期货',
    variety: 'T',
    keywords: 'futures t 10y 10年期 国债期货 期货 持仓 多空比 主力',
  },
  {
    id: 'futures:TL',
    code: 'TL',
    label: '30年期国债期货（会员多空结构）',
    asset: 'futures',
    assetLabel: '国债期货',
    variety: 'TL',
    keywords: 'futures tl 30y 30年期 超长端 国债期货 期货 持仓 多空比',
  },
  // 美债（3 个期限）
  ...(['2Y', '5Y', '10Y', '30Y'] as const).map((tenor) => ({
    id: `ust:${tenor}`,
    code: `UST ${tenor}`,
    label: `${tenor} 美国国债收益率与中美利差`,
    asset: 'ust' as const,
    assetLabel: '美债',
    tenor,
    keywords: `ust us treasury 美债 美国国债 中美利差 ${tenor.toLowerCase()}`,
  })),
]

interface Props {
  open: boolean
  onClose: () => void
  onSelect: (asset: MarketDataAsset, context?: { tenor?: string; variety?: string }) => void
}

/**
 * TradingView 风格原生 <dialog> 快捷品种切换器（Ctrl+K / Cmd+K）：
 * - 纯前端索引四资产 22 个固定品种，无需额外后端检索接口；
 * - 使用原生 showModal() + closedby="any" 托管焦点的切换与归还。
 */
export const SymbolQuickSwitcher: React.FC<Props> = ({ open, onClose, onSelect }) => {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return FIXED_INCOME_SYMBOLS
    const tokens = q.split(/\s+/).filter(Boolean)
    return FIXED_INCOME_SYMBOLS.filter((item) => {
      const haystack = `${item.code} ${item.label} ${item.assetLabel} ${item.keywords}`.toLowerCase()
      return tokens.every((token) => haystack.includes(token))
    })
  }, [query])

  useEffect(() => {
    setActiveIndex(0)
  }, [query, open])

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    dialog.setAttribute('closedby', 'any')
    if (open) {
      setQuery('')
      setActiveIndex(0)
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') {
          dialog.showModal()
        } else {
          dialog.setAttribute('open', '')
        }
      }
      requestAnimationFrame(() => inputRef.current?.focus())
    } else if (dialog.open) {
      if (typeof dialog.close === 'function') {
        dialog.close()
      } else {
        dialog.removeAttribute('open')
      }
    }
  }, [open])

  const commitSelection = (item: QuickSymbolItem) => {
    onSelect(item.asset, { tenor: item.tenor, variety: item.variety })
    onClose()
  }

  const handleKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setActiveIndex((prev) => (filtered.length ? (prev + 1) % filtered.length : 0))
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActiveIndex((prev) => (filtered.length ? (prev - 1 + filtered.length) % filtered.length : 0))
    } else if (event.key === 'Enter' && filtered[activeIndex]) {
      event.preventDefault()
      commitSelection(filtered[activeIndex])
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="quick-switcher-dialog"
      aria-label="快捷品种切换"
      onClose={onClose}
    >
      <div className="quick-switcher-search">
        <span aria-hidden="true">⌕</span>
        <input
          ref={inputRef}
          type="text"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="输入品种或期限快速切换（如 10Y、TL、信用债、美债 2Y）…"
          aria-label="搜索固收品种"
        />
        <button
          type="button"
          className="compliance-dialog-close"
          aria-label="关闭品种切换器"
          onClick={onClose}
        >
          ×
        </button>
      </div>

      <div className="quick-switcher-list" role="listbox" aria-label="匹配品种列表">
        {filtered.length === 0 ? (
          <div className="p-6 text-center text-xs text-[#7c879c]">
            未找到匹配品种，试试输入 10Y、30Y、T、TL、信用或美债
          </div>
        ) : (
          filtered.map((item, idx) => (
            <button
              key={item.id}
              type="button"
              role="option"
              aria-selected={idx === activeIndex}
              className={`quick-switcher-item${idx === activeIndex ? ' is-selected' : ''}`}
              onMouseEnter={() => setActiveIndex(idx)}
              onClick={() => commitSelection(item)}
            >
              <span className="quick-switcher-item-main">
                <span className="quick-switcher-item-code">{item.code}</span>
                <span>{item.label}</span>
              </span>
              <span className="quick-switcher-item-asset">{item.assetLabel}</span>
            </button>
          ))
        )}
      </div>

      <footer className="quick-switcher-foot">
        <span>↑↓ 选择 · Enter 进入终端 · Esc 关闭</span>
        <span>共 {filtered.length} 个固收品种</span>
      </footer>
    </dialog>
  )
}

export default SymbolQuickSwitcher
