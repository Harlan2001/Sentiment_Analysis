import { useMemo, useState } from 'react'
import { useQueries } from '@tanstack/react-query'
import ReactECharts from '@/components/ECharts'
import { fetchMacroData, fetchMarketPanel } from '@/api/market'
import { fetchCreditSpreadOverview } from '@/api/creditSpread'
import { fetchFuturesTrend } from '@/api/futures'
import { fetchTreasurySpread } from '@/api/treasury'
import { fetchResearchMarket } from '@/api/researchMarket'
import { Skeleton } from '@/components/ui'

export interface CompareCatalogItem {
  key: string
  group: '中国国债' | '信用利差' | '国债期货' | '美债与利差' | '宏观指标'
  label: string
  unit: string
}

export interface LoadedCompareSeries {
  key: string
  label: string
  unit: string
  color: string
  dates: string[]
  values: Array<number | null>
}

export const COMPARE_PALETTE = ['var(--chart-1)', 'var(--chart-3)', 'var(--chart-4)', 'var(--sem-up)', 'var(--chart-6)', 'var(--sem-down)']

const STATIC_CATALOG: CompareCatalogItem[] = [
  ...(['3M', '6M', '1Y', '2Y', '3Y', '5Y', '7Y', '10Y', '30Y'] as const).map((t) => ({
    key: `cgb:${t}`,
    group: '中国国债' as const,
    label: `中国国债 ${t}`,
    unit: '%',
  })),
  ...(['1Y', '2Y', '3Y', '5Y', '7Y', '10Y'] as const).map((t) => ({
    key: `credit:${t}`,
    group: '信用利差' as const,
    label: `信用利差 ${t}`,
    unit: 'bp',
  })),
  ...(
    [
      ['TS', '2年期(TS)'],
      ['TF', '5年期(TF)'],
      ['T', '10年期(T)'],
      ['TL', '30年期(TL)'],
    ] as const
  ).map(([code, name]) => ({
    key: `futures:${code}`,
    group: '国债期货' as const,
    label: `期货 ${name} 多空比`,
    unit: '',
  })),
  ...(['2Y', '5Y', '10Y', '30Y'] as const).map((t) => ({
    key: `ust:${t}`,
    group: '美债与利差' as const,
    label: `美债 ${t} 收益率`,
    unit: '%',
  })),
  ...(['2Y', '5Y', '10Y', '30Y'] as const).map((t) => ({
    key: `spread:${t}`,
    group: '美债与利差' as const,
    label: `中美利差 ${t}`,
    unit: 'bp',
  })),
]

export function buildCompareCatalog(macroIndicators: Array<{ code: string; name: string }> = []): CompareCatalogItem[] {
  const macroItems: CompareCatalogItem[] = macroIndicators.map((m) => ({
    key: `macro:${m.code}`,
    group: '宏观指标',
    label: m.name,
    unit: m.name.includes('增速') || m.name.includes('%') ? '%' : '',
  }))
  return [...STATIC_CATALOG, ...macroItems]
}

async function fetchSymbolSeries(key: string): Promise<{ dates: string[]; values: Array<number | null> }> {
  const [kind, arg] = key.split(':')
  if (kind === 'cgb') {
    try {
      const snap = await fetchResearchMarket('cn_gov_bond', arg || '10Y', 250)
      const inst = snap.instruments.find((i) => i.selector === arg) ?? snap.instruments[0]
      const pts = (inst?.series ?? []).filter((p) => p.value !== null)
      if (pts.length > 0) {
        return {
          dates: pts.map((p) => p.observed_at.slice(0, 10)),
          values: pts.map((p) => p.value),
        }
      }
    } catch {
      // fallback to market panel sparkline
    }
    const panel = await fetchMarketPanel()
    const row = panel.yields.items.find((r) => r.period === arg)
    return row ? { dates: row.sparkline.dates, values: row.sparkline.values } : { dates: [], values: [] }
  }
  if (kind === 'credit') {
    const res = await fetchCreditSpreadOverview(arg || '10Y')
    const s = res.series ?? []
    return { dates: s.map((p) => p.date), values: s.map((p) => p.spread_bp) }
  }
  if (kind === 'futures') {
    const res = await fetchFuturesTrend(arg || 'T', 250)
    const s = res.series ?? []
    return { dates: s.map((p) => p.date), values: s.map((p) => p.ratio) }
  }
  if (kind === 'ust' || kind === 'spread') {
    const res = await fetchTreasurySpread(arg || '10Y')
    const s = res.series ?? []
    return {
      dates: s.map((p) => p.date),
      values: s.map((p) => (kind === 'spread' ? p.spread_bp : p.us)),
    }
  }
  if (kind === 'macro') {
    const res = await fetchMacroData([arg], '202201', '202612')
    const pts = res.indicators?.[0]?.data ?? []
    return {
      dates: pts.map((p: { datestr: string }) => p.datestr),
      values: pts.map((p: { value: number | null }) => p.value),
    }
  }
  return { dates: [], values: [] }
}

export function useCompareSeriesLoader(selectedKeys: string[], catalog: CompareCatalogItem[]): LoadedCompareSeries[] {
  const results = useQueries({
    queries: selectedKeys.map((key) => ({
      queryKey: ['market-dynamic-compare', key],
      queryFn: () => fetchSymbolSeries(key),
      staleTime: 5 * 60 * 1000,
      retry: false,
    })),
  })

  return useMemo(() => {
    const out: LoadedCompareSeries[] = []
    selectedKeys.forEach((key, idx) => {
      const data = results[idx]?.data
      if (!data || data.dates.length === 0) return
      const item = catalog.find((c) => c.key === key)
      out.push({
        key,
        label: item?.label ?? key,
        unit: item?.unit ?? '',
        color: COMPARE_PALETTE[idx % COMPARE_PALETTE.length],
        dates: data.dates,
        values: data.values,
      })
    })
    return out
  }, [selectedKeys, results, catalog])
}

/** 将日频或月频对比序列对齐到主图 X 轴日期 */
export function alignSeriesToDates(
  baseDates: string[],
  compDates: string[],
  compValues: Array<number | null>,
  asOfYear: string
): Array<number | null> {
  const dailyMap = new Map<string, number | null>()
  const monthlyPoints: Array<{ ym: string; value: number }> = []

  const normDay = (d: string) => {
    const s = d.trim()
    if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s
    if (/^\d{4}\/\d{2}\/\d{2}$/.test(s)) return s.replace(/\//g, '-')
    if (/^\d{8}$/.test(s)) return `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}`
    if (/^\d{2}-\d{2}$/.test(s) && /^\d{4}$/.test(asOfYear)) return `${asOfYear}-${s}`
    return s
  }

  const parseYearMonth = (raw: string): string | null => {
    const s = raw.trim()
    if (/^\d{4}-\d{2}$/.test(s)) return s
    if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s.slice(0, 7)
    if (/^\d{6}$/.test(s)) return `${s.slice(0, 4)}-${s.slice(4, 6)}`
    if (/^\d{8}$/.test(s)) return `${s.slice(0, 4)}-${s.slice(4, 6)}`
    const cn = s.match(/^(\d{4})年(\d{1,2})月/)
    if (cn) return `${cn[1]}-${cn[2].padStart(2, '0')}`
    return null
  }

  let hasDaily = false
  compDates.forEach((raw, idx) => {
    const val = compValues[idx] ?? null
    const d = normDay(raw)
    if (/^\d{4}-\d{2}-\d{2}$/.test(d)) {
      hasDaily = true
      dailyMap.set(d, val)
      dailyMap.set(d.slice(5), val)
    } else if (/^\d{2}-\d{2}$/.test(d)) {
      hasDaily = true
      dailyMap.set(d, val)
    }
    const ym = parseYearMonth(raw)
    if (ym && val !== null && Number.isFinite(val)) {
      monthlyPoints.push({ ym, value: val })
    }
  })

  if (hasDaily) {
    const sortedDaily = Array.from(dailyMap.entries())
      .filter(([k, v]) => /^\d{4}-\d{2}-\d{2}$/.test(k) && v !== null)
      .sort((a, b) => a[0].localeCompare(b[0])) as Array<[string, number]>

    return baseDates.map((d) => {
      const full = normDay(d)
      if (dailyMap.has(full)) return dailyMap.get(full) ?? null
      if (dailyMap.has(d)) return dailyMap.get(d) ?? null
      // 跨市场节假日错位时，回退取最近前一个有效交易日（最多回看 7 天）
      if (/^\d{4}-\d{2}-\d{2}$/.test(full) && sortedDaily.length > 0) {
        let lo = 0
        let hi = sortedDaily.length - 1
        let best = -1
        while (lo <= hi) {
          const mid = (lo + hi) >> 1
          if (sortedDaily[mid][0] <= full) {
            best = mid
            lo = mid + 1
          } else {
            hi = mid - 1
          }
        }
        if (best >= 0) {
          const diffMs = Date.parse(full) - Date.parse(sortedDaily[best][0])
          if (diffMs >= 0 && diffMs <= 7 * 86400 * 1000) {
            return sortedDaily[best][1]
          }
        }
      }
      return null
    })
  }

  // 月频宏观指标：按年月升序排列，每个交易日取 <= 当月的最新已发布值
  monthlyPoints.sort((a, b) => a.ym.localeCompare(b.ym))
  if (monthlyPoints.length === 0) return baseDates.map(() => null)

  return baseDates.map((d) => {
    const full = normDay(d)
    const ym = parseYearMonth(full)
    if (!ym) return null
    let best: number | null = null
    for (let i = 0; i < monthlyPoints.length; i += 1) {
      if (monthlyPoints[i].ym <= ym) best = monthlyPoints[i].value
      else break
    }
    return best
  })
}

/* ── TradingView 风格可搜索多选对比弹窗 ──────────────────────────── */

const GROUPS: CompareCatalogItem['group'][] = ['中国国债', '信用利差', '国债期货', '美债与利差', '宏观指标']

export function ComparePickerPopover({
  catalog,
  selectedKeys,
  onToggleKey,
  onClearAll,
  onClose,
}: {
  catalog: CompareCatalogItem[]
  selectedKeys: string[]
  onToggleKey: (key: string) => void
  onClearAll: () => void
  onClose: () => void
}) {
  const [search, setSearch] = useState('')
  const q = search.trim().toLowerCase()

  const grouped = useMemo(() => {
    return GROUPS.map((group) => ({
      group,
      items: catalog.filter(
        (item) =>
          item.group === group && (!q || item.label.toLowerCase().includes(q) || item.key.toLowerCase().includes(q))
      ),
    })).filter((g) => g.items.length > 0)
  }, [catalog, q])

  return (
    <div className="tv-compare-popover" role="dialog" aria-label="叠加对比品种选择">
      <div className="tv-compare-popover-head">
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="搜索国债、信用、期货、美债或宏观指标..."
          autoFocus
        />
        {selectedKeys.length > 0 && (
          <button type="button" className="tv-clear-link" onClick={onClearAll}>
            清空({selectedKeys.length})
          </button>
        )}
        <button type="button" className="tv-subpane-close" onClick={onClose} aria-label="关闭">
          ×
        </button>
      </div>
      <div className="tv-compare-popover-list">
        {grouped.length === 0 ? (
          <p className="tv-quote-empty">无匹配品种或指标</p>
        ) : (
          grouped.map(({ group, items }) => (
            <div key={group} className="tv-compare-group">
              <div className="tv-compare-group-label">{group}</div>
              {items.map((item) => {
                const active = selectedKeys.includes(item.key)
                const disabled = !active && selectedKeys.length >= 4
                return (
                  <button
                    key={item.key}
                    type="button"
                    disabled={disabled}
                    className={'tv-compare-option' + (active ? ' active' : '')}
                    onClick={() => onToggleKey(item.key)}
                  >
                    <span>{item.label}</span>
                    <em>{active ? '✓ 已叠加' : item.unit || '对比'}</em>
                  </button>
                )
              })}
            </div>
          ))
        )}
      </div>
      <div className="tv-compare-popover-foot">最多同时叠加 4 条对照曲线（自动对齐交易日 / 月度宏观指标）</div>
    </div>
  )
}

/* ── 升级版双图分屏副图（支持全部 4 资产 + 宏观指标） ────────────── */

export function DynamicSplitChartPane({
  symbolKey,
  catalog,
  range = '30d',
  onChangeSymbol,
  onClose,
}: {
  symbolKey: string
  catalog: CompareCatalogItem[]
  range?: '15d' | '30d' | '90d' | 'all'
  onChangeSymbol: (next: string) => void
  onClose: () => void
}) {
  const loaded = useCompareSeriesLoader([symbolKey], catalog)
  const item = loaded[0]

  const option = useMemo(() => {
    if (!item || item.dates.length < 2) return null
    const limit = range === '15d' ? 15 : range === '30d' ? 30 : range === '90d' ? 90 : item.dates.length
    const dates = item.dates.slice(-limit)
    const values = item.values.slice(-limit)
    return {
      animationDuration: 220,
      tooltip: {
        trigger: 'axis',
        confine: true,
        backgroundColor: 'var(--bg-elevated)',
        borderColor: 'var(--border-strong)',
        textStyle: { color: 'var(--text-primary)', fontSize: 12 },
      },
      grid: { left: 10, right: 54, top: 14, bottom: 26 },
      xAxis: {
        type: 'category',
        data: dates,
        boundaryGap: false,
        axisLine: { lineStyle: { color: 'var(--border-default)' } },
        axisTick: { show: false },
        axisLabel: { color: 'var(--text-muted)', fontSize: 12, hideOverlap: true },
      },
      yAxis: {
        type: 'value',
        position: 'right',
        scale: true,
        splitNumber: 4,
        axisLabel: {
          color: 'var(--text-muted)',
          fontSize: 12,
          formatter: (v: number) => (item.unit === '%' ? `${v.toFixed(2)}%` : `${v}${item.unit}`),
        },
        axisTick: { show: false },
        axisLine: { show: true, lineStyle: { color: 'var(--border-default)' } },
        splitLine: { lineStyle: { color: 'var(--border-subtle)' } },
      },
      series: [
        {
          name: item.label,
          type: 'line',
          smooth: 0.12,
          showSymbol: false,
          data: values,
          lineStyle: { color: 'var(--chart-6)', width: 1.8 },
          itemStyle: { color: 'var(--chart-6)' },
        },
      ],
    }
  }, [item, range])

  const latestVal = item?.values.filter((v): v is number => v != null).slice(-1)[0]

  return (
    <div className="tv-split-pane">
      <div className="tv-split-head">
        <select
          className="tv-tool-select"
          value={symbolKey}
          onChange={(e) => onChangeSymbol(e.target.value)}
          aria-label="选择分屏对照品种"
        >
          {GROUPS.map((group) => {
            const items = catalog.filter((c) => c.group === group)
            if (items.length === 0) return null
            return (
              <optgroup key={group} label={group}>
                {items.map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.label}
                  </option>
                ))}
              </optgroup>
            )
          })}
        </select>
        {item && latestVal !== undefined && (
          <strong className="tv-split-val">
            {item.unit === '%'
              ? `${latestVal.toFixed(3)}%`
              : item.unit
                ? `${latestVal.toFixed(1)}${item.unit}`
                : latestVal.toFixed(3)}
          </strong>
        )}
        <button type="button" className="tv-subpane-close" onClick={onClose} aria-label="关闭分屏">
          ×
        </button>
      </div>
      {option ? (
        <ReactECharts opts={{ renderer: 'svg' }} option={option} notMerge={true} style={{ height: 350 }} />
      ) : (
        <div className="tv-chart-skeleton">
          <Skeleton height="340px" variant="rectangular" />
        </div>
      )}
    </div>
  )
}
