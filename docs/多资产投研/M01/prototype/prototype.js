"use strict";
// Design-only fixtures. This page never calls a market API or an LLM.
const ASSETS = {
  cgb: {
    name: "中国国债",
    code: "CGB",
    metric: "到期收益率",
    term: "10Y",
    value: "1.490",
    unit: "%",
    delta: "−1.0 bp",
    direction: "fall",
    terms: ["2Y", "5Y", "10Y", "30Y"],
    values: ["1.060", "1.220", "1.490", "1.950"],
    line: [34, 30, 33, 22, 27, 24, 31, 38, 32, 41, 43, 48],
  },
  credit: {
    name: "AAA 中短票",
    code: "CREDIT",
    metric: "同期限国债利差",
    term: "10Y",
    value: "9.0",
    unit: "bp",
    delta: "0.0 bp",
    direction: "",
    terms: ["1Y", "3Y", "5Y", "10Y"],
    values: ["11.0", "14.0", "17.0", "9.0"],
    line: [33, 32, 29, 26, 30, 33, 28, 32, 37, 37, 36, 36],
  },
  futures: {
    name: "国债期货",
    code: "FUTURES",
    metric: "具体合约收盘价",
    term: "T2703",
    value: "110.580",
    unit: "元",
    delta: "+0.120 元",
    direction: "rise",
    terms: ["TS", "TF", "T", "TL"],
    values: ["102.848", "107.185", "110.580", "119.490"],
    line: [47, 43, 45, 38, 41, 32, 29, 31, 25, 20, 22, 17],
  },
  ust: {
    name: "美国国债",
    code: "UST",
    metric: "到期收益率",
    term: "10Y",
    value: "5.080",
    unit: "%",
    delta: "+1.0 bp",
    direction: "rise",
    terms: ["2Y", "5Y", "10Y", "30Y"],
    values: ["4.860", "4.730", "5.080", "5.420"],
    line: [45, 37, 40, 32, 27, 31, 30, 25, 19, 23, 21, 18],
  },
};
const state = {
  page: "overview",
  scenario: "normal",
  role: "admin",
  asset: "cgb",
  term: "10Y",
  range: "1M",
  dataset: "price",
  tab: "events",
};
const pageNames = {
  overview: "市场总览",
  asset: "单资产研究",
  connection: "客户数据接入",
};
const main = document.getElementById("main"),
  dialog = document.getElementById("detail-dialog");
let toastTimer;
function badge(text, kind = "") {
  return `<span class="badge ${kind}">${text}</span>`;
}
function isMissing(key, term = key === "futures" ? "T" : "10Y") {
  return (
    ["unconfigured", "error"].includes(state.scenario) ||
    (state.scenario === "missing" &&
      term === { cgb: "30Y", credit: "3Y", futures: "TL", ust: "10Y" }[key])
  );
}
function heading(eyebrow, title, subtitle, actions = "") {
  return `<div class="page-heading"><div><div class="eyebrow">${eyebrow}</div><h1>${title}</h1><p class="subtitle">${subtitle}</p></div><div class="heading-actions">${actions}</div></div>`;
}
function notice() {
  if (state.scenario === "normal") return "";
  const text = {
    unconfigured: [
      "客户行情尚未接入",
      "当前未读取客户数据。可先查看接入要求，配置完成后再检查覆盖范围。",
      "查看接入要求",
      "connection",
      "",
    ],
    missing: [
      "部分标的缺少合格观测",
      "缺失值不作为 0 处理；可用资产仍可独立研究。未满足资格的预测、风险和回测保持受阻。",
      "查看缺口",
      "coverage",
      "",
    ],
    error: [
      "本次读取未完成",
      "示意错误：客户端点超时。当前不展示旧值作为新数据，不影响查看配置与历史证据。",
      "重试示意",
      "retry",
      "error",
    ],
  }[state.scenario];
  return `<div class="notice ${text[4]}" role="status"><span aria-hidden="true">${state.scenario === "error" ? "!" : "ⓘ"}</span><div class="notice-copy"><span class="notice-title">${text[0]}</span>${text[1]}</div><button class="text-button" data-action="${text[3]}">${text[2]}</button></div>`;
}
function spark(key) {
  if (isMissing(key)) return '<div class="state-empty">暂无合格观测</div>';
  const points = ASSETS[key].line.map((v, i) => `${i * 22},${v}`).join(" ");
  return `<svg viewBox="0 0 242 60" preserveAspectRatio="none" role="img" aria-label="${ASSETS[key].name}示意趋势，非实际行情"><defs><linearGradient id="fill-${key}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#087f89" stop-opacity=".12"/><stop offset="1" stop-color="#087f89" stop-opacity="0"/></linearGradient></defs><path d="M0 60 L${points.replaceAll(" ", " L")} L242 60Z" fill="url(#fill-${key})"/><polyline points="${points}" fill="none" stroke="#087f89" stroke-width="1.8" vector-effect="non-scaling-stroke"/></svg>`;
}
function card(key) {
  const a = ASSETS[key],
    missing = isMissing(key);
  return `<article class="quote-card"><div class="card-title"><h2>${a.name}</h2><span class="asset-code">${a.code}</span></div><div class="card-metric"><strong>${missing ? "—" : a.value}<span class="unit">${a.unit}</span></strong><span class="change ${missing ? "" : a.direction}">${missing ? "不可比较" : a.delta}</span></div><p class="metric-label">${a.term} · ${a.metric}${key === "futures" ? " / 每百元面值" : ""}</p><div class="spark">${spark(key)}</div><div class="card-bottom"><span>${missing ? "无有效数据" : "12-11 · 示意观测"}</span><a href="#asset?asset=${key}&term=${key === "futures" ? "T" : "10Y"}" aria-label="研究${a.name}">进入研究 ↗</a></div></article>`;
}
function overview() {
  const blocked = state.scenario !== "normal";
  return `${heading("MARKET OVERVIEW", "市场总览", "先看四类资产的变化，再进入具体标的研究。", '<button class="btn" data-action="source">数据来源与截止时间 ↗</button>')}<div class="status-line"><span class="status-dot">固定设计示意 · 非实时行情</span><span class="separate">|</span><span>各资产独立标注观测日</span><span class="separate">|</span><span>收益率变化用 bp，期货价格用元</span></div>${notice()}<div class="cards">${Object.keys(ASSETS).map(card).join("")}</div><div class="two-columns"><section class="panel"><div class="panel-head"><div><h2>关键标的</h2><p class="panel-subtitle">按资产分类展示 · 不跨不同单位排名</p></div><span class="badge neutral">4 类 / 16 标的</span></div><div class="table-wrap"><table class="data-table"><thead><tr><th>资产 / 标的</th><th class="num">观测值</th><th class="num">较前一观测</th><th>可用性</th><th>操作</th></tr></thead><tbody>${Object.entries(
    ASSETS,
  )
    .map(
      ([key, a]) =>
        `<tr><td><span class="instrument">${a.name}</span><small>${a.term} · ${a.metric}</small></td><td class="num">${isMissing(key) ? "—" : `${a.value} ${a.unit}`}</td><td class="num ${isMissing(key) ? "" : a.direction}">${isMissing(key) ? "—" : a.delta}</td><td>${isMissing(key) ? badge(state.scenario === "error" ? "读取失败" : "缺数据", state.scenario === "error" ? "error" : "warning") : badge("可查看")}</td><td><a class="text-button" href="#asset?asset=${key}&term=${key === "futures" ? "T" : "10Y"}" aria-label="打开${a.name}研究页">研究 ↗</a></td></tr>`,
    )
    .join(
      "",
    )}</tbody></table></div><p class="table-note">信用范围为 AAA 中短票基准曲线；期货为具体合约价格，会员持仓单独查看。所有观测值均为设计示意。</p></section><aside class="panel"><div class="panel-head"><h2>研究准备情况</h2><button class="text-button" data-action="qualification">说明</button></div><div class="ready-list"><div class="ready-item"><div class="ready-row"><span>行情与事件查看</span>${badge(blocked ? "需补数据" : "可研究", blocked ? "warning" : "")}</div><p>有合格观测的资产可独立查看。</p></div><div class="ready-item"><div class="ready-row"><span>正式预测</span>${badge("证据不足", "warning")}</div><p>需独立事件样本、时点质量及校准证据。</p></div><div class="ready-item"><div class="ready-row"><span>持仓风险 / 正式回测</span>${badge("等待客户数据", "neutral")}</div><p>真实持仓、风险参数与交易证据分别接入。</p></div></div><div class="ready-next">下一步：核对缺口与数据责任<a href="#connection" class="text-button">查看数据接入 →</a></div></aside></div><section class="brief"><span class="brief-label">研究提示</span><p>先确认数据口径，再解读变化。收益率上行不等于债券价值上涨，单一 AAA 曲线也不代表全部信用债。</p><button class="text-button" data-action="brief">展开解读与证据 →</button></section>`;
}
function chart() {
  const a = ASSETS[state.asset];
  if (isMissing(state.asset, state.term))
    return `<div class="empty-chart"><span class="empty-symbol">⌁</span><strong>${state.scenario === "error" ? "图表暂不可读取" : "尚无可展示的合格序列"}</strong><p>${state.scenario === "error" ? "请检查来源服务与网络。错误恢复前不把旧值标为新数据。" : "数据不足时保留当前资产和标的，不回退其他资产，也不以 0 填补。"}</p><button class="btn" data-action="${state.scenario === "error" ? "retry" : "connection"}">${state.scenario === "error" ? "重试示意" : "查看数据要求"}</button></div>`;
  const values =
    state.range === "1W"
      ? a.line.slice(-6)
      : state.range === "3M"
        ? [...a.line.slice().reverse(), ...a.line]
        : a.line;
  const points = values.map(
      (v, i) => `${54 + (i * 670) / (values.length - 1)},${v * 2.5 + 16}`,
    ),
    member = state.asset === "futures" && state.dataset === "members",
    endpointY = a.line.at(-1) * 2.5 + 16;
  const value = member
      ? 0.888
      : Number(a.values[Math.max(0, a.terms.indexOf(state.term))]),
    scale = member ? 0.0002 : state.asset === "credit" ? 0.06 : 0.001;
  const ticks = [32, 81, 130, 179].map(
    (y) =>
      `${(value + (endpointY - y) * scale).toFixed(state.asset === "credit" ? 1 : 3)}${member ? "" : a.unit}`,
  );
  const dates =
    state.range === "1W"
      ? ["12/05", "12/06", "12/09", "12/10", "12/11"]
      : state.range === "3M"
        ? ["09/11", "10/04", "10/27", "11/19", "12/11"]
        : ["11/11", "11/18", "11/26", "12/03", "12/11"];
  return `<div class="big-chart"><svg viewBox="0 0 760 245" preserveAspectRatio="none" role="img" aria-label="${a.name}${member ? "会员持仓多空比" : a.metric}示意图；${state.range}窗口；非实际历史数据"><defs><linearGradient id="chart-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#087f89" stop-opacity=".12"/><stop offset="1" stop-color="#087f89" stop-opacity="0"/></linearGradient></defs>${ticks.map((t, i) => `<line x1="54" y1="${32 + i * 49}" x2="724" y2="${32 + i * 49}" stroke="#e7edf2" stroke-dasharray="3 4"/><text x="0" y="${36 + i * 49}" font-size="12" fill="#7f8fa1">${t}</text>`).join("")}<path d="M54 204 L${points.join(" L")} L724 204Z" fill="url(#chart-fill)"/><polyline points="${points.join(" ")}" fill="none" stroke="#087f89" stroke-width="2" vector-effect="non-scaling-stroke"/>${dates.map((d, i) => `<text x="${54 + i * 167}" y="232" font-size="12" fill="#7f8fa1">${d}</text>`).join("")}<circle cx="724" cy="${endpointY}" r="4" fill="#087f89" stroke="#fff" stroke-width="2"/></svg></div>`;
}
function tabContent() {
  if (isMissing(state.asset, state.term))
    return `<div class="read-only-message"><strong>保留当前研究上下文</strong>当前${ASSETS[state.asset].name}的${state.term}数据未齐备。补齐合格数据后再查看关联结果，不生成替代结论。</div>`;
  if (state.tab === "events")
    return '<div class="event-row"><span class="event-date">12/11<br>10:30</span><div><p class="event-title">宏观信息与当前期限的传导关系</p><p class="event-meta">示意事件 · 有原文证据 · 尚未授予预测资格</p></div><span class="badge neutral">研究参考</span></div><div class="event-row"><span class="event-date">12/10<br>16:20</span><div><p class="event-title">供给与流动性信息的相关性观察</p><p class="event-meta">示意事件 · 待独立复核</p></div><button class="text-button" data-action="event">查看证据 →</button></div>';
  if (state.tab === "factors")
    return '<div class="read-only-message"><strong>审核与有效性分开呈现</strong>因子审核通过，不等于已经通过历史有效性或正式预测资格。完整列表进入因子专题。<p><button class="text-button" data-action="topic">查看专题结构 →</button></p></div>';
  return '<div class="read-only-message"><strong>当前证据不足，不能生成正式预测</strong>合格样本、历史可获得时间与独立校准仍需核验。拒绝预测不等于市场中性；不以默认概率或虚构幅度填充结果。<p><button class="text-button" data-action="qualification">查看资格与缺口 →</button></p></div>';
}
function assetPage() {
  const a = ASSETS[state.asset],
    member = state.asset === "futures" && state.dataset === "members",
    value = member
      ? "0.888"
      : a.values[Math.max(0, a.terms.indexOf(state.term))],
    missing = isMissing(state.asset, state.term);
  return `${heading("ASSET RESEARCH", a.name, `${state.term} · ${member ? "会员持仓结构" : a.metric} · 观测口径独立`, '<a class="btn" href="#overview">← 返回总览</a><button class="btn" data-action="source">来源与口径</button>')}<div class="asset-selector" role="group" aria-label="四资产切换">${Object.entries(
    ASSETS,
  )
    .map(
      ([key, a]) =>
        `<button data-asset="${key}" class="${state.asset === key ? "active" : ""}" aria-pressed="${state.asset === key}">${a.name}</button>`,
    )
    .join(
      "",
    )}</div>${notice()}<div class="asset-layout"><div><section class="panel"><div class="control-row"><div class="segmented" role="group" aria-label="标的期限或品种">${a.terms.map((t) => `<button data-term="${t}" class="${state.term === t ? "active" : ""}" aria-pressed="${state.term === t}">${t}</button>`).join("")}</div>${state.asset === "futures" ? `<label class="select-control">数据集<select id="dataset" aria-label="期货数据集"><option value="price" ${!member ? "selected" : ""}>具体合约价格</option><option value="members" ${member ? "selected" : ""}>会员持仓结构</option></select></label>` : `<span class="badge neutral">日频 · 收益率${state.asset === "credit" ? "差" : ""}</span>`}</div><div class="chart-kpis"><div class="chart-value"><strong>${missing ? "—" : value}</strong><span class="unit">${member ? "倍" : a.unit}</span><span class="change ${a.direction}">${missing ? "—" : member ? "净持仓 −38,535 手" : a.delta}</span><p class="chart-description">${member ? "前20会员多头合计 ÷ 空头合计 · 不是价格走势" : state.asset === "futures" ? `${state.term}2703 · 每百元面值 · 未复权单合约` : "较上一有效观测变化 · 示例序列"}</p></div><div class="chart-label">观测截至 2026/12/11<br>独立来源 · 设计示意</div></div><div class="control-row"><span class="muted"><small>${member ? "会员持仓多空比" : a.metric}</small></span><div class="segmented" role="group" aria-label="图表周期">${["1W", "1M", "3M"].map((r) => `<button data-range="${r}" class="${state.range === r ? "active" : ""}" aria-pressed="${state.range === r}">${r}</button>`).join("")}</div></div>${chart()}<div class="chart-footer"><span>${member ? "不可用于价格收益或正式策略回测" : "图表数值仅用于布局评审，不构成真实序列"}</span><button class="text-button" data-action="advanced">高级图表工具 →</button></div></section><section class="panel"><div class="research-tabs" role="group" aria-label="关联研究内容">${[
    ["events", "相关事件"],
    ["factors", "因子证据"],
    ["forecast", "预测资格"],
  ]
    .map(
      ([key, text]) =>
        `<button data-tab="${key}" class="${state.tab === key ? "active" : ""}" aria-pressed="${state.tab === key}">${text}</button>`,
    )
    .join(
      "",
    )}</div><div id="research-tab-content">${tabContent()}</div></section></div><aside class="panel context-panel"><div class="panel-head"><h2>当前标的摘要</h2></div><div class="panel-content"><div class="context-number"><span>资产</span><b>${a.name}</b></div><div class="context-number"><span>标的</span><b>${state.term}${state.asset === "futures" ? "2703" : ""}</b></div><div class="context-number"><span>数据状态</span>${missing ? badge("未齐备", "warning") : badge("可研究")}</div><div class="context-number"><span>正式预测</span>${badge("证据不足", "warning")}</div><div class="context-note"><strong>研究边界</strong>${state.asset === "credit" ? "仅覆盖 AAA 中短票基准曲线，不推断单券或全部信用债。" : member ? "会员排名结构不等于客户持仓、价格或全市场持仓。" : "行情可查看不等于预测或交易资格通过。正式结果需要独立证据。"}</div><div class="context-note"><strong>相关专题</strong><button class="text-button" data-action="portfolio">组合与风险 →</button><br><button class="text-button" data-action="backtest">事件研究 →</button></div></div><details><summary>查看来源、版本与时间</summary><p>客户数据来源（示意）<br>版本：M01-design-fixture-v1<br>观测日：2026/12/11<br>获取时间：仅示意，不提供真实回测可获得时间。</p></details></aside></div>`;
}
function connectionPage() {
  const admin = state.role === "admin",
    count =
      state.scenario === "normal" ? 4 : state.scenario === "missing" ? 3 : 0;
  const meta = {
    normal: [
      "接口读取与映射通过（示意）",
      "16 / 16 标的具备示意观测；这不代表研究或交易资格通过。",
      "已配置",
      "",
    ],
    unconfigured: [
      "客户接口尚未配置",
      "先准备端点、认证引用和字段映射，再执行有界预检。",
      "未配置",
      "neutral",
    ],
    missing: [
      "连接可用，覆盖尚未齐备",
      "12 / 16 标的具备示意观测；美债10Y等缺口需要客户补齐。",
      "部分覆盖",
      "warning",
    ],
    error: [
      "本次连接检查超时",
      "示意错误：未能在约定时间内读取客户数据；未接纳该批次。",
      "检查失败",
      "error",
    ],
  }[state.scenario];
  const coverage = `<section class="panel coverage-panel"><div class="panel-head"><div><h2>首批标的覆盖</h2><p class="panel-subtitle">4 类资产 / 16 标的 · 覆盖与研究资格分别检查</p></div><button class="text-button" data-action="coverage">缺口明细 →</button></div><div class="availability-grid">${Object.values(
    ASSETS,
  )
    .map(
      (a) =>
        `<div>${a.name}<strong class="${count < 4 ? "warning" : ""}">${count} / 4</strong></div>`,
    )
    .join(
      "",
    )}</div>${state.scenario === "missing" ? '<p class="issue-row">示意缺口：UST_10Y 等4个标的缺少合格观测；具体清单见缺口明细。</p>' : state.scenario === "error" ? '<p class="issue-row">本次读取失败，覆盖尚未验证；0 / 4 表示本次未确认，不代表源系统没有数据。</p>' : ""}<div class="panel-actions"><span>缺数据不等于 0；单条探测不代表完整覆盖。</span><button class="text-button" data-action="qualification">研究资格说明 →</button></div></section>`;
  return `${heading("CUSTOMER DATA", "客户数据接入", admin ? "管理员维护接入约定；研究用户只查看数据状态与缺口。" : "只读查看来源状态；端点与凭据由管理员维护。", `<button class="btn" data-action="requirements">接入要求</button>${admin ? '<button class="btn" data-action="template">查看配置模板</button>' : ""}`)}<div class="connection-summary"><span class="connection-icon">⇄</span><div><h2>${meta[0]} ${badge(meta[2], meta[3])}</h2><p>${meta[1]}</p></div><div class="summary-actions">${admin ? `<button class="btn btn-primary" data-action="preview-check">${state.scenario === "error" ? "重试本地示意" : "演示本地预检"}</button>` : badge("研究员 · 只读", "neutral")}</div></div><div class="connection-layout"><div>${admin ? `<ol class="steps" aria-label="接入步骤"><li class="${state.scenario === "unconfigured" ? "current" : ""}">准备配置</li><li>核对字段</li><li class="${state.scenario !== "unconfigured" ? "current" : ""}">检查覆盖</li><li>确认使用范围</li></ol>` : ""}${coverage}<section class="panel configuration-panel"><div class="panel-head"><h2>${admin ? "接入配置摘要" : "当前数据来源"}</h2><span class="badge neutral">客户 HTTP · 可选</span></div>${admin ? `<div class="form-grid"><div class="field wide"><label for="endpoint">接口端点</label><input id="endpoint" value="${state.scenario === "unconfigured" ? "" : "https://market.customer.example/observations"}" placeholder="由管理员在部署端配置 HTTPS 端点" readonly><small>此处只展示配置摘要；M01 不编辑、保存或连接真实端点。</small></div><div class="field"><label for="auth-mode">认证方式</label><select id="auth-mode" aria-label="示意认证方式"><option>Bearer Token</option><option>API Key</option><option>Basic</option></select></div><div class="field"><label for="credential-ref">凭据引用</label><input id="credential-ref" value="${state.scenario === "unconfigured" ? "待管理员注入" : "服务端环境变量 · 已隐藏"}" readonly></div></div><div class="config-label"><h3>字段映射示意</h3><span class="muted"><small>本地展示，不修改规范契约</small></span></div><div class="table-wrap"><table class="data-table mini-table"><thead><tr><th>平台字段</th><th>客户字段示例</th><th>检查</th></tr></thead><tbody><tr><td>标的编码</td><td class="map-token">instrument_code</td><td>${badge("需明确映射", "neutral")}</td></tr><tr><td>观测值 / 单位</td><td class="map-token">value / unit</td><td>${badge("禁止猜测单位", "neutral")}</td></tr><tr><td>观测时间 / 可获得时间</td><td class="map-token">observed_at / available_at</td><td>${badge("需时间证据", "neutral")}</td></tr></tbody></table></div>` : `<div class="read-only-message"><strong>${state.scenario === "unconfigured" ? "等待客户接口配置" : "客户 HTTP 数据来源（示意）"}</strong>你可以查看覆盖范围、来源与研究资格。端点、凭据及修改配置入口不向普通研究用户展示。</div>`}<details><summary>数据版本与时间约定</summary><p>保留来源、来源版本、观测时间、可获得时间、获取时间和质量状态。只读连接测试不写入行情，也不自动切换主页面来源。样板尚未实现真实连接、配置存储和历史分页。</p></details></section></div><aside class="panel connection-side"><div class="panel-head"><h2>接入边界</h2></div><div class="panel-content"><div class="rule"><h3>凭据留在服务端</h3><p>只展示环境变量引用。浏览器不收集密钥、密码或认证令牌。</p></div><div class="rule"><h3>默认不启用调度</h3><p>固定验收快照可以验证功能；每日更新由客户系统和部署方案决定。</p></div><div class="rule"><h3>连接成功 ≠ 正式可用</h3><p>历史时点、样本与真实参数满足要求后，再分别开放预测、风险和回测。</p></div></div><details><summary>谁需要准备什么？</summary><p>客户数据负责人：端点、字段、授权和时点证据。<br>管理员：部署配置、认证注入和连接预检。<br>研究员：核对口径、覆盖及能力限制。</p></details></aside></div>`;
}
function showDialog(title, content) {
  document.getElementById("dialog-title").textContent = title;
  document.getElementById("dialog-content").innerHTML = content;
  if (!dialog.open) dialog.showModal();
}
function toast(message) {
  clearTimeout(toastTimer);
  const el = document.getElementById("toast");
  el.textContent = message;
  el.classList.add("visible");
  toastTimer = setTimeout(() => el.classList.remove("visible"), 5000);
}
function action(name) {
  if (name === "connection") {
    state.page = "connection";
    syncHash();
    render();
    window.scrollTo({ top: 0 });
    return;
  }
  if (name === "retry") {
    state.scenario = "normal";
    syncHash();
    render();
    toast("仅切换为正常示意状态，没有发起真实请求。");
    return;
  }
  if (name === "template") {
    showDialog(
      "配置模板预览 · 仅设计示意",
      '<p>这里只展示字段与凭据引用方式，不生成或保存生产配置。真实可导入模板沿用当前适配器契约，在 M03 核验。</p><pre id="config-example"></pre>',
    );
    document.getElementById("config-example").textContent = JSON.stringify(
      {
        purpose: "M01_design_example_only",
        endpoint: "https://market.customer.example/observations",
        authentication: {
          mode: "bearer",
          credential_reference: "server_environment_only",
        },
        note: "设计讨论用字段示意，不是可直接导入的生产配置；实际契约以M03和现有适配器为准。",
      },
      null,
      2,
    );
    return;
  }
  if (name === "preview-check") {
    showDialog(
      "本地预检示意",
      `<p>此按钮只演示预检反馈，不访问客户端点、不保存配置。</p><p>${{ normal: "示意结果：字段与16个标的覆盖通过。预测、风险和回测资格仍需分别核验。", unconfigured: "未配置：需管理员准备端点、认证引用和字段映射，不能开始真实连接测试。", missing: "示意结果：连接可用，但只有12/16标的覆盖；未齐备的标的保持缺数据状态。", error: "示意失败：客户端点超时。应核对网络、证书与服务状态；不回显上游响应或凭据。" }[state.scenario]}</p>`,
    );
    return;
  }
  const content = {
    source: [
      "数据来源与口径",
      "<dl><dt>样板来源</dt><dd>本地手工设计示意，未连接真实服务</dd><dt>示意观测日</dt><dd>2026/12/11；不声称为该日真实行情</dd><dt>版本</dt><dd>M01-design-fixture-v1</dd><dt>信用口径</dt><dd>AAA 中短票基准曲线；不是全部信用债</dd><dt>期货口径</dt><dd>具体合约价格与会员持仓分开，不替代彼此</dd><dt>历史资格</dt><dd>本样板没有真实available_at，不用于训练或回测</dd></dl>",
    ],
    coverage: [
      "标的覆盖与缺口",
      "<p>正常示意：四类资产共16标的覆盖。缺数据示意：国债30Y来源缺行、AAA中短票3Y缺基准、期货TL缺合约版本、美债10Y缺观测。</p><p>这些是设计场景，非真实客户缺口。本轮不调整已有门控。</p>",
    ],
    qualification: [
      "可查看、可研究与正式资格",
      "<p>行情和证据可查看，只表示存在可追溯输入。因子审核、历史有效性、正式预测、持仓风险和交易回测是不同门槛。</p><p>数据不足保持真实拒绝与明确下一步，不提供默认概率或虚构准确率。</p>",
    ],
    brief: [
      "研究解读与证据 · 默认按需展开",
      "<p>本区域在用户主动展开后展示较长解读与逐条证据，不抢占总览首屏。</p><p>不能把不同日期拼接的点位描述为同日曲线；模型说明、版本与来源置于详情。</p>",
    ],
    advanced: [
      "高级图表工具 · 次级入口",
      "<p>指标、对比、区间分析及宏观副图集中在此入口，不在首屏并排堆叠。</p><p>M01只讨论入口与层级，实际图表交互复用在M05实现。</p>",
    ],
    event: [
      "事件证据 · 设计示意",
      "<p>此事件不对应真实新闻，不提供虚构原文。新闻详情中的分析结论、AI推导过程、因子传导明细继续冻结。</p>",
    ],
    topic: [
      "因子与预测 · 专题结构",
      "<p>保留当前资产、标的、周期与版本，进入完整因子和预测专题；本轮未制作完整专题，M07处理。</p>",
    ],
    portfolio: [
      "组合与风险 · 专题结构",
      "<p>真实持仓、研究组合与风险参数必须区分。复用现有持仓导入，M08补齐实际缺口，不建设通用持仓管理或工作流。</p>",
    ],
    backtest: [
      "事件研究与策略回测分开",
      "<p>/backtest主要是因子事件研究，不能把方向命中率称为正式策略回测。P7证据宿主在M09确认，通用策略生成工作流不在范围。</p>",
    ],
    requirements: [
      "客户接入要求",
      "<p>首批16个标的：国债2Y/5Y/10Y/30Y；AAA中短票1Y/3Y/5Y/10Y；期货TS/TF/T/TL；美债2Y/5Y/10Y/30Y。</p><p>提供字段、单位、时间、授权与版本证据；本样板不要求每日采集，不收集真实凭据。</p>",
    ],
  };
  if (content[name]) showDialog(...content[name]);
}
function syncHash() {
  const p = new URLSearchParams({ state: state.scenario, role: state.role });
  if (state.page === "asset") {
    p.set("asset", state.asset);
    p.set("term", state.term);
    p.set("range", state.range);
    p.set("dataset", state.dataset);
    p.set("tab", state.tab);
  }
  history.replaceState(null, "", `#${state.page}?${p}`);
}
function readHash() {
  const [page, q] = location.hash.slice(1).split("?"),
    p = new URLSearchParams(q);
  if (Object.hasOwn(pageNames, page)) state.page = page;
  if (["normal", "unconfigured", "missing", "error"].includes(p.get("state")))
    state.scenario = p.get("state");
  if (["admin", "researcher"].includes(p.get("role")))
    state.role = p.get("role");
  if (Object.hasOwn(ASSETS, p.get("asset"))) state.asset = p.get("asset");
  const a = ASSETS[state.asset];
  state.term = a.terms.includes(p.get("term"))
    ? p.get("term")
    : a.terms.includes(state.term)
      ? state.term
      : state.asset === "futures"
        ? "T"
        : "10Y";
  if (["1W", "1M", "3M"].includes(p.get("range"))) state.range = p.get("range");
  if (["price", "members"].includes(p.get("dataset")))
    state.dataset = p.get("dataset");
  if (["events", "factors", "forecast"].includes(p.get("tab")))
    state.tab = p.get("tab");
}
function render() {
  main.innerHTML =
    state.page === "overview"
      ? overview()
      : state.page === "asset"
        ? assetPage()
        : connectionPage();
  document.title = `M01 · ${pageNames[state.page]} · 多资产界面样板`;
  document.getElementById("breadcrumb-current").textContent =
    pageNames[state.page];
  document.getElementById("scenario").value = state.scenario;
  document.getElementById("role").value = state.role;
  document.getElementById("account-label").innerHTML =
    `${state.role === "admin" ? "管理员" : "研究员"}<small>本地设计评审</small>`;
  document.querySelectorAll("[data-page]").forEach((a) => {
    a.classList.toggle("active", a.dataset.page === state.page);
    if (a.dataset.page === state.page) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}
document.addEventListener("click", (event) => {
  const act = event.target.closest("[data-action]");
  if (act) {
    action(act.dataset.action);
    return;
  }
  const asset = event.target.closest("[data-asset]");
  if (asset) {
    state.asset = asset.dataset.asset;
    const a = ASSETS[state.asset];
    state.term = a.terms.includes(state.term)
      ? state.term
      : state.asset === "futures"
        ? "T"
        : "10Y";
    state.dataset = "price";
    syncHash();
    render();
    return;
  }
  for (const key of ["term", "range", "tab"]) {
    const button = event.target.closest(`[data-${key}]`);
    if (button) {
      state[key] = button.dataset[key];
      syncHash();
      render();
      return;
    }
  }
});
document.getElementById("scenario").addEventListener("change", (event) => {
  state.scenario = event.target.value;
  syncHash();
  render();
});
document.getElementById("role").addEventListener("change", (event) => {
  state.role = event.target.value;
  syncHash();
  render();
});
document.addEventListener("change", (event) => {
  if (event.target.id === "dataset") {
    state.dataset = event.target.value;
    syncHash();
    render();
  }
});
document
  .getElementById("close-dialog")
  .addEventListener("click", () => dialog.close());
window.addEventListener("hashchange", () => {
  readHash();
  render();
  window.scrollTo({ top: 0 });
});
readHash();
render();
