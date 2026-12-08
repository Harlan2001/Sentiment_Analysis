import { describe, expect, it, vi, beforeEach } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '@/test/render'
import { ForecastGaugeCard } from './ForecastGaugeCard'
import { FactorScreenerPane } from './MarketTerminalBatch2'
import { TerminalAlertsPopover, TerminalPortfolioDockPane, TerminalWatchlistPanel } from './MarketPortfolioWatchlist'
import { TerminalBacktestPane, TerminalStrategyDockPane } from './MarketBacktestStrategy'
import { TerminalDocDrawer } from './MarketTerminalDrawer'
import type { BacktestOverviewResponse, ForecastDiagnosisResponse, ForecastReport } from '@/types'

vi.mock('@/components/ECharts', () => ({
  default: ({ option }: { option: unknown }) => (
    <div data-testid="mock-terminal-echarts">{JSON.stringify(Boolean(option))}</div>
  ),
}))

const mockMarketApi = vi.hoisted(() => ({
  fetchResearchFactors: vi.fn(),
  fetchAllFactors: vi.fn(),
  fetchForecastReport: vi.fn(),
  fetchForecastHistory: vi.fn(),
}))

const mockWatchlistApi = vi.hoisted(() => ({
  getWatchlistItems: vi.fn(),
  addWatchlistItem: vi.fn(),
  removeWatchlistItem: vi.fn(),
  listMonitoringRules: vi.fn(),
  updateMonitoringRule: vi.fn(),
  createMonitoringRule: vi.fn(),
  markResearchAlertRead: vi.fn(),
}))

const mockPortfolioApi = vi.hoisted(() => ({
  listPortfolios: vi.fn(),
  getPortfolio: vi.fn(),
  getResearchPortfolioContract: vi.fn(),
  getPortfolioRunHistory: vi.fn(),
  calculatePortfolioRisk: vi.fn(),
  runPortfolioScenario: vi.fn(),
}))

const mockStrategyApi = vi.hoisted(() => ({
  getStrategyConversations: vi.fn(),
  getStrategyConversation: vi.fn(),
  createStrategyConversation: vi.fn(),
}))

vi.mock('@/api/market', async () => {
  const actual = await vi.importActual<typeof import('@/api/market')>('@/api/market')
  return {
    ...actual,
    ...mockMarketApi,
  }
})

vi.mock('@/api/watchlist', async () => {
  const actual = await vi.importActual<typeof import('@/api/watchlist')>('@/api/watchlist')
  return {
    ...actual,
    ...mockWatchlistApi,
  }
})

vi.mock('@/api/portfolio', async () => {
  const actual = await vi.importActual<typeof import('@/api/portfolio')>('@/api/portfolio')
  return {
    ...actual,
    ...mockPortfolioApi,
  }
})

vi.mock('@/api/strategy', async () => {
  const actual = await vi.importActual<typeof import('@/api/strategy')>('@/api/strategy')
  return {
    ...actual,
    ...mockStrategyApi,
  }
})

beforeEach(() => {
  vi.clearAllMocks()
  mockWatchlistApi.getWatchlistItems.mockResolvedValue({ items: [] })
  mockPortfolioApi.getPortfolioRunHistory.mockResolvedValue({ risk_runs: [], scenario_runs: [] })
})

describe('ForecastGaugeCard 真实中文 full_report 与诊断对齐', () => {
  it('renders Chinese full_report probabilities, BP, horizon switch, and Chinese diagnosis hit rate', async () => {
    const user = userEvent.setup()
    const reports: ForecastReport[] = [
      {
        trade_date: '2026-12-05',
        model_name: 'glm-4',
        prompt_version: 'v2',
        forecast_type: 'full_report',
        created_at: '2026-12-05T09:00:00',
        prediction: {
          报告摘要: '资金面偏松支撑债市走强',
          预测结果: {
            日: { 上涨概率: 0.7, 下跌概率: 0.3, 上涨基点: 2.5, 下跌基点: -1.0, 置信度: 0.68, 分析理由: '短端资金偏紧' },
            周: {
              上涨概率: 0.25,
              下跌概率: 0.75,
              上涨基点: 1.0,
              下跌基点: -4.2,
              置信度: 0.82,
              分析理由: '降准预期升温',
            },
            月: { 上涨概率: 0.4, 下跌概率: 0.6, 上涨基点: 2.0, 下跌基点: -6.0, 置信度: 0.74, 分析理由: '配置需求强劲' },
          },
        } as unknown as ForecastReport['prediction'],
      },
    ]
    const diagnosis: ForecastDiagnosisResponse = {
      period: '10Y',
      report_count: 60,
      generated_at: '2026-12-05',
      horizons: [
        {
          horizon: '日',
          holding_days: 1,
          sample_size: 40,
          hit_count: 26,
          hit_rate: 0.65,
          majority_base: 0.52,
          delta: 0.13,
          avg_abs_error_bp: 1.8,
          predicted_up_share: 0.45,
          actual_up_share: 0.48,
          confidence_interval: null,
          quality: 'effective',
          confidence_buckets: [],
          calibration: [],
        },
        {
          horizon: '周',
          holding_days: 5,
          sample_size: 50,
          hit_count: 35,
          hit_rate: 0.7,
          majority_base: 0.55,
          delta: 0.15,
          avg_abs_error_bp: 3.2,
          predicted_up_share: 0.4,
          actual_up_share: 0.44,
          confidence_interval: null,
          quality: 'effective',
          confidence_buckets: [],
          calibration: [],
        },
      ],
    }

    renderWithProviders(<ForecastGaugeCard reports={reports} diagnosis={diagnosis} />)

    // 默认选中周度：收益率下行、75%、-4.2bp、置信度 82%、历史胜率 70.0%
    expect(screen.getByText('收益率下行')).toBeInTheDocument()
    expect(screen.getByText('上行 25% / 下行 75%')).toBeInTheDocument()
    expect(screen.getByText('-4.2bp')).toBeInTheDocument()
    expect(screen.getByText('置信度 82%')).toBeInTheDocument()
    expect(screen.getByText('70.0%')).toBeInTheDocument()

    // 切换至日度：收益率上行、70%、+2.5bp、历史胜率 65.0%
    await user.click(screen.getByRole('button', { name: '日' }))
    expect(screen.getByText('收益率上行')).toBeInTheDocument()
    expect(screen.getByText('上行 70% / 下行 30%')).toBeInTheDocument()
    expect(screen.getByText('+2.5bp')).toBeInTheDocument()
    expect(screen.getByText('65.0%')).toBeInTheDocument()
  })
})

describe('FactorScreenerPane 四资产研究因子与多空方向合并筛选', () => {
  it('merges legacy direction stats onto research factors and filters 利多/利空 accurately', async () => {
    const user = userEvent.setup()
    const onOpenResearch = vi.fn()
    const onOpenLegacy = vi.fn()
    const onPin = vi.fn()

    mockMarketApi.fetchResearchFactors.mockResolvedValue({
      factors: [
        {
          id: 11,
          code: 'RRR_CUT',
          name: '全面降准',
          category: 'LIQUIDITY',
          scope_type: 'public',
          asset_scopes: ['cgb', 'credit'],
          status: 'active',
          activity_30d: 18,
          activity_7d: 5,
          activity_365d: 80,
          news_count: 80,
          recent_news_count: 18,
          historical_effectiveness: { sample_count: 42 },
          latest_event_at: '2026-12-05 10:00:00',
        },
        {
          id: 'r-99',
          code: 'CREDIT_SPREAD_SHOCK',
          name: '城投利差收窄',
          category: 'CREDIT',
          scope_type: 'asset_specific',
          namespace: 'credit',
          asset_scopes: ['credit'],
          status: 'active',
          activity_30d: 9,
          activity_7d: 2,
          activity_365d: 20,
          news_count: 20,
          recent_news_count: 9,
          historical_effectiveness: { sample_count: 0 },
          latest_event_at: '2026-12-04 14:00:00',
        },
      ],
    })
    mockMarketApi.fetchAllFactors.mockResolvedValue({
      factors: [
        {
          id: 11,
          code: 'RRR_CUT',
          name: '全面降准',
          category: 'LIQUIDITY',
          current_direction: '利多',
          positive_count: 15,
          negative_count: 2,
          neutral_count: 1,
          trend_7d: [1, 2, 1, 3, 2, 4, 5],
        },
      ],
    })

    renderWithProviders(
      <FactorScreenerPane
        asset="cgb"
        pinnedFactorId={null}
        onPinFactor={onPin}
        onOpenFactor={onOpenLegacy}
        onOpenResearchFactor={onOpenResearch}
      />
    )

    expect(await screen.findByText('全面降准')).toBeInTheDocument()
    // 利多筛选命中合并后的 全面降准
    await user.click(screen.getByRole('button', { name: '利多' }))
    expect(screen.getByText('全面降准')).toBeInTheDocument()
    expect(screen.getByText('42 样本')).toBeInTheDocument()

    // 切换利空应无匹配
    await user.click(screen.getByRole('button', { name: '利空' }))
    expect(screen.getByText('无匹配因子')).toBeInTheDocument()

    // 切回全部方向并切到信用债资产，点击 r-99 应走研究因子详情回调
    await user.click(screen.getByRole('button', { name: '全部方向' }))
    await user.selectOptions(screen.getByLabelText('按资产筛选因子'), 'credit')
    expect(screen.getByText('城投利差收窄')).toBeInTheDocument()
    await user.click(screen.getByText('城投利差收窄'))
    expect(onOpenResearch).toHaveBeenCalledWith('r-99')
  })
})

describe('TerminalAlertsPopover 与 TerminalWatchlistPanel', () => {
  it('marks research alert as read and toggles monitoring rule in-place', async () => {
    const user = userEvent.setup()
    const onRefresh = vi.fn()
    mockWatchlistApi.markResearchAlertRead.mockResolvedValue({})
    mockWatchlistApi.listMonitoringRules.mockResolvedValue({
      items: [
        {
          id: 'rule-1',
          watchlist_item_id: 'w-1',
          current_version: 2,
          asset_type: 'cn_gov_bond',
          instrument_id: '10Y',
          metric_key: 'yield',
          condition_type: 'threshold',
          operator: 'gte',
          threshold_value: 1.8,
          threshold_unit: '%',
          data_source: 'chinabond',
          source_frequency_seconds: 3600,
          check_frequency_seconds: 3600,
          maximum_data_age_seconds: 86400,
          user_timezone: 'Asia/Shanghai',
          cooldown_seconds: 3600,
          enabled: true,
        },
      ],
    })
    mockWatchlistApi.updateMonitoringRule.mockResolvedValue({})

    renderWithProviders(
      <TerminalAlertsPopover
        asset="cgb"
        assetLabel="中国国债"
        instrumentId="10Y"
        latestDisplay="1.56%"
        unit="%"
        dataSource="chinabond"
        alerts={[
          {
            id: 'al-1',
            rule_id: 'rule-1',
            rule_version: 2,
            asset_type: 'cn_gov_bond',
            instrument_id: '10Y',
            observed_value: 1.82,
            comparison_value: 1.8,
            data_at: '2026-12-05T09:00:00',
            acquired_at: '2026-12-05T09:05:00',
            evaluated_at: '2026-12-05T09:05:00',
            triggered_at: '2026-12-05T09:06:00',
            source_record_id: null,
            status: 'unread',
            detail_url: null,
            message: '10Y 收益率突破 1.80%',
            read_at: null,
          },
        ]}
        onRefreshAlerts={onRefresh}
        onClose={vi.fn()}
      />
    )

    await user.click(screen.getByRole('button', { name: '标记已读' }))
    await waitFor(() => expect(mockWatchlistApi.markResearchAlertRead).toHaveBeenCalledWith('al-1'))
    expect(onRefresh).toHaveBeenCalled()

    await user.click(screen.getByRole('tab', { name: '监测规则' }))
    expect(await screen.findByText('本看板')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '停用' }))
    await waitFor(() =>
      expect(mockWatchlistApi.updateMonitoringRule).toHaveBeenCalledWith(
        'rule-1',
        expect.objectContaining({ enabled: false })
      )
    )
  })

  it('opens watched macro in sub-pane and removes watchlist item in-place', async () => {
    const user = userEvent.setup()
    const onPinMacro = vi.fn()
    mockWatchlistApi.removeWatchlistItem.mockResolvedValue({ deleted: true })

    renderWithProviders(
      <TerminalWatchlistPanel
        items={[
          {
            id: 'w-macro',
            object_type: 'macro_signal',
            object_id: 'CPI_YOY',
            title: 'CPI同比(%)',
            source_url: '/factors?view=macro',
            metadata: {},
            created_at: '2026-12-05',
            updated_at: '2026-12-05',
          },
        ]}
        isLoading={false}
        onOpenNews={vi.fn()}
        onOpenFactor={vi.fn()}
        onPinMacroSubPane={onPinMacro}
      />
    )

    await user.click(screen.getByText('CPI同比(%)'))
    expect(onPinMacro).toHaveBeenCalledWith('CPI_YOY')

    await user.click(screen.getByLabelText('取消关注 CPI同比(%)'))
    await waitFor(() => expect(mockWatchlistApi.removeWatchlistItem).toHaveBeenCalledWith('w-macro'))
  })
})

describe('TerminalPortfolioDockPane 模拟持仓与风险情景测算', () => {
  it('renders simulated position columns and runs risk coverage + scenario calculation', async () => {
    const user = userEvent.setup()
    mockPortfolioApi.listPortfolios.mockResolvedValue({
      items: [
        {
          id: 'pf-sim',
          name: '多资产模拟组合',
          description: null,
          size_amount: 50000000,
          as_of_date: '2026-12-05',
          target_duration: null,
          status: 'active',
          portfolio_mode: 'simulated_position',
          version: 3,
          created_at: '2026-12-01',
          updated_at: '2026-12-05',
          holdings_count: 1,
          invested_weight: 100,
          cash_weight: 0,
        },
      ],
      total: 1,
    })
    mockPortfolioApi.getPortfolio.mockResolvedValue({
      id: 'pf-sim',
      name: '多资产模拟组合',
      description: null,
      size_amount: 50000000,
      as_of_date: '2026-12-05',
      target_duration: null,
      status: 'active',
      portfolio_mode: 'simulated_position',
      base_currency: 'CNY',
      version: 3,
      created_at: '2026-12-01',
      updated_at: '2026-12-05',
      holdings: [],
      metrics: {
        invested_weight: 100,
        cash_weight: 0,
        weighted_duration: null,
        weighted_yield: null,
        duration_coverage: null,
        yield_coverage: null,
        max_holding_weight: null,
        max_holding_share_of_invested: null,
        asset_allocations: [{ category: '国债期货', weight: 100 }],
        risk_items: [{ code: 'FUT_EXP', level: 'medium', title: '期货杠杆敞口提醒', detail: '关注基差波动' }],
      },
    })
    mockPortfolioApi.getResearchPortfolioContract.mockResolvedValue({
      portfolio: {
        id: 'pf-sim',
        mode: 'simulated_position',
        name: '多资产模拟组合',
        base_currency: 'CNY',
        hypothetical_capital: 50000000,
        as_of: '2026-12-05T00:00:00+08:00',
        input_source: 'manual',
        version: 3,
      },
      positions: [
        {
          id: 'pos-1',
          asset_scope: 'china_government_bond_futures',
          instrument_id: 'T2603',
          position_direction: 'long',
          original_currency: 'CNY',
          contract_count: 20,
          market_value: 20500000,
          data_quality: 'verified',
          input_source: 'manual',
          version: 3,
        },
      ],
    })
    mockPortfolioApi.calculatePortfolioRisk.mockResolvedValue({
      run_id: 'run-1',
      calculation_version: 'p6-v1',
      valuation_as_of: '2026-12-05T10:00:00Z',
      summaries: [
        {
          asset_scope: 'china_government_bond_futures',
          risk_factor: 'cffex.futures_price',
          risk_type: 'DV01',
          risk_direction: 'net_exposure',
          value: 12500,
          unit: 'CNY/bp',
          result_state: 'normal',
          coverage: { covered_instrument_count: 1, total_instrument_count: 1 },
        },
      ],
      results: [],
      limitations: [],
    })
    mockPortfolioApi.runPortfolioScenario.mockResolvedValue({
      run_id: 'sc-1',
      status: 'normal',
      calculation_version: 'p6-v1',
      totals_by_currency: { CNY: -125000 },
      limitations: ['一阶近似'],
    })

    renderWithProviders(<TerminalPortfolioDockPane asset="futures" />)

    expect(await screen.findByText('T2603')).toBeInTheDocument()
    expect(screen.getByText('模拟持仓')).toBeInTheDocument()
    expect(screen.getByText('多头')).toBeInTheDocument()
    expect(screen.getByText('20 手')).toBeInTheDocument()
    expect(screen.getByText('本看板')).toBeInTheDocument()

    // 切换到风险与情景测算
    await user.click(screen.getByRole('button', { name: '风险与情景测算' }))
    await user.click(screen.getByRole('button', { name: '检查风险覆盖' }))
    expect(await screen.findByText('12,500 CNY/bp')).toBeInTheDocument()

    // 执行情景冲击
    await user.click(screen.getByRole('button', { name: '执行情景' }))
    expect(await screen.findByText('-125,000')).toBeInTheDocument()
  })
})

describe('TerminalBacktestPane、TerminalStrategyDockPane 与策略报告抽屉', () => {
  it('renders backtest stats, filters by sufficiency, and opens factor detail on row click', async () => {
    const user = userEvent.setup()
    const onOpenFactor = vi.fn()
    const data: BacktestOverviewResponse = {
      holding_days: 5,
      min_samples: 20,
      summary: { factors: 2, total_samples: 50, avg_hit_rate: 0.62, avg_base: 0.52, sufficient: 1, above_base: 1 },
      items: [
        {
          factor_code: 'RRR_CUT',
          factor_id: 1,
          factor_name: '全面降准',
          sample_size: 40,
          hit_rate: 0.65,
          majority_base: 0.52,
          avg_move_bp: -3.2,
          median_move_bp: -2.5,
          sufficient: true,
          delta: 0.13,
        },
        {
          factor_code: 'SMALL_SAMPLE',
          factor_id: 2,
          factor_name: '小样本因子',
          sample_size: 10,
          hit_rate: 0.8,
          majority_base: 0.5,
          avg_move_bp: -1.1,
          median_move_bp: -1.0,
          sufficient: false,
          delta: 0.3,
        },
      ],
    }

    renderWithProviders(
      <TerminalBacktestPane
        data={data}
        holding={5}
        onChangeHolding={vi.fn()}
        isLoading={false}
        isError={false}
        onRetry={vi.fn()}
        onOpenFactor={onOpenFactor}
      />
    )

    expect(screen.getByText('全面降准')).toBeInTheDocument()
    expect(screen.queryByText('小样本因子')).not.toBeInTheDocument()

    // 切换显示全部样本
    await user.click(screen.getByRole('button', { name: /仅样本充足/ }))
    expect(screen.getByText('小样本因子')).toBeInTheDocument()

    await user.click(screen.getByText('全面降准'))
    expect(onOpenFactor).toHaveBeenCalledWith(1)
  })

  it('filters strategies by verdict and displays structured metrics & Python code in TerminalDocDrawer', async () => {
    const user = userEvent.setup()
    const onOpenStrategy = vi.fn()
    mockStrategyApi.getStrategyConversations.mockResolvedValue({
      items: [
        {
          id: 101,
          title: '10Y 均线趋势策略',
          instrument: '10Y国债',
          status: 'active',
          current_local_version_no: 2,
          last_message_at: '2026-12-05',
          created_at: '2026-12-01',
          updated_at: '2026-12-05',
          summary: {
            turn_status: 'succeeded',
            verdict: 'passed',
            verdict_passed: true,
            failure_reason: null,
            instrument: '10Y国债',
            instrument_code: 'T',
            backtest_mode: 'bar',
            candle_interval: '1d',
            trade_count: 15,
            annual_return: '4.6%',
          },
        },
        {
          id: 102,
          title: '零成交测试草案',
          instrument: '信用债',
          status: 'active',
          current_local_version_no: 1,
          last_message_at: '2026-12-04',
          created_at: '2026-12-01',
          updated_at: '2026-12-04',
          summary: {
            turn_status: 'succeeded',
            verdict: 'no_trade',
            verdict_passed: false,
            failure_reason: 'no_trade',
            instrument: '信用债',
            instrument_code: null,
            backtest_mode: 'factor',
            candle_interval: '1d',
            trade_count: 0,
            annual_return: null,
          },
        },
      ],
    })

    renderWithProviders(<TerminalStrategyDockPane asset="cgb" onOpenStrategy={onOpenStrategy} />)

    expect(await screen.findByText('10Y 均线趋势策略')).toBeInTheDocument()
    expect(screen.getByText('零成交测试草案')).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('按验收结论筛选策略'), 'passed')
    expect(screen.getByText('10Y 均线趋势策略')).toBeInTheDocument()
    expect(screen.queryByText('零成交测试草案')).not.toBeInTheDocument()

    await user.click(screen.getByText('10Y 均线趋势策略'))
    expect(onOpenStrategy).toHaveBeenCalledWith(101)

    // 验证策略结构化抽屉：版本切换 + 核心指标 + 异常告警 + Python 代码
    mockStrategyApi.getStrategyConversation.mockResolvedValue({
      conversation: {
        id: 101,
        title: '10Y 均线趋势策略',
        instrument: '10Y国债',
        status: 'active',
        current_local_version_no: 2,
        last_message_at: '2026-12-05',
        created_at: '2026-12-01',
        updated_at: '2026-12-05',
        summary: {
          turn_status: 'succeeded',
          verdict: 'passed',
          verdict_passed: true,
          failure_reason: null,
          instrument: '10Y国债',
          instrument_code: 'T',
          backtest_mode: 'bar',
          candle_interval: '1d',
          trade_count: 15,
          annual_return: '4.6%',
        },
      },
      versions: [
        {
          id: 1,
          source_message_id: 11,
          local_version_no: 1,
          name: 'v1',
          description: '第一版草案',
          code: 'def run_v1(): pass',
          backtest_passed: false,
          backtest_exit_code: '1',
          backtest_summary: 'log v1',
          backtest_metrics_json: [{ key: 'total_orders', label: 'Total Orders', value: '0', tier: 'core' }],
          created_at: '2026-12-04T10:00:00',
        },
        {
          id: 2,
          source_message_id: 12,
          local_version_no: 2,
          name: 'v2',
          description: '优化止损后的第二版',
          code: 'def run_v2(): return True',
          backtest_passed: true,
          backtest_exit_code: '0',
          backtest_summary: 'log v2',
          backtest_metrics_json: [
            { key: 'total_orders', label: 'Total Orders', value: '15', tier: 'core' },
            { key: 'compounding_annual_return', label: 'Compounding Annual Return', value: '4.6%', tier: 'core' },
            { key: 'drawdown', label: 'Drawdown', value: '1.2%', tier: 'core' },
            {
              key: 'sharpe_ratio',
              label: 'Sharpe Ratio',
              value: '99.9',
              tier: 'risk',
              anomaly: '波动率过小导致除式爆炸',
            },
          ],
          created_at: '2026-12-05T10:00:00',
        },
      ],
      messages: [
        {
          id: 12,
          sequence_no: 2,
          role: 'assistant',
          content: '复盘分析正文',
          status: 'succeeded',
          validation_json: { verdict: 'passed' },
          created_at: '2026-12-05T10:00:00',
          updated_at: '2026-12-05T10:00:00',
        },
      ],
    })

    renderWithProviders(
      <TerminalDocDrawer target={{ type: 'strategy', id: 101 }} onClose={vi.fn()} onOpenNews={vi.fn()} />
    )

    expect(await screen.findByText('def run_v2(): return True')).toBeInTheDocument()
    expect(screen.getByText(/波动率过小导致除式爆炸/)).toBeInTheDocument()
    expect(screen.getAllByText('4.6%').length).toBeGreaterThanOrEqual(2)

    // 切到 v1 版本应更新代码区
    await user.selectOptions(screen.getByLabelText('切换策略版本'), '1')
    expect(screen.getByText('def run_v1(): pass')).toBeInTheDocument()
  })
})
