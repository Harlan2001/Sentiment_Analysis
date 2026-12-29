/**
 * 右侧市场数据面板 — 跨资产快照（与左侧资产筛选联动）+ 债市热议主线榜 + 国债曲线/因子/AI摘要
 */
import React, { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { fetchMarketPanel } from '@/api/market'
import { fetchCreditSpreadOverview } from '@/api/creditSpread'
import { fetchFuturesOverview } from '@/api/futures'
import { fetchTreasurySpread } from '@/api/treasury'
import { useRecommendRankings } from '../hooks/useRecommendRankings'
import YieldCardGrid from './YieldCardGrid'
import FactorActivityBar from './FactorActivityBar'
import AIMarketSummary from './AIMarketSummary'
import { Skeleton } from '@/components/ui'
import './market-alpha.css'
import type { AssetScope } from '@/types'

const SCOPE_LABELS: Record<string, string> = {
  cgb: '中国国债',
  credit: '信用债',
  futures: '国债期货',
  ust: '美债',
}

const THEME_CATEGORY_LABELS: Record<string, string> = {
  ALL: '全部',
  POLICY: '政策监管',
  MACRO: '宏观经济',
  LIQUIDITY: '资金流动',
  MARKET: '市场供需',
  CREDIT: '信用风险',
  GLOBAL: '海外市场',
  INDUSTRY: '行业产业',
  SENTIMENT: '市场情绪',
}

interface Props {
  onYieldClick: (period: string) => void
  onFactorClick: (factorId: number) => void
  onResearchFactorClick?: (factorRef: string) => void
  onSummaryClick: () => void
}

const MarketSidePanel: React.FC<Props> = ({ onYieldClick, onFactorClick, onSummaryClick, onResearchFactorClick }) => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [selectedTheme, setSelectedTheme] = useState<string>('ALL')
  const rawScope = searchParams.get('asset_scope')
  const activeScope = rawScope && rawScope in SCOPE_LABELS ? rawScope : null

  const { data, isLoading, isError } = useQuery({
    queryKey: ['discover', 'market-panel'],
    queryFn: fetchMarketPanel,
    staleTime: 0,
    refetchOnMount: true,
  })
  const rankings = useRecommendRankings(7, { asset_scope: activeScope as AssetScope | undefined ?? undefined })
  const credit = useQuery({
    queryKey: ['market-side', 'credit', '10Y'],
    queryFn: () => fetchCreditSpreadOverview('10Y'),
    staleTime: 5 * 60 * 1000,
  })
  const futures = useQuery({
    queryKey: ['market-side', 'futures'],
    queryFn: fetchFuturesOverview,
    staleTime: 5 * 60 * 1000,
  })
  const ust = useQuery({
    queryKey: ['market-side', 'ust', '10Y'],
    queryFn: () => fetchTreasurySpread('10Y'),
    staleTime: 5 * 60 * 1000,
  })

  const categoryTabs = useMemo(() => {
    const dist = rankings.data?.category_distribution ?? []
    const top = dist.slice(0, 4).map((item) => ({
      key: item.category,
      label: THEME_CATEGORY_LABELS[item.category] ?? item.category,
      count: item.news_count,
    }))
    return [{ key: 'ALL', label: '全部', count: dist.reduce((acc, item) => acc + item.news_count, 0) }, ...top]
  }, [rankings.data])

  const filteredHotFactors = useMemo(() => {
    const factors = rankings.data?.hot_factors ?? []
    const list =
      selectedTheme === 'ALL'
        ? factors
        : factors.filter((item) => item.category === selectedTheme)
    return (list.length > 0 ? list : factors).slice(0, 5)
  }, [rankings.data, selectedTheme])

  const handleSummarizeTheme = () => {
    const themeLabel = THEME_CATEGORY_LABELS[selectedTheme] ?? selectedTheme
    const factorNames = filteredHotFactors.map((item) => item.name).slice(0, 4).join('、')
    const prompt = factorNames
      ? `请结合近7日债市资讯与行情，综述「${themeLabel}」主线的核心驱动，重点分析 ${factorNames} 对利率与债券市场的综合影响。`
      : `请结合近7日债市资讯与行情，综述「${themeLabel}」主线的核心逻辑、多空分歧及后续关注要点。`
    navigate(`/chat?prefill=${encodeURIComponent(prompt)}`)
  }

  if (isLoading) {
    return (
      <div className="p-2 space-y-2">
        <Skeleton height="320px" variant="rectangular" />
        <Skeleton height="140px" variant="rectangular" />
        <Skeleton height="100px" variant="rectangular" />
        <Skeleton height="80px" variant="rectangular" />
      </div>
    )
  }

  if (isError || !data) {
    return <div className="flex items-center justify-center h-64 text-ink-2 text-xs p-4">市场数据加载失败</div>
  }

  const posCount = rankings.data?.direction_board?.positive?.length ?? 0
  const negCount = rankings.data?.direction_board?.negative?.length ?? 0

  return (
    <div className="flex flex-col gap-2 p-2">
      <section className="cross-asset-snapshot" aria-label="跨资产快照">
        <header>
          <span>跨资产快照</span>
          <button type="button" onClick={() => navigate('/info')}>
            市场 ↗
          </button>
        </header>
        <div>
          <button
            type="button"
            className={activeScope === 'cgb' ? 'is-scope-active' : undefined}
            onClick={() => navigate('/info?asset=cgb')}
          >
            <span>中国10Y</span>
            <strong>{data.yields.items.find((item) => item.period === '10Y')?.value.toFixed(3) ?? '—'}%</strong>
          </button>
          <button
            type="button"
            className={activeScope === 'credit' ? 'is-scope-active' : undefined}
            onClick={() => navigate('/info?asset=credit')}
          >
            <span>10Y信用利差</span>
            <strong>{credit.data?.latest ? `${credit.data.latest.spread_bp.toFixed(1)}bp` : '—'}</strong>
          </button>
          <button
            type="button"
            className={activeScope === 'futures' ? 'is-scope-active' : undefined}
            onClick={() => navigate('/info?asset=futures')}
          >
            <span>T会员多空比</span>
            <strong>{futures.data?.comparison.find((item) => item.variety === 'T')?.ratio?.toFixed(3) ?? '—'}</strong>
          </button>
          <button
            type="button"
            className={activeScope === 'ust' ? 'is-scope-active' : undefined}
            onClick={() => navigate('/info?asset=ust')}
          >
            <span>美国10Y</span>
            <strong>{ust.data?.latest ? `${ust.data.latest.us.toFixed(3)}%` : '—'}</strong>
          </button>
          <button
            type="button"
            className={activeScope === 'ust' ? 'is-scope-active' : undefined}
            onClick={() => navigate('/info?asset=ust')}
          >
            <span>10Y中美利差</span>
            <strong>{ust.data?.latest ? `${ust.data.latest.spread_bp.toFixed(0)}bp` : '—'}</strong>
          </button>
        </div>
        <p>各指标使用自身最近有效市场日期，点击进入对应资产详情。</p>
      </section>

      {activeScope && activeScope !== 'cgb' && (
        <div className="market-side-scope-hint" role="status">
          <span>已联动高亮「{SCOPE_LABELS[activeScope]}」快照</span>
          <button type="button" onClick={() => navigate(`/info?asset=${activeScope}`)}>
            进入终端 ↗
          </button>
        </div>
      )}

      {filteredHotFactors.length > 0 && (
        <section className="market-hot-themes" aria-label="债市热议主线">
          <div className="market-hot-themes-head">
            <strong>债市热议主线（近7日）</strong>
            <button
              type="button"
              className="news-ask-ai-btn"
              onClick={handleSummarizeTheme}
            >
              一键 AI 综述
            </button>
          </div>
          <div className="market-hot-themes-tabs" role="tablist" aria-label="主线维度">
            {categoryTabs.map((tab) => (
              <button
                key={tab.key}
                type="button"
                role="tab"
                aria-selected={selectedTheme === tab.key}
                className={`market-hot-themes-tab${selectedTheme === tab.key ? ' is-active' : ''}`}
                onClick={() => setSelectedTheme(tab.key)}
              >
                {tab.label}
                {tab.count > 0 ? ` ${tab.count}` : ''}
              </button>
            ))}
          </div>
          <div className="market-hot-themes-list">
            {filteredHotFactors.map((factor) => (
              <button
                key={factor.id}
                type="button"
                className="market-hot-theme-row"
                onClick={() => factor.factor_ref ? onResearchFactorClick?.(factor.factor_ref) : onFactorClick(factor.id)}
              >
                <span>{factor.name}</span>
                <span className="market-hot-theme-meta">
                  <span>{factor.news_count}条</span>
                  {factor.hit_rate != null && <span>命中 {(factor.hit_rate * 100).toFixed(0)}%</span>}
                </span>
              </button>
            ))}
          </div>
          <div className="market-hot-themes-stats">
            <span>榜单多空：利多 {posCount} / 利空 {negCount}</span>
            <span>基于近7日实盘资讯</span>
          </div>
        </section>
      )}

      <div className="market-side-context-label">
        <span>国债曲线与信号基准</span>
        <strong>中国国债</strong>
      </div>
      <YieldCardGrid yields={data.yields} onYieldClick={onYieldClick} />
      {data.factors.length > 0 && <div>
        <p className="text-xs text-[color:var(--text-muted)]">历史国债因子活跃度</p>
        <FactorActivityBar factors={data.factors} onFactorClick={onFactorClick} />
      </div>}
      {data.ai_summary ? (
        <AIMarketSummary data={data.ai_summary} onClick={onSummaryClick} />
      ) : (
        <div className="rounded-xl bg-surface border border-line p-3 text-center text-xs text-ink-3">
          AI 市场摘要暂无数据
        </div>
      )}
    </div>
  )
}

export default MarketSidePanel
