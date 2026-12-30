# 前端联调说明

本轮不修改frontend目录；以下为前端同事的实施交接。接口材料通过后，页面仍按独立验收表验证。

## 1. 接入环境和已有代码

本包API_PREFIX为 `/sapi`。项目现有前端API_PREFIX同样固定为/sapi，Vite的/sapi代理指向127.0.0.1:8000，开发前端端口为5173。后端前缀若由环境改动，前端前缀与代理必须一起核对，不直接假定都可动态读取。

使用已确认的开发/联调环境，先记录后端实际commit、前缀和schema差异。本轮没有启动应用或部署；导出步骤不运行应用原有数据库初始化钩子。不要把本包导出成功当作已部署确认。

现有代码参考：

- `frontend/src/api/client.ts`：统一request、authHeaders、ApiError和认证失效事件。
- `frontend/src/api/researchMarket.ts`：当前是旧market/overview/performance DTO，不能直接断言为新的DailyChartReply。
- `frontend/src/features/market/utils/researchContext.ts`：既有资产简称、标的、周期、截止点、版本与返回上下文。

request已解包一次 `{data:...}`。新API函数的类型应是解包后的对象，不要再取result.data。POST通过既有客户端发送application/json并沿用认证头；业务版本字段不能替代登录身份或权限。

## 2. 最小页面读取路径

| 用户任务 | 接口 | 前端消费范围 |
| --- | --- | --- |
| 选择资产/标的 | GET /research/instruments | 中文名称、规范ID、数据集、单位；静态目录不表示行情可用 |
| 旧链接期限/品种兼容 | GET /research/instruments/resolve | 显式source_mode，解析规范身份；错误时不回退国债10Y |
| 覆盖及准备提示 | GET /research/market-data/coverage | 中文status、missing_conditions、next_steps；合约选项不等于完整价格 |
| 单资产首屏 | GET /research/{asset_scope}/panel-summary | market白名单与capabilities中文提示；技术元数据不进入用户首屏 |
| 主图 | GET /research/{asset_scope}/chart | 仅顶层points/bars绘图；history是原始候选证据，不能直接画成K线 |
| 原文/因子详情 | 原research-events/research-factors读取入口 | 保留来源上下文；本包仅有缺失/空样例，不冒充审核完成 |
| 深度研究 | B05显式来源接口 | 同一资产、标的、指标、截止点及版本，最终仍由各业务门控判断 |

资产/标的变更时统一构造请求上下文，再并行读取摘要与图表。缓存key至少包含asset、instrument、source_mode、dataset_kind、metric、contract、start/end、as_of、source_version；异步切换时取消旧请求或抑制过期响应，不能把另一资产数据留在新标题下。

现有ResearchContext尚未声明source_mode/dataset_kind/contract。前端实施时须显式补齐或做受控适配，不能仅由version推测来源。本轮未修改其类型或URL行为。刷新、前进后退和专题返回都要保存完整选择项，继续沿用安全return_to规则。

## 3. 主图及字段语义

- 收益率水平为%，变化为基点；信用利差为基点；期货价格为元/百元面值；会员比为倍，数量为手。不能按统一绝对变化排行榜混排。
- curve_yield/credit_spread与期货价格分开。CREDIT_CURVE_ALL与AAA_MTN不能互换；FUT_T品种不代表具体T2703价格，也不等于连续研究序列。
- 期货必须明确contract；未选合约时按覆盖摘要提示选择，不猜测主力。
- interval仅1D。图表limit按合格日/柱计，客户上游最多200条原始观测，不能理解成200根完整K线。
- points用于单指标图；bars用于完整OHLC。同日四价缺失、版本/合约冲突时按issues留出缺口，不补0、前值、收盘价或另一版本。不要把单指标close折线改成四价相同的K线。
- latest_value===null代表缺值；0是真实数值。摘要change_value是相邻两个有效观测之差，不保证相邻交易日。
- 日期精度观测保留来源日期；datetime按市场时区归日。前端不要再次用浏览器本地时区改变后端day。
- 固定快照和本次样本覆盖必须保留文字说明。历史未覆盖不等于全部历史不存在；旧数据/部分结果不冒充实时或完整。

## 4. 状态及异常处理

先处理HTTP，再检查业务状态。200仍可能为timeout、insufficient_data、部分可用、尚未开放或formal_status=blocked；不得仅根据response.ok启用研究按钮。

用户首屏优先消费B04中文status/missing_conditions/next_steps。B03机器码、来源版本、候选哈希、raw history、参数凭证和异常信息不直接展示。capabilities“待核验”不是执行许可，用户动作仍走原专题的最终门控。

现有client.ts的ErrorPayload.detail类型仅为string；原接口实际422可能返回数组。前端实施时要将数组型参数错误归一化为可读中文，不能直接展示对象或序列化input/loc/type诊断。本轮未改客户端。B04错误为固定中文字符串，具体差异见错误矩阵。

认证规则按当前代码：AUTH_ENABLED启用时匿名GET仍可只读访问；匿名POST返回401；持有效身份但账号停用返回403；普通研究员不能调用管理员连接测试。旧请求无token的GET成功不能证明用户已登录，也不能据此放行POST。沿用ApiError.status和认证失效事件；普通数据权限403与账号停用403应区分。

## 5. B05版本链

1. 构造ResearchSourceRequest，source_mode显式指定，as_of固定并含时区。
2. POST /research/source-research/data-preview，取得source_binding.data_version。准备状态不等于业务资格。
3. 后续source.expected_data_version使用同一返回值；事件/因子/P5还须满足原服务端凭证及测试库约束。不能由前端设置approved/verified或上传marks代替核验。
4. 组合market_sources按服务端持仓ID逐一绑定；服务端会先核对所有权及版本。风险参数缺失保持null，不补默认风险值。
5. 回测market_source与evidence.data_snapshot_version使用同一版本，具体工具、合约和时间范围均不能替换成研究别名。
6. 收到409立即停止旧版本链，清理对应版本的派生缓存并重新核验，保留用户选择项；不得自动把新版本塞进旧审核或旧结果。

客户重新读取会改变获取时间，且现有客户协议的完整覆盖未知；缺乏冻结/PIT证据时必须受阻。使用同一冻结快照或服务端同一数据对象复用才能保持研究输入一致，不能伪造retrieved_at以求版本一致。P5未发布P4凭证、风险参数未核验、正式回测证据不足等限制继续存在。

## 6. 使用mock包

每例是元数据包装，不是可直接整包返回的API结果：

```text
case.id / case.synthetic / case.setup      场景标识，非API字段
case.request.method/path/query/json        重放请求的定位信息
case.response.status/body                  要交给HTTP mock的状态及完整JSON响应
case.source_reads                          离线验证信息，非用户字段
```

MSW等前端mock层应返回case.response.body及对应status。不要再嵌套data，也不要先剥掉body.data——现有request负责唯一解包。身份提示setup.identity不是真实token；导出工具的模拟身份只在离线上下文有效，包中不提供生产凭据。

优先场景：panel-normal、panel-zero、panel-not_configured、panel-timeout、coverage-disabled、futures-normal、futures-incomplete、futures-gap、futures-mixed_version、source-409、risk-source、backtest-source、auth-401/admin-403。全部67例见JSON，按id显式切换，避免同一路径多场景靠数组顺序随机命中。

## 7. 真实环境联调记录

前端完成接口接入后另记录：实际后端基线/部署版本、前端commit、浏览器/视口、账号角色、数据来源/截止点、请求路径及脱敏响应、所选合约与返回上下文。真实事件/因子/P5准入、组合权限隔离和客户协议需对应环境证据，不能用mock成功替代。

页面完成后转入UI_ACCEPTANCE；本轮不签字、不补截图、不把旧M01样板截图复用成B06页面结果。


## 错误与状态恢复动作


完整逐例记录见 [error-matrix.json](error-matrix.json)，响应原文及请求见 [mock-cases.json](mock-cases.json)。本表是联调恢复动作，不是额外放行规则。

| 层级/情况 | 实际形态 | 前端处理 | 代表case id |
| --- | --- | --- | --- |
| 正常图表 | 200 + data.state=available或partial | 只画合格points/bars，保留日期和覆盖说明 | gov-chart、futures-normal |
| 四价缺失 | 200 + insufficient_data，bars为空 | 显示无完整价格；不补造K线 | futures-incomplete |
| 部分日期缺四价 | 200 + partial，仅有合格柱 | 表达缺口，不把剩余柱当完整历史 | futures-gap |
| 四价版本冲突 | 200 + insufficient_data | 核对来源与批次，不拼接不同版本 | futures-mixed_version |
| 原统一读取超时 | 200 + data.state=timeout | 来源不可用，不回退其他来源 | customer-timeout |
| 快照不存在 | 200 + data.state=not_found | 核对固定快照选择，不用默认快照替代 | snapshot-missing |
| 用户摘要未配置 | 200 + market.status=尚未接入 | 显示missing_conditions及联系管理员建议 | panel-not_configured |
| 用户摘要来源权限失败 | 200 + market.status=暂无访问权限 | 数据源权限提示，不当作应用账号401 | panel-unauthorized |
| 字段或质量不合格 | 200 + 数据待补齐/数据待核对 | 显示中文条件，不透出原始诊断 | panel-missing_fields、panel-invalid_data |
| 客户覆盖未知 | 200 + 部分可用 | 不能显示“完整历史覆盖”或“200根K线” | panel-customer-partial |
| 资产运行关闭 | 摘要200 + 功能暂不可用 | 隐藏/禁用不可执行操作，不读其他资产 | panel-disabled |
| 全局运行关闭 | coverage为503 + 中文detail | 功能不可用，保留用户选择并允许稍后重试 | coverage-disabled |
| 版本变化 | 409 + 中文detail | 停止旧研究链，重新核验版本，不自动替换旧凭证 | source-409 |
| B05来源失败 | 503 + 中文detail | 不产生可用新版本，不自动切源或继续链路 | source-unavailable |
| 审核/发布凭证不足 | 422 + 固定中文detail | 保持受阻；mock只注入缺凭证，不证明库已联调 | gate-event-study、gate-factor-study、gate-forecast-admission |
| 风险参数缺失 | 200 + 风险value=null，formal_eligible=false | 无法计算，缺值不显示0或风险已通过 | risk-source |
| 无已保存风险结果 | 404 + detail | 不执行场景损益，不拿另一个组合结果替代 | scenario-missing-risk |
| 正式回测未获准 | 200 + formal_status=blocked/formal_result=false | 不把技术响应或零交易当作正式成功 | backtest-source、strategy-preflight |
| 未登录POST | 401 + detail字符串 | 走现有登录/失效流程；匿名GET不是登录证明 | auth-401 |
| 账号停用 | 403 + detail字符串 | 清理失效身份并提示重新登录 | auth-403 |
| 普通用户调用管理探测 | 403 + detail字符串 | 管理员操作限制，不能自动换身份重试 | admin-403 |
| 非所有者组合 | 404 + detail字符串 | 不泄漏组合存在性，不读取行情或保存结果 | risk-nonowner |
| 规范目标不存在 | 404；B04为固定中文字符串 | 保留筛选，不默认回退10Y | invalid-selector、panel-404 |
| 参数不合法 | 422；B04为detail字符串，旧图表为detail数组 | 归一化为中文；不显示input/loc/type对象 | panel-422、chart-422 |

## OpenAPI与运行响应的已知差异

manifest.response_schema_gaps列出27个未完整声明200响应模型的操作。error-matrix中的status_declared_in_openapi和schema_caveat逐例说明错误是否在schema中声明，以及detail的实际形态。

例如source-409及认证401/403未必出现在该操作的自动OpenAPI responses里；新增source-research的实际422.detail为字符串，但自动默认HTTPValidationError模型仍可能声明数组。B04则显式声明PublicError。导出器保留真实声明并标记差异，没有偷偷补写一套不同的服务端契约。

客户端必须同时接受固定中文detail和旧数组型detail；未知错误使用简短中文兜底，不直接展示服务器对象。HTTP 200的数据可用性和正式资格需各自判断，不能合并成一个“成功”状态。
