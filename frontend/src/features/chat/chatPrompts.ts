export type ChatPromptCategoryId = 'market' | 'policy' | 'cross_asset' | 'materials'

export interface ChatPromptTemplate {
  id: string
  title: string
  summary: string
  prompt: string
}

export interface ChatPromptCategory {
  id: ChatPromptCategoryId
  label: string
  templates: ChatPromptTemplate[]
}

export const CHAT_PROMPT_CATEGORIES: ChatPromptCategory[] = [
  {
    id: 'market',
    label: '市场变化',
    templates: [
      {
        id: 'market-10y-move',
        title: '10Y 国债近期波动归因',
        summary: '梳理近一周收益率变化、主要驱动新闻与反向证据',
        prompt: '请梳理近一周 10年期国债收益率的主要变化原因，列出最关键的新闻依据、传导逻辑以及需要关注的反向风险。',
      },
      {
        id: 'market-factors-heat',
        title: '当前高热度债市因子',
        summary: '汇总近期活跃度最高的利多/利空因子与信号方向',
        prompt: '近期债券市场活跃度最高的因子有哪些？请按利多与利空拆分，并说明当前主导市场情绪的核心线索。',
      },
      {
        id: 'market-futures-pos',
        title: '国债期货多空持仓动向',
        summary: '结合 T / TL 会员持仓与现货走势观察机构态度',
        prompt: '请结合最新国债期货持仓结构与 10年期国债走势，分析当前机构多空分歧及后续关注点。',
      },
    ],
  },
  {
    id: 'policy',
    label: '政策与资金面',
    templates: [
      {
        id: 'policy-pboc',
        title: '央行操作与资金面传导',
        summary: '跟踪公开市场投放、流动性表态与短端利率影响',
        prompt: '近期央行公开市场操作和货币政策表态有哪些边际变化？对短端资金面及国债期限曲线有何影响？',
      },
      {
        id: 'policy-fiscal',
        title: '财政供给与发债节奏',
        summary: '评估政府债发行节奏对超长端（30Y）的供给扰动',
        prompt: '近期财政政策和政府债供给节奏有哪些重要信号？对 10年期国债和 30年期国债曲线形态会产生怎样的扰动？',
      },
      {
        id: 'policy-macro-data',
        title: '最新宏观数据债市解读',
        summary: '围绕通胀、社融、PMI 等数据评估基本面定价',
        prompt: '请基于最新公布的重要宏观经济数据与相关新闻，评估当前基本面对中国国债收益率的定价方向与不确定性。',
      },
    ],
  },
  {
    id: 'cross_asset',
    label: '跨资产比较',
    templates: [
      {
        id: 'cross-cn-us',
        title: '中美利差与美债传导',
        summary: '对比 10Y 中债与 10Y 美债走势及外部约束',
        prompt: '请分析近期 10年期美债收益率与中美利差的变化，并说明外部利率波动对中国国债的传导路径与边界。',
      },
      {
        id: 'cross-credit-spread',
        title: '信用利差压缩/走阔跟踪',
        summary: '对照整体信用债曲线与同期限国债变化',
        prompt: '当前 10年期信用利差处于什么变化趋势？请结合利率债走势和市场情绪分析信用债整体性价比与风险点。',
      },
      {
        id: 'cross-curve-steep',
        title: '国债期限结构（10Y-2Y）',
        summary: '观察牛陡/熊平特征与后续曲线交易线索',
        prompt: '请结合 2年期国债、10年期国债和 30年期国债的近期表现，分析当前国债期限曲线的陡峭/平坦化特征及驱动因素。',
      },
    ],
  },
  {
    id: 'materials',
    label: '材料分析',
    templates: [
      {
        id: 'mat-paper-review',
        title: '审阅上传的金融/策略论文',
        summary: '提炼研究假设、数据样本、可复现性与债市适用条件',
        prompt: '请基于我挂载的文件，梳理核心研究假设、数据样本、主要结论与方法局限，并标明关键结论对应的页码或段落位置。',
      },
      {
        id: 'mat-policy-compare',
        title: '对照政策原文提炼债市影响',
        summary: '从政策文件或研报摘录中提取超预期表述与传导链',
        prompt: '请结合挂载的政策文件或研报内容，提炼与债券市场最相关的核心表述、预期差及后续观察指标，并注明出处位置。',
      },
      {
        id: 'mat-brief-card',
        title: '整理成晨会一页纪要',
        summary: '将当前材料浓缩为核心判断、证据清单与反向风险',
        prompt: '请把当前挂载材料和最新债市信息整理成一份适合晨会汇报的精简纪要，按“核心判断、关键依据、反向证据、后续跟踪”输出。',
      },
    ],
  },
]
