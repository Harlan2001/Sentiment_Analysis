import { useCallback, useEffect, useMemo, useState } from 'react'
import ReactECharts from '@/components/ECharts'
import { useChartTheme } from '@/contexts/AppearanceContext'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { fetchFactorDetail, fetchMacroData, fetchNewsById } from '@/api/market'
import { getWatchlistItems, removeWatchlistItem, type WatchlistItem, type WatchlistObjectType } from '@/api/watchlist'
import { WatchlistMonitoringPanel, WatchlistTabs, type WatchlistSection } from '../components/watchlist/WatchlistMonitoringPanel'
import { ResearchContextBar } from '../components/ResearchContextBar'

type View = 'research' | 'news' | 'factor' | 'macro_signal'
type NewsAI = { direction?: string; reason?: string }
const lineTypes = ['solid', 'dashed', 'dotted', 'solid', 'dashed', 'dotted'] as const
const symbols = ['circle', 'rect', 'triangle', 'diamond', 'pin', 'arrow'] as const
const viewNames: Record<View, string> = { research: '全部对象', news: '新闻情绪', factor: '因子走势', macro_signal: '宏观数据' }
const typeNames: Record<View, string> = { research: '研究对象', news: '新闻', factor: '因子', macro_signal: '宏观' }
const objectNames: Record<WatchlistObjectType, string> = { news: '新闻', event: '公共事件', factor: '因子', asset: '资产', instrument: '标的', macro_signal: '宏观信号' }
const assetNames: Record<string, string> = { cn_gov_bond: '中国国债', credit_bond: '信用债', cn_treasury_futures: '国债期货', us_treasury: '美债' }
const directions: Record<string, string> = { positive: '利多', bullish: '利多', negative: '利空', bearish: '利空', neutral: '中性' }
const newsAnalysisCache = new Map<string, NewsAI>()
const assetAliases: Record<string, string> = { cgb: 'cn_gov_bond', credit: 'credit_bond', futures: 'cn_treasury_futures', ust: 'us_treasury' }
const shortAssets: Record<string, string> = Object.fromEntries(Object.entries(assetAliases).map(([short, canonical]) => [canonical, short]))

function baseLineOption(name: string, dates: string[], values: Array<number | null>, color: string) {
  return {
    animationDuration: 300,
    color: [color],
    tooltip: { trigger: 'axis', backgroundColor: 'var(--bg-elevated)', borderColor: 'var(--border-strong)', textStyle: { color: 'var(--text-primary)', fontSize: 12 }, axisPointer: { type: 'line', lineStyle: { color: 'var(--text-muted)', type: 'dashed' } } },
    grid: { left: 48, right: 18, top: 18, bottom: 34, containLabel: false },
    xAxis: { type: 'category', boundaryGap: false, data: dates, axisLabel: { color: 'var(--text-muted)', fontSize: 12, hideOverlap: true, margin: 11 }, axisTick: { show: false }, axisLine: { lineStyle: { color: 'var(--border-default)' } } },
    yAxis: { type: 'value', scale: true, splitNumber: 3, axisLabel: { color: 'var(--text-muted)', fontSize: 12, margin: 9 }, axisTick: { show: false }, axisLine: { show: false }, splitLine: { lineStyle: { color: 'var(--border-default)', type: 'dashed' } } },
    series: [{ name, type: 'line', smooth: .35, showSymbol: values.length <= 12, symbol: 'circle', symbolSize: 5, lineStyle: { width: 2.25, color }, itemStyle: { color, borderColor: 'var(--bg-recessed)', borderWidth: 1 }, areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: `${color}38` }, { offset: 1, color: `${color}00` }] } }, emphasis: { focus: 'series', scale: true }, data: values }],
  }
}

export default function WatchlistPage() {
  const [section, setSection] = useState<WatchlistSection>('saved')
  return section === 'saved'
    ? <SavedWatchlist onSectionChange={setSection} />
    : <WatchlistMonitoringPanel section={section} onSectionChange={setSection} />
}

function SavedWatchlist({ onSectionChange }: { onSectionChange: (section: WatchlistSection) => void }) {
  const chartTheme = useChartTheme()
  const seriesPalette = chartTheme.series
  const location = useLocation()
  const [searchParams, setSearchParams] = useSearchParams()
  const [items, setItems] = useState<WatchlistItem[]>([])
  const [view, setView] = useState<View>('research')
  const requestedAsset = searchParams.get('asset') || ''
  const [assetFilter, setAssetFilter] = useState(assetAliases[requestedAsset] || requestedAsset)
  const [search, setSearch] = useState('')
  const [newsAI, setNewsAI] = useState<Record<string, NewsAI>>({})
  const [newsAnalysisReady, setNewsAnalysisReady] = useState(false)
  const [factorData, setFactorData] = useState<Record<string, any>>({})
  const [macroData, setMacroData] = useState<Record<string, any>>({})
  const [selectedFactors, setSelectedFactors] = useState<string[]>([])
  const [selectedMacros, setSelectedMacros] = useState<string[]>([])

  const load = useCallback(async () => setItems((await getWatchlistItems()).items), [])
  useEffect(() => { void load() }, [load, location.key])
  useEffect(() => {
    const nextAsset = assetAliases[requestedAsset] || requestedAsset
    if (nextAsset !== assetFilter) setAssetFilter(nextAsset)
  }, [assetFilter, requestedAsset])
  useEffect(() => { const refresh = () => void load(); window.addEventListener('bondsense-watchlist-changed', refresh); return () => window.removeEventListener('bondsense-watchlist-changed', refresh) }, [load])

  const filteredItems = useMemo(() => items.filter(item => {
    const asset = item.asset_type || String(item.metadata.asset_type || '')
    return (!assetFilter || asset === assetFilter) && (!search.trim() || `${item.title} ${item.object_id}`.toLowerCase().includes(search.trim().toLowerCase()))
  }), [assetFilter, items, search])
  const newsItems = useMemo(() => filteredItems.filter(item => item.object_type === 'news'), [filteredItems])
  const factorItems = useMemo(() => filteredItems.filter(item => item.object_type === 'factor'), [filteredItems])
  const macroItems = useMemo(() => filteredItems.filter(item => item.object_type === 'macro_signal'), [filteredItems])
  const visibleItems = view === 'research' ? filteredItems : view === 'news' ? newsItems : view === 'factor' ? factorItems : macroItems

  useEffect(() => {
    let active = true
    const cached = Object.fromEntries(newsItems.flatMap(item => newsAnalysisCache.has(item.object_id) ? [[item.id, newsAnalysisCache.get(item.object_id)!]] : []))
    setNewsAI(cached)
    const missing = newsItems.filter(item => !newsAnalysisCache.has(item.object_id))
    if (!missing.length) { setNewsAnalysisReady(true); return () => { active = false } }
    setNewsAnalysisReady(false)
    Promise.all(missing.map(async item => {
      try { const detail: any = await fetchNewsById(Number(item.object_id), undefined, true); const analysis = detail.analyses?.[0] || detail; return [item.id, { direction: detail.direction || analysis.direction, reason: detail.reason || analysis.reason }] as const }
      catch { return [item.id, {}] as const }
    })).then(rows => { if (!active) return; rows.forEach(([itemId, analysis]) => { const item = newsItems.find(value => value.id === itemId); if (item) newsAnalysisCache.set(item.object_id, analysis) }); setNewsAI(Object.fromEntries(newsItems.map(item => [item.id, newsAnalysisCache.get(item.object_id) || {}]))); setNewsAnalysisReady(true) })
    return () => { active = false }
  }, [newsItems])

  useEffect(() => {
    let active = true
    Promise.all(factorItems.map(async item => [item.object_id, await fetchFactorDetail(Number(item.object_id))] as const)).then(rows => { if (active) setFactorData(Object.fromEntries(rows)) }).catch(() => { if (active) setFactorData({}) })
    setSelectedFactors(current => current.filter(id => factorItems.some(item => item.object_id === id)).slice(0, 6).length ? current.filter(id => factorItems.some(item => item.object_id === id)).slice(0, 6) : factorItems.slice(0, 1).map(item => item.object_id))
    return () => { active = false }
  }, [factorItems])

  useEffect(() => {
    let active = true; const codes = macroItems.map(item => item.object_id)
    if (codes.length) fetchMacroData(codes).then((response: any) => { if (active) setMacroData(Object.fromEntries((response.indicators || []).map((row: any) => [row.zbcode, row]))) }).catch(() => { if (active) setMacroData({}) })
    else setMacroData({})
    setSelectedMacros(current => current.filter(id => codes.includes(id)).slice(0, 6).length ? current.filter(id => codes.includes(id)).slice(0, 6) : codes.slice(0, 1))
    return () => { active = false }
  }, [macroItems])

  const toggleSeries = (id: string) => {
    if (view !== 'factor' && view !== 'macro_signal') return
    const setter = view === 'factor' ? setSelectedFactors : setSelectedMacros
    setter(current => current.includes(id) ? current.filter(value => value !== id) : current.length < 6 ? [...current, id] : current)
  }
  const remove = async (item: WatchlistItem) => { await removeWatchlistItem(item.id); await load(); window.dispatchEvent(new Event('bondsense-watchlist-changed')) }
  const counts = newsItems.reduce((result, item) => { const key = directions[newsAI[item.id]?.direction || 'neutral'] || '中性'; result[key] = (result[key] || 0) + 1; return result }, {} as Record<string, number>)
  const narrative = newsItems.filter(item => newsAI[item.id]?.reason).slice(0, 8)
  const sentimentOption = { animationDuration: 300, tooltip: { trigger: 'item', backgroundColor: 'var(--bg-elevated)', borderColor: 'var(--border-strong)', textStyle: { color: 'var(--text-primary)' }, formatter: '{b}：{c} 条' }, grid: { left: 48, right: 28, top: 34, bottom: 38 }, xAxis: { type: 'category', data: ['利多', '中性', '利空'], axisLabel: { color: 'var(--text-secondary)', fontSize: 12, margin: 12 }, axisTick: { show: false }, axisLine: { lineStyle: { color: 'var(--border-default)' } } }, yAxis: { type: 'value', minInterval: 1, splitNumber: 4, axisLabel: { color: 'var(--text-muted)', fontSize: 12 }, axisTick: { show: false }, axisLine: { show: false }, splitLine: { lineStyle: { color: 'var(--border-default)', type: 'dashed' } } }, series: [{ type: 'bar', barMaxWidth: 52, label: { show: true, position: 'top', color: 'var(--text-primary)', fontSize: 12, fontWeight: 600 }, emphasis: { focus: 'self' }, data: [{ value: counts.利多 || 0, itemStyle: { color: 'var(--sem-up)', borderRadius: [6, 6, 0, 0] } }, { value: counts.中性 || 0, itemStyle: { color: 'var(--text-secondary)', borderRadius: [6, 6, 0, 0] } }, { value: counts.利空 || 0, itemStyle: { color: 'var(--sem-down)', borderRadius: [6, 6, 0, 0] } }] }] }

  const changeView = (next: View) => setView(next)
  const changeAssetFilter = (nextAsset: string) => {
    setAssetFilter(nextAsset)
    const next = new URLSearchParams(searchParams)
    if (nextAsset) next.set('asset', shortAssets[nextAsset] || nextAsset)
    else next.delete('asset')
    setSearchParams(next)
  }
  return <div className="watchlist-workspace flex min-w-0">
    <main className="min-w-0 flex-1 space-y-3 px-4 py-3">
      <header className="flex flex-wrap items-end justify-between gap-3"><div><h1 className="text-lg font-semibold text-ink">研究关注</h1><p className="mt-1 text-xs text-ink-3">收藏对象、监测规则与研究提醒统一管理</p></div><WatchlistTabs section="saved" onChange={onSectionChange} /></header>
      <ResearchContextBar />
      <section className="rounded-xl border border-line bg-surface p-3"><div className="flex flex-wrap items-center gap-3"><input aria-label="搜索关注对象" value={search} onChange={event => setSearch(event.target.value)} placeholder="搜索名称或标识" className="min-w-48 flex-1 rounded-lg border border-line-strong bg-canvas px-3 py-2 text-xs text-ink" /><select aria-label="按资产筛选" value={assetFilter} onChange={event => changeAssetFilter(event.target.value)} className="rounded-lg border border-line-strong bg-canvas px-3 py-2 text-xs text-ink"><option value="">全部资产</option>{Object.entries(assetNames).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></div></section>
      {view === 'news' && <section className="min-h-[250px] rounded-xl border border-line-strong bg-surface p-5"><div className="flex justify-between"><b className="text-base text-ink">今日关注叙事</b><span className="text-xs text-ink-3">新闻 AI 摘要</span></div><div className="mt-4 max-h-44 space-y-2 overflow-y-auto pr-2 text-xs leading-6 text-ink-2">{narrative.length ? narrative.map(item => <p key={item.id}><b className={(directions[newsAI[item.id]?.direction || 'neutral'] || '中性') === '利多' ? 'text-up' : (directions[newsAI[item.id]?.direction || 'neutral'] || '中性') === '利空' ? 'text-down' : 'text-ink'}>{directions[newsAI[item.id]?.direction || 'neutral'] || '中性'}：</b>{newsAI[item.id]?.reason}</p>) : <p className="text-ink-3">暂无已保存的新闻 AI 分析。</p>}</div></section>}
      <section className="rounded-xl border border-line bg-surface p-3"><div className="flex items-center justify-between"><b className="text-sm text-ink">{view === 'research' ? '关注概览' : '数据分析'}</b><div className="flex rounded border border-line-strong p-0.5">{(['research', 'news', 'factor', 'macro_signal'] as View[]).map(key => <button key={key} onClick={() => changeView(key)} className={`rounded px-2 py-1 text-xs ${view === key ? 'bg-accent font-semibold text-on-accent' : 'text-ink-2 hover:text-ink'}`}>{viewNames[key]}</button>)}</div></div>
        {view === 'research' ? <ResearchOverview items={visibleItems} /> : view === 'news' ? newsAnalysisReady ? <ReactECharts key="news-chart" notMerge opts={{ renderer: 'svg' }} style={{ height: 260 }} option={sentimentOption} /> : <div className="flex h-[260px] items-center justify-center"><div className="text-center"><span className="mx-auto block h-5 w-5 animate-spin rounded-full border-2 border-line border-t-ink-2" /><p className="mt-3 text-xs text-ink-3">正在加载新闻分类分析…</p></div></div> : <CombinedChart view={view} items={visibleItems} selected={view === 'factor' ? selectedFactors : selectedMacros} factorData={factorData} macroData={macroData} />}
      </section>
    </main>
    <aside className="sticky top-0 h-full w-[21rem] shrink-0 border-l border-line bg-recessed"><div className="border-b border-line p-3"><b className="text-sm text-ink">{typeNames[view]}关注列表</b><p className="mt-1 text-xs text-ink-3">{view === 'factor' || view === 'macro_signal' ? '点击整行控制左侧图表，最多选择 6 项' : '查看原始研究对象或取消关注'}</p></div><div className="p-2">{visibleItems.map((item, index) => { const selectable = view === 'factor' || view === 'macro_signal'; const selected = view === 'factor' ? selectedFactors.includes(item.object_id) : view === 'macro_signal' ? selectedMacros.includes(item.object_id) : false; const asset = item.asset_type || String(item.metadata.asset_type || ''); return <div key={item.id} role={selectable ? 'button' : undefined} tabIndex={selectable ? 0 : undefined} onClick={() => { if (selectable) toggleSeries(item.object_id) }} onKeyDown={event => { if (selectable && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); toggleSeries(item.object_id) } }} className={`mb-1 rounded-lg p-3 ${selectable ? 'cursor-pointer' : ''} ${selected ? 'bg-hover ring-1 ring-accent/40' : 'hover:bg-surface'}`}><div className="flex w-full items-start gap-2 text-left">{selected && <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full" style={{ background: seriesPalette[index % seriesPalette.length] }} />}<div className="min-w-0 flex-1"><b className="block truncate text-xs text-ink">{item.title}</b><span className="mt-1 block text-xs text-ink-3">{objectNames[item.object_type]}{asset ? ` · ${assetNames[asset] || asset}` : ''}{item.instrument_id ? ` · ${item.instrument_id}` : ''}</span></div></div><div className="mt-2 flex gap-3 text-xs">{item.source_url && <Link to={item.source_url} onClick={event => event.stopPropagation()} className="text-ink-2 hover:text-ink">查看详情</Link>}<button type="button" onClick={event => { event.stopPropagation(); void remove(item) }} className="text-up">取消关注</button></div></div>})}</div></aside>
  </div>
}

function ResearchOverview({ items }: { items: WatchlistItem[] }) {
  if (!items.length) return <div className="flex h-[260px] items-center justify-center text-xs text-ink-3">当前筛选条件下没有关注对象。</div>
  const objectCounts = items.reduce<Record<string, number>>((counts, item) => ({ ...counts, [item.object_type]: (counts[item.object_type] || 0) + 1 }), {})
  const assetCounts = items.reduce<Record<string, number>>((counts, item) => {
    const asset = item.asset_type || String(item.metadata.asset_type || '未标注资产')
    return { ...counts, [asset]: (counts[asset] || 0) + 1 }
  }, {})
  return <div className="grid min-h-[260px] gap-3 py-4 md:grid-cols-2"><div className="rounded-lg border border-line bg-canvas p-4"><h3 className="text-xs font-medium text-ink">按对象类型</h3><dl className="mt-3 space-y-2">{Object.entries(objectCounts).map(([key, count]) => <div key={key} className="flex items-center justify-between text-xs"><dt className="text-ink-3">{objectNames[key as WatchlistObjectType] || key}</dt><dd className="font-mono text-ink">{count}</dd></div>)}</dl></div><div className="rounded-lg border border-line bg-canvas p-4"><h3 className="text-xs font-medium text-ink">按资产范围</h3><dl className="mt-3 space-y-2">{Object.entries(assetCounts).map(([key, count]) => <div key={key} className="flex items-center justify-between text-xs"><dt className="text-ink-3">{assetNames[key] || key}</dt><dd className="font-mono text-ink">{count}</dd></div>)}</dl></div></div>
}

function CombinedChart({ view, items, selected, factorData, macroData }: { view: Exclude<View, 'news' | 'research'>; items: WatchlistItem[]; selected: string[]; factorData: Record<string, any>; macroData: Record<string, any> }) {
  const chartTheme = useChartTheme()
  const seriesPalette = chartTheme.series
  const shown = items.filter(item => selected.includes(item.object_id)).slice(0, 6)
  if (!shown.length) return <div className="flex h-[260px] items-center justify-center text-xs text-ink-3">从右侧选择要展示的{view === 'factor' ? '因子' : '宏观指标'}。</div>
  const allDates = Array.from(new Set(shown.flatMap(item => { const raw = view === 'factor' ? factorData[item.object_id] : macroData[item.object_id]; return (view === 'factor' ? raw?.daily_counts || [] : raw?.data || []).map((point: any) => view === 'factor' ? point.date : point.datestr) }))).sort()
  const prepared = shown.map(item => { const raw = view === 'factor' ? factorData[item.object_id] : macroData[item.object_id]; const points = view === 'factor' ? raw?.daily_counts || [] : raw?.data || []; const map = new Map(points.map((point: any) => [view === 'factor' ? point.date : point.datestr, view === 'factor' ? point.count : point.value])); const rawValues = allDates.map(date => map.get(date) ?? null) as Array<number | null>; const first = rawValues.find(value => typeof value === 'number' && value !== 0); const data = view === 'macro_signal' && typeof first === 'number' ? rawValues.map(value => typeof value === 'number' ? +(value / first * 100).toFixed(3) : null) : rawValues; return { item, data, signature: JSON.stringify(data), colorIndex: Math.max(0, items.findIndex(value => value.id === item.id)) % seriesPalette.length } })
  const signatureCounts = prepared.reduce((counts, row) => counts.set(row.signature, (counts.get(row.signature) || 0) + 1), new Map<string, number>())
  const signaturePosition = new Map<string, number>()
  const series = prepared.map((row, index) => { const duplicateCount = signatureCounts.get(row.signature) || 1; const duplicateIndex = signaturePosition.get(row.signature) || 0; signaturePosition.set(row.signature, duplicateIndex + 1); const duplicated = duplicateCount > 1; const width = duplicated ? Math.max(2.25, 7 - duplicateIndex * 2.25) : 2.25 + (index % 2) * .4; const seriesColor = seriesPalette[row.colorIndex]; return { name: row.item.title, type: 'line', smooth: .35, showSymbol: (view === 'factor' && allDates.length <= 16) || duplicated, symbol: symbols[row.colorIndex], symbolSize: duplicated ? 7 + duplicateIndex : 6 + row.colorIndex % 2, connectNulls: true, z: duplicated ? duplicateIndex + 2 : shown.length - index, lineStyle: { width, type: duplicated && duplicateIndex > 0 ? lineTypes[Math.min(duplicateIndex, lineTypes.length - 1)] : lineTypes[row.colorIndex], color: seriesColor, opacity: duplicated && duplicateIndex === 0 ? .72 : 1, cap: 'round', join: 'round' }, itemStyle: { color: seriesColor, borderColor: chartTheme.mode === 'light' ? chartTheme.surfaceBg : chartTheme.tooltipBg, borderWidth: 1.5 }, emphasis: { focus: 'series', blurScope: 'coordinateSystem', lineStyle: { width: Math.max(4, width + 1.5), opacity: 1 } }, data: row.data } })
  const option = { animationDuration: 450, color: [...seriesPalette], tooltip: { trigger: 'axis', confine: true, backgroundColor: chartTheme.tooltipBg, borderColor: chartTheme.tooltipBorder, borderWidth: 1, padding: [9, 11], textStyle: { color: chartTheme.tooltipText, fontSize: chartTheme.tooltipFontSize }, axisPointer: { type: 'cross', lineStyle: { color: chartTheme.axisLine, type: 'dashed' }, label: { backgroundColor: chartTheme.tooltipBg } } }, legend: { type: 'scroll', top: 10, left: 16, right: 16, selectedMode: false, icon: 'roundRect', itemWidth: 18, itemHeight: 3, textStyle: { color: chartTheme.muted, fontSize: chartTheme.legendFontSize }, itemGap: 18, pageTextStyle: { color: chartTheme.muted }, pageIconColor: chartTheme.muted, pageIconInactiveColor: chartTheme.axisLine }, grid: { left: 58, right: 24, top: 62, bottom: allDates.length > 18 ? 62 : 40 }, xAxis: { type: 'category', boundaryGap: false, data: allDates, axisLabel: { color: chartTheme.axisLabel, fontSize: chartTheme.axisFontSize, hideOverlap: true, margin: 12 }, axisTick: { show: false }, axisLine: { lineStyle: { color: chartTheme.axisLine } } }, yAxis: { type: 'value', scale: true, splitNumber: 4, name: view === 'macro_signal' ? '首期=100' : '关联新闻数', nameGap: 18, nameTextStyle: { color: chartTheme.muted, fontSize: chartTheme.axisFontSize }, axisLabel: { color: chartTheme.axisLabel, fontSize: chartTheme.axisFontSize }, axisTick: { show: false }, axisLine: { show: false }, splitLine: { lineStyle: { color: chartTheme.splitLine, type: 'dashed' } } }, dataZoom: allDates.length > 18 ? [{ type: 'inside', start: 55, end: 100 }, { type: 'slider', height: 14, bottom: 10, borderColor: 'transparent', backgroundColor: 'var(--bg-elevated)', fillerColor: 'var(--text-muted)/22', handleStyle: { color: 'var(--text-muted)' }, textStyle: { color: 'var(--text-muted)' }, showDetail: false }] : [], series }
  return <div className="mt-3 overflow-hidden rounded-lg border border-line bg-recessed px-2 pt-1"><ReactECharts key={`${view}-${selected.join('-')}`} notMerge opts={{ renderer: 'svg' }} style={{ height: 360, width: '100%' }} option={option} /></div>
}
