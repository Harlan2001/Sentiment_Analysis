# T05：四资产固定快照与客户数据接口

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../README.md)。


本次交付平台、接口、字段映射、认证配置和一次性功能验收。未安装 Cron，未启用每日行情维护，未执行 T06，真实 LLM 请求、Token、费用均为 0。

## 固定验收数据

统一观测锚定日：**2026-12-11**。两环境共用的 `validation_cutoff_at` 为 **2026-12-15T01:53:38.751249Z**，即北京时间 **2026-12-15 09:53:38.751249**。这是本次获取资料并冻结验证快照的时间，不是行情的交易日或实际发布时刻。

| 资产 | 首批标的 | 每环境观测数 | 选用来源 |
| --- | --- | ---: | --- |
| 中国国债曲线 | 2Y / 5Y / 10Y / 30Y | 4 | 各环境自己的公司 `yield_data`，选 12-11 数据 |
| AAA 中短票基准曲线 | 1Y / 3Y / 5Y / 10Y | 4 | 中债官方、明确标识 AAA 的同日中短期票据曲线 |
| 国债期货价格行情 | TS2703 / TF2703 / T2703 / TL2703 | 28 | 中金所同日完整日统计，各合约保存 OHLC、结算、成交量、持仓量 |
| 美国国债曲线 | 2Y / 5Y / 10Y / 30Y | 4 | 大前台使用财政部官方同日数据；SaaS 优先复用与官方值一致的公司 2Y/10Y/30Y，5Y 使用官方数据 |

每环境为 40 条真实观测、16 个标的，期货按该日四品种各自持仓量最大的明确合约选样。合约月份、结算价及未复权的单合约口径均保留，不声称具有连续合约或换月规则。

来源与核验链接：[中债官方关键期限查询](https://yield.chinabond.com.cn/cbweb-pbc-web/pbc/queryGjqxInfo?workTime=2026-12-11&locale=zh_CN)、[财政部官方 2026 CSV](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/2026/all?type=daily_treasury_yield_curve&field_tdr_date_value=2026&_format=csv)、[中金所 2026-12-11 日统计 XML](http://www.cffex.com.cn/sj/hqsj/rtj/202612/11/index.xml)。期货四个主力收盘价另与[新华财经当日债市日报](https://www.cnfin.com/yw-lb/detail/20261211/4507904_1.html)核对。公开源只用于这次测试快照及交叉核验，没有被配置为持续的客户生产数据服务。

公司优先核对结果：大前台 CGB/中短票最新到 12-14、美债到 12-03；SaaS CGB/美债到 12-14、中短票到 12-11。两库均没有美债 5Y，均只有期货会员排名表、没有价格表。已有信用表缺少明确评级字段，未将其直接重新标记为 AAA；样本中的 AAA 由官方曲线名称和类型提供证据。

交叉核验发现精度限制：公司 CGB 与官方曲线的数值精度不同，呈两位小数舍入特征，采集精度约定尚未确认；未把公开值覆盖或补写到公司原值。具体数值和逐行核验结果保留在本地验收资料，不随公开 PR 发布。CGB 2Y 不在此次公开关键期限表中，未声称独立核验。期货四合约收盘价与独立当日报道一致。

## 时间、版本与质量

所有持久化观测均包含 `observed_at`、`available_at`、`source`、`source_version`、`retrieved_at`、`quality_status`，并随快照保存 `validation_cutoff_at`。

- 日频源只有交易日期，使用带资产时区的日期标签，并标记 `observed_at_precision=date`。`00:00:00` 是日期编码，不是推断的盘中成交时刻；页面按日频日期展示。
- 旧公司表和本次公开下载没有足够证据确定每个历史版本的实际可获得时刻。采用本次获取时间作为保守的 `available_at`，标记 `available_at_basis=first_seen_at_retrieval`、`quality_status=validation_only`。
- 不将获取时间伪装成 12-11 当天的历史发布时间，不据此授予正式历史训练、回测或准确率资格。
- `source_version` 使用获取文件或所选公司原始行的 SHA-256；`row_reference` 保留自然键或源行 ID。客户端接口可提供自己的版本号，缺版本时使用响应内容哈希。
- 时间必须包含时区且顺序有效；数值须有限，缺值显式为 null 并有缺失质量状态；验证资产、标的、指标、单位、评级、曲线类型、合约、重复观测及 OHLC 高低价关系。

信用样本只表示 **AAA 中短期票据基准曲线**，不代表全部信用债、所有评级、行业、主体或单券。期货 `member_positions/member_long_short_ratio` 与 `futures_price/close` 是不同数据集，不能互相映射。收益率用百分数（如 4.73 代表 4.73%）；期货价格为每百元面值报价，成交量/持仓量为手数。不用收益率代替债券成交价，不用会员持仓代替价格。

本次只有一个观测日，T+1/T+5/T+20 和正式预测/策略资格仍需后续数据与规则；窗口不足应返回 `insufficient_data`。没有每日更新或全量历史不构成本次平台功能失败。

## 客户接口契约

代码入口：`backend/market_data/contracts.py`、`adapters.py`；HTTP 路由：`backend/routers/market_data.py`。上游通过 HTTPS GET 提供 JSON，默认格式：

```json
{"records": [{"asset_scope": "...", "instrument_id": "...", "metric": "...", "dataset_kind": "...", "value": null, "unit": "...", "observed_at": "...", "available_at": "...", "available_at_basis": "...", "quality_status": "..."}]}
```

此段只展示字段结构，省略号不是可导入行情。完整机器契约由 `GET /sapi/research/market-data/contract` 返回，包含四资产矩阵及 Observation JSON Schema。

请求查询参数：`validation_cutoff_at`、`limit`，可选 `asset_scope`。每次最多 200 条；无自动重试、翻页、调度或持久化。默认传输超时 10 秒（可配 1–30 秒），默认响应上限 1 MB（最大 2 MB），流式读取限制体积并检查总耗时，不跟随重定向，不使用环境代理，不关闭 TLS 验证。此超时是客户端传输及读取门控，不替代部署层的 DNS/反向代理超时。

支持 Bearer、API Key header、Basic 和显式免认证方式；凭据只能从服务端环境变量读取。JSON 配置只引用凭据变量名，浏览器不接触凭据。无 URL 内用户名/密码或查询令牌；认证错误、上游响应体及异常字符串不会原样返回。仅管理员可执行连接测试。

### 配置

复制 `config/customer_market.example.json` 至客户自己的忽略配置路径，设置：

```dotenv
CUSTOMER_MARKET_CONFIG_FILE=/customer-owned/config/market.json
CUSTOMER_MARKET_TOKEN=<在部署系统注入，不提交Git>
# Basic 认证还需要 CUSTOMER_MARKET_USERNAME
MARKET_VALIDATION_SNAPSHOT_KEY=t05-four-assets-20261215
```

`field_map` 是“规范字段 → 客户对象的点号路径”；`records_path` 指向记录列表；`asset_map`、`instrument_map` 明确做资产/标的编码映射。`static_fields` 可声明经授权确认的来源、单位、评级、曲线类型等常量，不能填造数值、时间或质量状态。原始记录中的字段优先于常量。单位、时间格式和合约必须满足契约，不隐式猜测单位或日期时区。

规范资产 ID 为 `cn_gov_bond`、`credit_bond`、`cn_treasury_futures`、`us_treasury`；标的为 `CN_GB_*`、`AAA_MTN_*`、`FUT_*`、`UST_*`。示例文件包含嵌套字段和客户编码的映射示范；可从契约接口检查具体枚举。

`retrieved_at` 由本次适配读取实际记录，客户原始 `available_at` 不会被改成早期观测时间。固定样本重新读取仍保持 `validation_only`。正式数据授权、修订语义及实际历史可获得时间须由客户接口提供并验收。

### 平台 API

所有响应使用 `{"data": ...}`。

| 方法与路径 | 用途 |
| --- | --- |
| GET `/sapi/research/market-data/contract` | 机器契约和 16 标的矩阵，无连接动作 |
| GET `/sapi/research/market-data/status` | 配置完整性，无外部请求；`connection_tested=false` 不冒充连通 |
| POST `/sapi/research/market-data/connection-test` | 管理员执行一次只读、最多一条记录的真实上游连接与字段/质量测试 |
| GET `/sapi/research/market-data/observations?mode=customer` | 按配置读取、映射和校验客户数据，不写库 |
| GET `/sapi/research/market-data/observations?mode=snapshot&limit=200` | 读取当前库中冻结的验收快照，不访问外部源 |

业务状态包括 `not_configured`、`configuration_error`、`available`、`partial`、`timeout`、`unauthorized`、`forbidden`、`missing_fields`、`invalid_data`、`connection_error`、`not_found`。有效读取但明确缺值返回 partial；字段/质量错误整批不接纳，不返回伪造默认值。上游 401/403 与平台管理员权限不足分别保留业务状态/HTTP 403。

`/info` 的四资产总览增加“客户数据接口与固定验收快照”面板。未配置时有明确配置提示；配置完整后可手工测试；固定快照显示截止时间、16 标的、具体合约、来源、质量及时间版本。页面不轮询客户端点。原历史市场卡片继续读取已有数据库历史；本次新增客户规范化读接口和固定验收面板，不将单日快照写成一套完整历史序列。

美债 5Y 已加入来源解析、市场期限配置、仓储映射及页面/比较/快捷选择。正式 P2/P5 研究目标资格由后续任务处理，没有因本次展示支持而自动开放训练或策略。

## 持久化与导入

本次不增加表或修改 schema。使用已有 `task_runs`，`task_name=market_validation_snapshot`、`task_type=fixed_snapshot`、`status=completed`。此为已完成的不可变快照证据，不是待调度的工作任务。载荷保存内容哈希，结果 JSON 保存完整规范化快照；同键相同内容重放，同键不同内容拒绝覆盖。

只写两个 `Sentiment_analysis_test`：大前台 `<BIGFRONTEND_MYSQL_HOST>:3306`；SaaS 远端 `<SAAS_MYSQL_REMOTE_HOST>:24336`（客户本地隧道为 `127.0.0.1:3307`）。逐环境执行并核验服务器 UUID，未跨环境整库复制。

| 环境 | 表数 | 新增持久化行 | 封装观测 | 原有样本 |
| --- | ---: | ---: | ---: | --- |
| 大前台测试库 | 94 | task_runs +1 | 40 | 原 265 行保留，总 266 行 |
| SaaS 测试库 | 94 | task_runs +1 | 40 | 原 238 行保留，总 239 行 |

真实样本文件与证据位于忽略目录 `.codex_tmp/t05_20261215/`，各环境独立的 `*_validation_snapshot.json`、`*_company.json`、`*_import_verification.json`。没有把完整公司表、认证文件或原始业务数据加入 Git。公开原始文件及哈希也留在本地证据目录。

长期可用的一次性导入工具是 `scripts/import_market_validation.py`。默认只校验文件、不连接数据库：

```powershell
uv run python scripts/import_market_validation.py --file .codex_tmp/t05_20261215/big_validation_snapshot.json
```

写入需显式提供 `--execute`、`--expected-host`、`--expected-port`、`--expected-database`、`--expected-server-uuid`，并要求进程 `MYSQL_DATABASE`、`MYSQL_TEST_DATABASE` 一致且都为 `_test`。接入 SaaS 隧道时预期主机/端口应对应所用连接地址；远端固定为 24336。程序再次查询实际库名与 UUID，仓储在任何 INSERT 前再次检查 `_test`。本轮没有使用重建 SQL、没有清表、没有写生产。

## 一次性功能验收与受阻项

验收证据包括后端单元/非慢速回归、两个 `_test` 集成与并发幂等、前端 typecheck/Vitest/build，以及真实测试库浏览器验证。浏览器测试显式禁用应用启动生命周期、AI 队列和调度，并令 MySQL 会话只读；测试服务器结束后关闭。

| 检查 | 结果 |
| --- | --- |
| 完整后端非慢速、非数据库回归 | 1093 passed，76 deselected |
| 新增客户数据契约/适配单元测试 | 44 passed，另有 UST 5Y 正向用例 |
| 两环境 `_test` 仓储集成/并发/不可覆盖 | 各 4 passed |
| 前端 Vitest | 370 passed |
| 前端 typecheck / build | 通过 |
| 浏览器固定快照、未配置、配置成功、超时、无权限、缺字段 | 5 场景通过（首场同时覆盖固定快照与未配置） |
| 增量覆盖率，当前工作区累计 Python 变更对 HEAD | 75.4%（706/936），原门槛 60%，严格导入检查通过 |
| 新增 `market_data` 契约/适配/路由及快照仓储增量覆盖 | 350/376，93.1% |
| Ruff / diff 空白检查 | 通过 |
| CLI 非法输入保护 | 拒绝非法来源凭据字段，不回显原始敏感值，不连接数据库 |
| 最终数据保留检查 | 大前台 266 行、SaaS 239 行，各 94 表；40 观测/16 标的必需元数据齐全，0 活跃任务、0 UUID 夹具残留 |

修复后通过：旧用例把 5Y 当作非法期限，已改用真正不支持的 4Y，并保留拒绝断言、新增 5Y 正向测试；OpenAPI 已同步。前端策略版本切换用例首轮偶发失败，单文件与完整重跑通过，本轮未修改该策略组件或放宽其断言。浏览器夹具的目录扫描权限和禁用启动时的侧栏依赖已修正。

本地证据：`coverage.log`、`coverage_root.xml`、`big_integration.xml`、`saas_integration.xml`、`vitest.json`、`e2e.json`、`e2e_result.json`、`cross_check.json`、两份 `*_final_audit.json`。页面截图为 `fixed_snapshot_panel.png`、`fixed_snapshot_panel_bottom.png` 和 `configured_adapter_panel.png`，均位于 `.codex_tmp/t05_20261215/`。

“已配置”联调使用本地受控 HTTP 固定样本提供器和上述真实快照，验证服务端认证、映射、传输、质量门控和页面提示；不是已经接入某个客户的真实服务。未配置、配置成功、超时、无权限、缺字段均有验收用例。

受阻项：

1. 未提供客户正式行情端点、授权凭据和修订/可获得时间 SLA，真实客户服务的网络与权限验收仍待其配置；平台不会猜测这些配置。
2. 历史 `available_at` 证据不足，固定快照只用于功能验收，不能升级为正式历史训练/回测样本。
3. 单日后续观察窗口、连续合约/换月、真实客户持仓、交易成本等证据未齐，不作收益、风险或准确率承诺。这些不影响本次平台/接口一次性验收。
4. 公司 CGB 与公开曲线存在精度差异，采集/舍入规则未核定；CGB 2Y 未作独立公开核验。需要更高精度的正式业务，应由客户数据契约提供相应精度和来源规则。

完成本报告后停止，不进入 T06，不要求第二天继续采集。

公开评审版：内部连接地址、历史任务标识、逐值快照及页面截图保留在本地完整验收资料，未随本 PR 发布。
