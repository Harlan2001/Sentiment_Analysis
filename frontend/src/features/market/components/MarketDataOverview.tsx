import { useMemo, useState, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import ReactECharts from '@/components/ECharts'
import { fetchResearchMarket } from '@/api/researchMarket'
import { Skeleton } from '@/components/ui'
import './market-alpha.css'
import { MarketDataConnectionPanel } from './MarketDataConnectionPanel'
import { MarketCommentaryPanel } from './MarketCommentaryPanel'

export type MarketDataAsset = 'cgb' | 'credit' | 'futures' | 'ust'

interface Props {
  onOpen: (asset: MarketDataAsset, context?: { term?: string; variety?: string; contract?: string }) => void
  onOpenQuickSwitcher?: () => void
  kicker?: string
  title?: string
  description?: string
}

const COLORS: Record<MarketDataAsset, string> = {
  cgb: '#7aa2f7',
  credit: '#c792ea',
  futures: '#e7b66f',
  ust: '#65c9b2',
}

function lineOption(dates: string[], values: Array<number | null>, color: string, unit: string) {
  return {
    animationDuration: 350,
    grid: { left: 42, right: 14, top: 18, bottom: 26 },
    tooltip: {
      trigger: 'axis',
      confine: true,
      backgroundColor: 'rgba(24,24,28,.96)',
      borderColor: '#45454c',
      textStyle: { color: '#eee', fontSize: 11 },
      valueFormatter: (value: number) => `${value.toFixed(unit === 'bp' ? 1 : 3)}${unit}`,
    },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: dates,
      axisLabel: { color: '#666', fontSize: 9, hideOverlap: true },
      axisTick: { show: false },
      axisLine: { lineStyle: { color: '#303038' } },
    },
    yAxis: {
      type: 'value',
      scale: true,
      splitNumber: 3,
      axisLabel: { color: '#666', fontSize: 9 },
      axisTick: { show: false },
      axisLine: { show: false },
      splitLine: { lineStyle: { color: '#25252b', type: 'dashed' } },
    },
    series: [{
      type: 'line',
      data: values,
      smooth: 0.28,
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: 2, color },
      itemStyle: { color },
      areaStyle: {
        color: {
          type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
          colorStops: [{ offset: 0, color: `${color}35` }, { offset: 1, color: `${color}00` }],
        },
      },
    }],
  }
}

function formatDelta(value: number | null, unit: string) {
  if (value === null || !Number.isFinite(value)) return '暂无前值'
  const digits = unit === 'bp' ? 1 : 3
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}${unit}`
}

function selectorClick(event: MouseEvent<HTMLButtonElement>, onSelect: () => void) {
  event.stopPropagation()
  onSelect()
}

function OverviewCard({
  asset,
  title,
  subtitle,
  selectors,
  selected,
  onSelect,
  value,
  delta,
  deltaUnit,
  date,
  loading,
  error,
  dates,
  values,
  chartUnit,
  source,
  quality,
  warning,
  children,
  onOpen,
}: {
  asset: MarketDataAsset
  title: string
  subtitle: string
  selectors: string[]
  selected: string
  onSelect: (value: string) => void
  value: string
  delta: number | null
  deltaUnit: string
  date: string | null
  loading: boolean
  error: boolean
  dates: string[]
  values: Array<number | null>
  chartUnit: string
  source: string
  quality: 'fresh' | 'stale' | 'partial' | 'missing' | 'error'
  warning?: string
  children?: ReactNode
  onOpen: () => void
}) {
  const handleKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onOpen()
    }
  }

  return (
    <article
      className="market-data-overview-card"
      role="button"
      tabIndex={0}
      onClick={onOpen}
      onKeyDown={handleKeyDown}
      aria-label={`查看${title}详情`}
    >
      <header className="market-data-card-head">
        <div>
          <span className="market-data-card-kicker">{subtitle}</span>
          <h2>{title}</h2>
        </div>
        <span className="market-data-card-arrow" aria-hidden="true">↗</span>
      </header>

      <div className="market-data-selector" aria-label={`${title}切换项`}>
        {selectors.map((item) => (
          <button
            type="button"
            key={item}
            className={item === selected ? 'active' : ''}
            onClick={(event) => selectorClick(event, () => onSelect(item))}
          >
            {item}
          </button>
        ))}
      </div>

      {loading ? (
        <Skeleton height="210px" variant="rectangular" />
      ) : error ? (
        <div className="market-data-card-state">数据加载失败，进入详情后可重试</div>
      ) : values.length < 2 ? (
        <div className="market-data-card-state">当前选择项的历史样本不足</div>
      ) : (
        <>
          <div className="market-data-card-metric">
            <strong>{value}</strong>
            <span className={delta !== null && delta > 0 ? 'is-up' : delta !== null && delta < 0 ? 'is-down' : ''}>
              {formatDelta(delta, deltaUnit)}
            </span>
          </div>
          {children}
          <ReactECharts
            opts={{ renderer: 'svg' }}
            notMerge
            option={lineOption(dates, values, COLORS[asset], chartUnit)}
            style={{ height: 178, width: '100%' }}
          />
        </>
      )}

      <footer className="market-data-card-foot">
        <span title={warning}>{date ? `数据截至 ${date}` : '暂无有效数据日期'} · {source} · <b className={`is-${quality}`}>{quality === 'fresh' ? '正常' : quality === 'stale' ? '数据过期' : quality === 'partial' ? '部分覆盖' : quality === 'missing' ? '数据缺失' : '读取失败'}</b></span>
        <span>查看详情</span>
      </footer>
    </article>
  )
}

function ChinaGovernmentCard({ onOpen }: { onOpen: (term: string) => void }) {
  const [term, setTerm] = useState('10Y')
  const { data, isLoading, isError } = useQuery({
    queryKey: ['market-data', 'cn_gov_bond', term],
    queryFn: () => fetchResearchMarket('cn_gov_bond', term),
    staleTime: 5 * 60 * 1000,
  })
  const available = ['1Y', '2Y', '5Y', '10Y', '30Y']
  const preferred = ['1Y', '2Y', '5Y', '10Y', '30Y'].filter((item) => available.includes(item))
  const item = data?.instruments.find((row) => row.selector === term)

  return (
    <OverviewCard
      asset="cgb"
      title="中国国债"
      subtitle="收益率历史走势"
      selectors={preferred.length ? preferred : ['1Y', '2Y', '5Y', '10Y', '30Y']}
      selected={term}
      onSelect={setTerm}
      value={item?.latest?.value !== null && item?.latest?.value !== undefined ? `${item.latest.value.toFixed(3)}%` : '—'}
      delta={item?.change_value ?? null}
      deltaUnit="bp"
      date={data?.observed_at ?? null}
      loading={isLoading}
      error={isError}
      dates={item?.series.map((point) => point.observed_at) ?? []}
      values={item?.series.map((point) => point.value) ?? []}
      chartUnit="%"
      source={data?.source.name ?? '中债'}
      quality={data?.quality.status ?? (isError ? 'error' : 'missing')}
      warning={data?.quality.warnings.join('；')}
      onOpen={() => onOpen(term)}
    />
  )
}

function CreditCard({ onOpen }: { onOpen: (term: string) => void }) {
  const [term, setTerm] = useState('10Y')
  const { data, isLoading, isError } = useQuery({
    queryKey: ['market-data', 'credit-overview', term],
    queryFn: () => fetchResearchMarket('credit_bond', term),
    staleTime: 5 * 60 * 1000,
  })
  const preferred = ['1Y', '2Y', '3Y', '5Y', '10Y']
  const item = data?.instruments.find((row) => row.selector === term)
  const series = item?.series ?? []

  return (
    <OverviewCard
      asset="credit"
      title="信用债"
      subtitle="整体信用利差"
      selectors={preferred.length ? preferred : ['1Y', '3Y', '5Y', '10Y']}
      selected={term}
      onSelect={setTerm}
      value={item?.latest?.value !== null && item?.latest?.value !== undefined ? `${item.latest.value.toFixed(1)}bp` : '—'}
      delta={item?.change_value ?? null}
      deltaUnit="bp"
      date={data?.observed_at ?? null}
      loading={isLoading}
      error={isError}
      dates={series.map((point) => point.observed_at)}
      values={series.map((point) => point.value)}
      chartUnit="bp"
      source={data?.source.name ?? '中债'}
      quality={data?.quality.status ?? (isError ? 'error' : 'missing')}
      warning={data?.quality.warnings.join('；')}
      onOpen={() => onOpen(term)}
    />
  )
}

function FuturesCard({ onOpen }: { onOpen: (variety: string, contract?: string) => void }) {
  const [variety, setVariety] = useState('T')
  const overview = useQuery({
    queryKey: ['market-data', 'futures-overview', variety],
    queryFn: () => fetchResearchMarket('cn_treasury_futures', variety),
    staleTime: 5 * 60 * 1000,
  })
  const item = overview.data?.instruments.find((row) => row.selector === variety)
  const series = item?.series ?? []
  const current = item?.latest?.value ?? null
  const delta = item?.change_value ?? null
  const selectors = ['TS', 'TF', 'T', 'TL']
  const contracts = (overview.data?.details.contracts ?? []) as { contract: string; variety: string }[]
  const activeContract = contracts.find((row) => row.variety === variety)?.contract

  return (
    <OverviewCard
      asset="futures"
      title="国债期货"
      subtitle="会员多空结构"
      selectors={selectors}
      selected={variety}
      onSelect={setVariety}
      value={current === null ? '—' : current.toFixed(3)}
      delta={delta}
      deltaUnit=""
      date={overview.data?.observed_at ?? null}
      loading={overview.isLoading}
      error={overview.isError}
      dates={series.map((point) => point.observed_at)}
      values={series.map((point) => point.value)}
      chartUnit=""
      source={overview.data?.source.name ?? '中金所'}
      quality={overview.data?.quality.status ?? (overview.isError ? 'error' : 'missing')}
      warning={overview.data?.quality.warnings.join('；')}
      onOpen={() => onOpen(variety, activeContract)}
    >
      <p className="market-data-card-note">前20名会员多头合计 ÷ 空头合计</p>
    </OverviewCard>
  )
}

function UstCard({ onOpen }: { onOpen: (term: string) => void }) {
  const [term, setTerm] = useState('10Y')
  const { data, isLoading, isError } = useQuery({
    queryKey: ['market-data', 'ust-overview', term],
    queryFn: () => fetchResearchMarket('us_treasury', term),
    staleTime: 5 * 60 * 1000,
  })
  const item = data?.instruments.find((row) => row.selector === term)
  const series = item?.series ?? []

  return (
    <OverviewCard
      asset="ust"
      title="美债"
      subtitle="美国国债收益率"
      selectors={['2Y', '5Y', '10Y', '30Y']}
      selected={term}
      onSelect={setTerm}
      value={item?.latest?.value !== null && item?.latest?.value !== undefined ? `${item.latest.value.toFixed(3)}%` : '—'}
      delta={item?.change_value ?? null}
      deltaUnit="bp"
      date={data?.observed_at ?? null}
      loading={isLoading}
      error={isError}
      dates={series.map((point) => point.observed_at)}
      values={series.map((point) => point.value)}
      chartUnit="%"
      source={data?.source.name ?? '美国财政部'}
      quality={data?.quality.status ?? (isError ? 'error' : 'missing')}
      warning={data?.quality.warnings.join('；')}
      onOpen={() => onOpen(term)}
    />
  )
}

function OverviewAnomalyStrip({
  onOpen,
  onOpenQuickSwitcher,
}: {
  onOpen: Props['onOpen']
  onOpenQuickSwitcher?: () => void
}) {
  const cgb = useQuery({
    queryKey: ['market-data', 'cn_gov_bond', '10Y'],
    queryFn: () => fetchResearchMarket('cn_gov_bond', '10Y'),
    staleTime: 5 * 60 * 1000,
  })
  const credit = useQuery({
    queryKey: ['market-data', 'credit-overview', '10Y'],
    queryFn: () => fetchResearchMarket('credit_bond', '10Y'),
    staleTime: 5 * 60 * 1000,
  })
  const futures = useQuery({
    queryKey: ['market-data', 'futures-overview', 'T'],
    queryFn: () => fetchResearchMarket('cn_treasury_futures', 'T'),
    staleTime: 5 * 60 * 1000,
  })
  const ust = useQuery({
    queryKey: ['market-data', 'ust-overview', '10Y'],
    queryFn: () => fetchResearchMarket('us_treasury', '10Y'),
    staleTime: 5 * 60 * 1000,
  })

  const anomalies = useMemo(() => {
    const items: Array<{
      id: string
      label: string
      change: number
      formatted: string
      sortWeight: number
      onClick: () => void
    }> = []

    const cgbItem = cgb.data?.instruments.find((row) => row.selector === '10Y')
    if (cgbItem?.change_value !== null && cgbItem?.change_value !== undefined) {
      items.push({
        id: 'cgb-10y',
        label: '10Y国债',
        change: cgbItem.change_value,
        formatted: formatDelta(cgbItem.change_value, 'bp'),
        sortWeight: Math.abs(cgbItem.change_value),
        onClick: () => onOpen('cgb', { term: '10Y' }),
      })
    }

    const creditItem = credit.data?.instruments.find((row) => row.selector === '10Y')
    if (creditItem?.change_value !== null && creditItem?.change_value !== undefined) {
      items.push({
        id: 'credit-10y',
        label: '10Y信用利差',
        change: creditItem.change_value,
        formatted: formatDelta(creditItem.change_value, 'bp'),
        sortWeight: Math.abs(creditItem.change_value),
        onClick: () => onOpen('credit', { term: '10Y' }),
      })
    }

    const ustItem = ust.data?.instruments.find((row) => row.selector === '10Y')
    if (ustItem?.change_value !== null && ustItem?.change_value !== undefined) {
      items.push({
        id: 'ust-10y',
        label: '10Y美债',
        change: ustItem.change_value,
        formatted: formatDelta(ustItem.change_value, 'bp'),
        sortWeight: Math.abs(ustItem.change_value),
        onClick: () => onOpen('ust', { term: '10Y' }),
      })
    }

    const futItem = futures.data?.instruments.find((row) => row.selector === 'T')
    if (futItem?.change_value !== null && futItem?.change_value !== undefined) {
      items.push({
        id: 'futures-t',
        label: 'T会员多空比',
        change: futItem.change_value,
        formatted: formatDelta(futItem.change_value, ''),
        sortWeight: Math.abs(futItem.change_value) * 10,
        onClick: () => onOpen('futures', { variety: 'T' }),
      })
    }

    return items.sort((a, b) => b.sortWeight - a.sortWeight)
  }, [cgb.data, credit.data, futures.data, ust.data, onOpen])

  if (anomalies.length === 0 && !onOpenQuickSwitcher) return null

  return (
    <div className="info-anomaly-strip" aria-label="最新重点异动与快捷切换">
      <div className="info-anomaly-items">
        <span className="info-anomaly-label">最新变动排行</span>
        {anomalies.length > 0 ? (
          anomalies.map((item) => (
            <button
              key={item.id}
              type="button"
              className="info-anomaly-chip"
              onClick={item.onClick}
            >
              <span>{item.label}</span>
              <em className={item.change > 0 ? 'is-up' : item.change < 0 ? 'is-down' : ''}>
                {item.formatted}
              </em>
            </button>
          ))
        ) : (
          <span className="text-xs text-[#7c879c]">正在汇总四资产最新变动…</span>
        )}
      </div>
      {onOpenQuickSwitcher && (
        <button
          type="button"
          className="quick-switcher-trigger"
          onClick={onOpenQuickSwitcher}
          aria-label="打开快捷品种切换器"
        >
          <span>⌕ 快速切换品种</span>
          <kbd>Ctrl+K</kbd>
        </button>
      )}
    </div>
  )
}

export function MarketDataOverview({
  onOpen,
  onOpenQuickSwitcher,
  kicker = 'MARKET DATA',
  title = '四资产市场数据',
  description = '选择期限或品种查看真实历史序列；点击图表进入完整资产详情。',
}: Props) {
  return (
    <section className="market-data-overview">
      <header className="market-data-overview-head">
        <div>
          <p>{kicker}</p>
          <h1>{title}</h1>
          <span>{description}</span>
        </div>
        <div className="market-data-overview-status">
          <i />
          各卡片独立显示实际数据日期
        </div>
      </header>
      <MarketCommentaryPanel />
      <MarketDataConnectionPanel />
      <OverviewAnomalyStrip onOpen={onOpen} onOpenQuickSwitcher={onOpenQuickSwitcher} />
      <div className="market-data-overview-grid">
        <ChinaGovernmentCard onOpen={(term) => onOpen('cgb', { term })} />
        <CreditCard onOpen={(term) => onOpen('credit', { term })} />
        <FuturesCard onOpen={(variety, contract) => onOpen('futures', { variety, contract })} />
        <UstCard onOpen={(term) => onOpen('ust', { term })} />
      </div>
    </section>
  )
}
