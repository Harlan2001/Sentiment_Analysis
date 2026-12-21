import { fetchCreditSpreadOverview } from '@/api/creditSpread'
import { fetchFuturesOverview } from '@/api/futures'
import { fetchMarketPanel } from '@/api/market'
import { fetchTreasurySpread } from '@/api/treasury'
import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import type { SingleAssetScope } from '../MarketAssetResearchView'

function shortDate(raw?: string | null): string {
  if (!raw) return ''
  return raw.length >= 10 ? raw.slice(5, 10) : raw
}

export function MarketQuotesPanel({
  activeAsset,
  activeTenor,
  activeVariety,
  onSelectInstrument,
}: {
  activeAsset: SingleAssetScope
  activeTenor: string
  activeVariety: string
  onSelectInstrument: (asset: SingleAssetScope, opts: { tenor?: string; variety?: string }) => void
}) {
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({})
  const toggleGroup = (key: string) => setCollapsed((prev) => ({ ...prev, [key]: !prev[key] }))

  const cgbQ = useQuery({
    queryKey: ['market-quotes', 'cgb'],
    queryFn: fetchMarketPanel,
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const creditQ = useQuery({
    queryKey: ['market-quotes', 'credit-10y'],
    queryFn: () => fetchCreditSpreadOverview('10Y'),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const futuresQ = useQuery({
    queryKey: ['market-quotes', 'futures'],
    queryFn: fetchFuturesOverview,
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const ustQ = useQuery({
    queryKey: ['market-quotes', 'ust-10y'],
    queryFn: () => fetchTreasurySpread('10Y'),
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  const cgbItems = (cgbQ.data?.yields.items ?? []).filter((row) =>
    ['1Y', '2Y', '3Y', '5Y', '7Y', '10Y', '30Y'].includes(row.period)
  )
  const creditTerms = ['1Y', '2Y', '3Y', '5Y', '7Y', '10Y']
  const creditTermMap = useMemo(() => {
    const map = new Map<string, { spread_bp: number; credit: number }>()
    for (const row of creditQ.data?.term_structure ?? []) {
      map.set(row.term, { spread_bp: row.spread_bp, credit: row.credit })
    }
    return map
  }, [creditQ.data?.term_structure])

  const futuresItems = futuresQ.data?.comparison ?? []
  const futuresCodes = ['TS', 'TF', 'T', 'TL'] as const
  const ustTerms = ['2Y', '5Y', '10Y', '30Y']

  return (
    <div className="tv-quotes-panel">
      {/* 中国国债 */}
      <div className="tv-quote-group">
        <button type="button" className="tv-quote-group-head" onClick={() => toggleGroup('cgb')}>
          <span>{collapsed.cgb ? '▸' : '▾'} 中国国债</span>
          <small>{shortDate(cgbQ.data?.yields.data_as_of) || '收益率 %'}</small>
        </button>
        {!collapsed.cgb && (
          <ul className="tv-quote-rows">
            {cgbItems.length === 0 ? (
              <li className="tv-quote-empty">{cgbQ.isLoading ? '加载中...' : '暂无数据'}</li>
            ) : (
              cgbItems.map((row) => {
                const isActive = activeAsset === 'cgb' && activeTenor === row.period
                const tone = row.diff_bp > 0 ? 'up' : row.diff_bp < 0 ? 'down' : 'flat'
                return (
                  <li key={row.period}>
                    <button
                      type="button"
                      className={'tv-quote-row' + (isActive ? ' active' : '')}
                      onClick={() => onSelectInstrument('cgb', { tenor: row.period })}
                    >
                      <span className="tv-quote-sym">CGB {row.period}</span>
                      <strong>{row.value.toFixed(3)}%</strong>
                      <em className={`tone-${tone}`}>
                        {row.diff_bp > 0 ? '+' : ''}
                        {row.diff_bp.toFixed(1)}bp
                      </em>
                    </button>
                  </li>
                )
              })
            )}
          </ul>
        )}
      </div>

      {/* 信用利差 */}
      <div className="tv-quote-group">
        <button type="button" className="tv-quote-group-head" onClick={() => toggleGroup('credit')}>
          <span>{collapsed.credit ? '▸' : '▾'} 信用债整体利差</span>
          <small>{shortDate(creditQ.data?.latest?.date) || 'bp'}</small>
        </button>
        {!collapsed.credit && (
          <ul className="tv-quote-rows">
            {creditTerms.map((term) => {
              const isActive = activeAsset === 'credit' && activeTenor === term
              const ts = creditTermMap.get(term)
              const spreadVal = ts?.spread_bp ?? (term === '10Y' ? creditQ.data?.latest?.spread_bp : null)
              const yieldVal = ts?.credit ?? (term === '10Y' ? creditQ.data?.latest?.credit : null)
              return (
                <li key={term}>
                  <button
                    type="button"
                    className={'tv-quote-row' + (isActive ? ' active' : '')}
                    onClick={() => onSelectInstrument('credit', { tenor: term })}
                  >
                    <span className="tv-quote-sym">信用利差 {term}</span>
                    <strong>{spreadVal != null ? `${spreadVal.toFixed(1)}bp` : '—'}</strong>
                    <em className="tone-flat">{yieldVal != null ? `${yieldVal.toFixed(2)}%` : '整体口径'}</em>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>

      {/* 国债期货 */}
      <div className="tv-quote-group">
        <button type="button" className="tv-quote-group-head" onClick={() => toggleGroup('futures')}>
          <span>{collapsed.futures ? '▸' : '▾'} 国债期货多空比</span>
          <small>{shortDate(futuresQ.data?.trade_date) || '前20会员'}</small>
        </button>
        {!collapsed.futures && (
          <ul className="tv-quote-rows">
            {futuresCodes.map((code) => {
              const row = futuresItems.find((c) => c.variety === code)
              const isActive = activeAsset === 'futures' && activeVariety === code
              const net = row ? row.long_total - row.short_total : null
              return (
                <li key={code}>
                  <button
                    type="button"
                    className={'tv-quote-row' + (isActive ? ' active' : '')}
                    onClick={() => onSelectInstrument('futures', { variety: code })}
                  >
                    <span className="tv-quote-sym">{code} 合约</span>
                    <strong>{row?.ratio != null ? row.ratio.toFixed(3) : '—'}</strong>
                    <em className={net != null && net > 0 ? 'tone-up' : 'tone-down'}>
                      {net != null ? `${net >= 0 ? '+' : ''}${net}` : '—'}
                    </em>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>

      {/* 美债与中美利差 */}
      <div className="tv-quote-group">
        <button type="button" className="tv-quote-group-head" onClick={() => toggleGroup('ust')}>
          <span>{collapsed.ust ? '▸' : '▾'} 美债与中美利差</span>
          <small>{shortDate(ustQ.data?.latest?.date) || '收益率 %'}</small>
        </button>
        {!collapsed.ust && (
          <ul className="tv-quote-rows">
            {ustTerms.map((term) => {
              const isActive = activeAsset === 'ust' && activeTenor === term
              const latest10 = term === '10Y' ? ustQ.data?.latest : null
              const curvePt = (ustQ.data?.curve ?? []).find((c) => c.term === term)
              const yieldVal = latest10 ? latest10.us : (curvePt?.value ?? null)
              const clickableTerm = term === '5Y' ? '10Y' : term
              return (
                <li key={term}>
                  <button
                    type="button"
                    className={'tv-quote-row' + (isActive ? ' active' : '')}
                    onClick={() => onSelectInstrument('ust', { tenor: clickableTerm })}
                  >
                    <span className="tv-quote-sym">UST {term}</span>
                    <strong>{yieldVal != null ? `${yieldVal.toFixed(3)}%` : '—'}</strong>
                    <em className="tone-flat">
                      {latest10 ? `利差 ${latest10.spread_bp.toFixed(0)}bp` : curvePt ? '美债曲线' : '双边对齐'}
                    </em>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </div>
  )
}
