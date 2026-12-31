# B01–B05 多资产接口契约

本页合并原本机被忽略的 B01–B05 文档，纳入仓库维护。以下实现说明中的日期和单次交付范围属于原版本背景；接口是否启用、参数及实时状态以当前路由和运行环境为准。B06 的限定 OpenAPI、真实 ASGI 合成样例和漂移测试继续保留，不因整合文档而重生成证据。

## B01 规范标的目录与兼容映射接口

实现范围：仅新增静态后端目录和解析接口，不修改前端、旧接口、数据表或数据读取路径。所有路径相对项目 `API_PREFIX`（默认 `/sapi`），认证沿用应用中间件。

### 1. 标的目录

`GET /research/instruments?asset_scope=credit`

`asset_scope` 可省略，返回四资产全部27标的；支持规范名称及旧简称：

| 规范资产 | 兼容简称 | 标的 |
| --- | --- | --- |
| cn_gov_bond | cgb | CN_GB_{3M,6M,1Y,2Y,3Y,5Y,7Y,10Y,30Y} |
| credit_bond | credit | CREDIT_CURVE_ALL_{1Y,2Y,3Y,5Y,7Y,10Y}；AAA_MTN_{1Y,3Y,5Y,10Y} |
| cn_treasury_futures | futures | FUT_{TS,TF,T,TL} |
| us_treasury | ust | UST_{2Y,5Y,10Y,30Y} |

响应壳为 `{"data":{"catalog_version":"research-instruments-v1","items":[...],"limitations":[...]}}`。

每个 item 提供 asset_scope、asset_name、instrument_id、display_name、selector、timezone、calendar、is_legacy_default、datasets。`is_legacy_default` 仅描述旧资产配置默认值，解析接口不会采用它进行默认回退。

每个 dataset 提供 dataset_kind、source_modes、metrics、default_metric、supported_intervals、requires_contract、availability。每个 metric 提供 metric、display_name、unit、chart_type。

`source_modes` 是契约支持范围，不表示当前配置或数据已可用。`supported_intervals=["1D"]` 表示首批日频契约；`availability="not_checked"` 始终表示未检查真实行情。B01 不访问数据库、客户HTTP、快照或LLM，不授予预测/风险/回测资格，也不开放图表读取接口。

### 2. 兼容映射

`GET /research/instruments/resolve`

| 参数 | 规则 |
| --- | --- |
| asset_scope | 必填；接受上表规范名称和简称，区分大小写 |
| source_mode | 必填；legacy/customer/snapshot，不做来源回退 |
| instrument_id | 与 selector 至少提供一个；须属于指定资产 |
| selector | 旧期限或品种（如10Y、3M、T、TL）；与 instrument_id 同传时必须一致 |
| dataset_kind | 可选；来源下数据集不唯一时须用它或 metric 消歧 |
| metric | 可选；省略时采用所选数据集 default_metric |
| contract | 期货价格必填，例如T2703；必须匹配品种及 `^(TS|TF|TL|T)\d{4}$`；仅校验身份格式，不证明该合约存在或有行情 |

示例：

```http
GET /sapi/research/instruments/resolve?asset_scope=cgb&source_mode=legacy&selector=10Y
GET /sapi/research/instruments/resolve?asset_scope=credit&source_mode=customer&selector=10Y
GET /sapi/research/instruments/resolve?asset_scope=futures&source_mode=customer&selector=T&metric=ohlc&contract=T2703
```

第三个示例返回：

```json
{
  "data": {
    "catalog_version": "research-instruments-v1",
    "asset_scope": "cn_treasury_futures",
    "instrument_id": "FUT_T",
    "selector": "T",
    "source_mode": "customer",
    "dataset_kind": "futures_price",
    "metric": "ohlc",
    "unit": "price_per_100_face",
    "chart_type": "candlestick",
    "contract": "T2703",
    "requires_contract": true,
    "availability": "not_checked"
  }
}
```

`ohlc` 是目录为未来图表层声明的复合指标，非客户 Observation 新增字段；未来图表服务须由完整 open/high/low/close 组装，B01 不生成K线。`FUT_T` 是品种身份，具体价格合约保留在 contract 中，不拼接连续合约。

### 3. 数据口径与来源约束

| 数据集 | 指标/单位/图形 | 来源 |
| --- | --- | --- |
| curve_yield | yield / percent / line | 国债、美债旧标的 legacy；客户 MATRIX 中16标的的收益率部分 customer/snapshot |
| credit_spread | credit_spread / bp / line | 仅旧 CREDIT_CURVE_ALL_*，legacy |
| curve_yield | yield / percent / line | 仅 AAA_MTN_*，customer/snapshot |
| member_positions | member_long_short_ratio / ratio / line | 四个期货品种 legacy/customer/snapshot |
| futures_price | open/high/low/close/settlement / price_per_100_face / line；ohlc / price_per_100_face / candlestick；volume/open_interest / contracts / bar | 四个期货品种 customer/snapshot，必须给具体合约；默认指标close |

信用债 `selector=10Y&source_mode=legacy` 解析为 `CREDIT_CURVE_ALL_10Y` 信用利差；customer/snapshot 解析为 `AAA_MTN_10Y` 收益率。两种ID不能互换，指定不兼容来源返回422，不根据期限偷偷更换规范标的。

期货 customer/snapshot 同时支持价格和会员持仓契约，单传品种会因歧义返回422；可传 `dataset_kind=member_positions` 或 `metric=member_long_short_ratio` 明确选择。会员持仓目录仅按品种解析，不支持通过 contract 映射到合约级持仓。

### 4. 错误与兼容性

- 404：未知资产、未知标的、未知期限或该标的不属于指定资产。
- 422：缺必填参数、非法 source_mode、未指定标的、ID/selector冲突、不兼容来源/数据集/指标、期货歧义、缺少价格合约或合约冲突。
- 成功200表示静态身份解析成功；不表示行情、合约存在性或正式研究资格验证成功。

原 `/research/assets`、`/{asset_scope}/market`、`/{asset_scope}/performance` 和客户行情接口保持原行为，不改变既有错误码。新接口使用独立Pydantic响应模型，OpenAPI包含完整字段。没有新增数据库迁移、环境变量或前端调用。

### 5. 验证

单元测试：`tests/unit/research/test_instrument_catalog.py`；HTTP/OpenAPI与旧接口兼容回归：`tests/unit/routers/test_instrument_catalog_routes.py`。测试使用静态契约和既有mock仓储，目录HTTP测试禁止调用市场服务。

```powershell
uv run --no-sync ruff check backend/research/instrument_catalog.py backend/routers/research_market.py tests/unit/research/test_instrument_catalog.py tests/unit/routers/test_instrument_catalog_routes.py
uv run --no-sync pytest tests/unit/research/test_instrument_catalog.py tests/unit/routers/test_instrument_catalog_routes.py tests/unit/routers/test_research_market.py tests/unit/research/test_market_service.py -q
```

后续 B02 接通来源读取；B03 实现实际图表和有界历史，不能将本次目录声明当作该阶段已完成。

#### 本轮验证结果（2026-12-21）

- 上述新增测试、既有 research_market/market_service 测试及 `tests/unit/test_customer_market_data.py` 共96项通过；全部使用mock，不连接真实数据库或客户服务。
- Ruff检查通过，`git diff --check` 通过。
- 新增目录模块行覆盖率100%；使用 `scripts/check_diff_coverage.py --base HEAD`、60%门槛及strict模式检查，新增可执行行覆盖125/125，增量覆盖率100%。覆盖报告保留在本地 `.pytest_cache/b01-coverage.xml`，不作为源码提交。
- 本机受限环境阻塞asyncio初始化所需的socketpair，因此HTTP测试在扩展执行权限下运行；uv缓存改用临时目录，pytest使用工作区 `.pytest_cache/b01-<随机标识>` 新目录，避免既有系统临时目录权限冲突。未修改应用运行配置。


## B02 统一来源读取服务与接口

日期：2026-12-21。新增 `backend/research/source_reader.py` 的 `UnifiedSourceReader`，供后续图表和研究对接复用；新增 GET 入口，不迁移既有调用、不修改前端、数据库、环境配置或旧接口响应。

### 1. 来源选择规则

| source_mode | 实际读取 | 失败行为 |
| --- | --- | --- |
| legacy | 延迟创建现有 MarketDataService，经原仓储读取指定规范标的及期限 | 返回该来源错误；不读取客户或快照 |
| customer | 现有 load_customer_config / CustomerHTTPAdapter；配置及凭据仍使用既有服务端环境变量 | 未配置、配置错误、超时、认证失败、质量错误等保留各自状态；不回退legacy或snapshot |
| snapshot | 按调用方显式 snapshot_key 读取 MarketSnapshotRepository 固定验收快照 | 不存在返回not_found；不采用环境默认快照键，不查询其他来源 |

没有auto来源、优先级链、重试切源或行情填补。先用B01规范目录验证资产/标的/来源/指标关系，再进行IO；只初始化所选来源。运行时 market_data 和资产开关继续生效。单次读取失败不会保存失败状态，也不会影响后续其他资产请求。

信用债legacy仍是 `CREDIT_CURVE_ALL_* / credit_spread / bp`；customer/snapshot仍是 `AAA_MTN_* / yield / percent`，不能通过同一10Y期限跨口径替代。期货价格按具体contract筛选；会员持仓保留观测中的contract来源信息，不自动聚合为价格或拼接连续合约。

### 2. HTTP接口

`GET {API_PREFIX}/research/market-data/read`（默认前缀 `/sapi`）

| 参数 | 规则 |
| --- | --- |
| asset_scope | 必填，四资产规范名称或cgb/credit/futures/ust |
| source_mode | 必填，仅legacy/customer/snapshot |
| instrument_id / selector | 至少提供一个，沿用B01映射；同传必须一致，无默认标的回退 |
| dataset_kind / metric | 沿用B01；期货customer/snapshot须消除价格与会员持仓的歧义 |
| contract | 期货价格必填，须与品种一致；不验证实际挂牌存在性 |
| snapshot_key | 仅snapshot必填，1–120个字母数字/下划线/点/连字符；其他来源禁止传入 |
| limit | 2–200，默认60；是原始观测数量，不是K线根数 |

```http
GET /sapi/research/market-data/read?asset_scope=cgb&source_mode=legacy&selector=10Y
GET /sapi/research/market-data/read?asset_scope=credit&source_mode=customer&instrument_id=AAA_MTN_10Y
GET /sapi/research/market-data/read?asset_scope=futures&source_mode=customer&selector=T&metric=close&contract=T2703
GET /sapi/research/market-data/read?asset_scope=ust&source_mode=snapshot&selector=10Y&snapshot_key=my-validation-snapshot
```

统一返回 `{"data": SourceReadReply}`，OpenAPI包含SourceReadReply、SourcePoint和B01的ResolvedInstrument模型。示意失败响应：

```json
{
  "data": {
    "context": {
      "catalog_version": "research-instruments-v1",
      "asset_scope": "cn_gov_bond",
      "instrument_id": "CN_GB_10Y",
      "selector": "10Y",
      "source_mode": "customer",
      "dataset_kind": "curve_yield",
      "metric": "yield",
      "unit": "percent",
      "chart_type": "line",
      "contract": null,
      "requires_contract": false,
      "availability": "not_checked"
    },
    "state": "timeout",
    "message": "客户数据连接超时，请核对端点和网络",
    "source_mode": "customer",
    "read_at": "2026-12-21T06:00:00Z",
    "snapshot_key": null,
    "snapshot_cutoff_at": null,
    "points": [],
    "upstream_record_count": 0,
    "matched_record_count": 0,
    "possibly_truncated": false,
    "limitations": ["只读展示数据；不授予历史研究、预测、风险或回测资格", "条数是观测数，不是K线根数；不提供历史区间、翻页、排序修订或连续合约拼接"]
  }
}
```

示例中的context.availability仍是目录的静态声明；本次真实读取结果以外层state为准，不能用目录字段判断行情可用。

### 3. 观测、来源与状态语义

每个point仅返回白名单字段：observed_at、metric、value、unit、source、source_version、available_at、retrieved_at、quality_status、contract。0保留为0，缺失为null。客户/快照保留真实来源版本及时间；legacy没有历史可获得时间、获取时间和版本时返回null，不伪造。旧仓储日频observed_at保持日期字符串，客户/快照保留原有带时区时间字符串。

`read_at` 是本次服务读取时点，不是行情日期。`snapshot_cutoff_at` 是原固定快照冻结时间；快照标记“非实时”。晚于读取时点的观测和未来快照拒绝接纳，不提供任意历史as_of查询。重复版本和不合格OHLC批次继续拒绝，不选择“最新修订”覆盖冲突。

- available：本次匹配结果非空、值非缺失且质量合格，无已知截断/上游partial；仅代表本次展示读取，不保证完整历史。legacy还要求原质量fresh。
- partial：无匹配观测、值缺失、质量未正式可用、旧数据stale/partial/missing、上游partial或可能截断。validation_only不会提升成available。OHLC复合指标固定partial，说明尚未组装/验证完整K线。
- not_configured/configuration_error：客户未配置或配置/认证配置不完整。
- timeout/unauthorized/forbidden/missing_fields/invalid_data/connection_error/not_found：保留客户适配器的业务状态；失败时points为空。新服务自身捕获的异常使用固定提示，不透出路径、密钥、URL或异常原文。
- 参数非法422，未知资产/标的404，运行时功能禁用503。合法读取的来源失败以HTTP200及明确业务state表达，调用方必须检查state，不把200当作数据可用。

`quality_status` 保留来源原口径：legacy为fresh/stale/partial/missing，客户及快照为available/validation_only/partial/missing/invalid。调用方应使用外层state判断展示读取结果，不将两个枚举直接互换。

### 4. 限量规则和边界

customer复用既有适配器，按资产请求最多limit条，然后筛选标的、数据集、指标和合约；不声称客户支持尚未约定的标的/区间服务端过滤。达到上游请求上限时possibly_truncated=true，即使本次标的只匹配一条也保持partial。无匹配仅表示“本次有界读取没有匹配”，不表示客户全部历史不存在。

snapshot从最多200条的既有固定快照先筛选再限量；legacy按原仓储limit读取并限制输出数量。upstream_record_count是本次上游批次的记录数，matched_record_count是该批次筛选后的记录数，不是全量库计数。possibly_truncated表示已知或可能受限，不是完整历史证明。

`metric=ohlc` 返回原始open/high/low/close观测，仍不是柱数组；不会由收盘价补其他价格，不承诺四价完整。区间、排序、修订、翻页、完整K线和同版本一致性留给B03。

认证沿用应用现有中间件；此入口只读已有服务端配置，不新增接入管理操作、不返回配置或凭据。客户适配器保留原超时、响应大小、HTTPS、质量校验和不跟随重定向规则。没有同步任务、写库、LLM调用或资格授予。

### 5. 兼容和验证

原 `/research/assets`、`/{asset_scope}/market`、`/{asset_scope}/performance`、`/market-data/observations`、`/status`、`/connection-test`、B01目录及解析接口保持原行为；旧入口没有被切换到新服务。后续图表显式调用统一服务，研究链路按B05逐项绑定版本，不在本阶段偷偷切换数据源。

新增测试位于 `tests/unit/research/test_source_reader.py` 和 `tests/unit/routers/test_source_reader_routes.py`，覆盖三来源隔离、失败不回退、错误脱敏、空数据/null/0、限量、合同身份、信用债口径、业务开关、HTTP状态及OpenAPI。HTTP测试同时挂载原market_data与research_market路由，验证静态路径兼容。

验证命令：

```powershell
uv run --no-sync ruff check backend/research/source_reader.py backend/routers/research_market.py tests/unit/research/test_source_reader.py tests/unit/routers/test_source_reader_routes.py
uv run --no-sync pytest tests/unit/research/test_source_reader.py tests/unit/routers/test_source_reader_routes.py tests/unit/research/test_instrument_catalog.py tests/unit/routers/test_instrument_catalog_routes.py tests/unit/routers/test_research_market.py tests/unit/research/test_market_service.py tests/unit/test_customer_market_data.py -q --cov=backend.research.source_reader --cov=backend.research.instrument_catalog --cov=backend.routers.research_market --cov-report=xml:.pytest_cache/b02-coverage.xml
uv run --no-sync python scripts/check_diff_coverage.py --base HEAD --xml .pytest_cache/b02-coverage.xml
git diff --check
```

本轮结果：156项全部通过；Ruff与差异检查通过；source_reader模块行覆盖率100%（133/133）。由于B01尚未提交，本地工作区增量检查覆盖B01+B02共269/269新增可执行行，覆盖率100%，strict模式和60%门槛通过。报告在本地 `.pytest_cache/b02-coverage.xml`，不提交测试产物。

执行环境沿用B01处理：uv缓存使用可写临时目录；pytest通过 `--basetemp=.pytest_cache/b02-<新随机标识>` 指定全新工作区临时目录；HTTP测试在允许asyncio本机socketpair的执行环境运行。全部使用mock数据，没有连接真实数据库或客户服务，没有执行生产验收。


## B03 日频图表与有界历史读取

日期：2026-12-21。新增日频图表接口、BoundedHistoryReader和独立只读历史仓储；沿用B01标的身份与B02显式来源策略，不修改前端、旧读取入口、数据库结构或环境配置。

### 1. 接口及参数

`GET {API_PREFIX}/research/{asset_scope}/chart`，默认前缀 `/sapi`。

| 参数 | 规则 |
| --- | --- |
| asset_scope | 路径参数，四资产规范名称或cgb/credit/futures/ust |
| source_mode | 必填，legacy/customer/snapshot；不自动切源 |
| start、end | 必填，YYYY-MM-DD，闭区间；start≤end，最多366个自然日 |
| as_of | 可选，须包含时区，不能晚于服务当前时间；默认本次读取时点；end不能晚于其所在市场日期 |
| instrument_id / selector | 至少一个，沿用B01，冲突拒绝，不默认回退国债10Y |
| dataset_kind / metric | 沿用B01，期货须区分价格与会员持仓；ohlc用于价格K线 |
| contract | 期货价格必填，例如T2703；必须与品种一致，不猜测主力、不拼接连续价格 |
| snapshot_key | snapshot必须显式指定；其他来源不得传入 |
| source_version | 可选，1–128字符，精确选择批次内指定版本；不自动选择最新版本 |
| interval | 仅1D，默认1D；分钟线拒绝 |
| limit | 1–200，默认60，限制最终日点/柱数量，与上游原始观测限量分开 |

```http
GET /sapi/research/cgb/chart?source_mode=legacy&selector=10Y&start=2026-01-01&end=2026-01-31
GET /sapi/research/credit/chart?source_mode=customer&instrument_id=AAA_MTN_10Y&start=2026-01-01&end=2026-01-31
GET /sapi/research/futures/chart?source_mode=snapshot&snapshot_key=my-snapshot&selector=T&metric=ohlc&contract=T2703&start=2026-01-01&end=2026-01-31&as_of=2026-02-01T00%3A00%3A00Z
```

### 2. 真实边界及来源策略

| 来源 | 区间读取与限量 | 覆盖/历史资格 |
| --- | --- | --- |
| legacy | 新仓储按日期区间执行绑定参数SQL；最多201行（200样本+1截断哨兵），最早日期优先；SELECT含10秒执行时间提示 | coverage=queried_window或truncated；仅当前库区间值，不代表日历完整。缺历史可获得时间和修订版本，point_in_time_verified=false |
| customer | 复用原适配器，cutoff=as_of，单次最多200条原始资产观测，再筛选目标、合约和日期 | coverage=unknown；未获得区间翻页协议，绝不把本次样本冒充全部历史；达到200条标记possibly_truncated |
| snapshot | 显式键读取最多200条固定清单，再按日期和可获得时间筛选 | coverage=snapshot_manifest，仅说明清单范围，非实时，不证明整段交易日完整 |

旧仓储的区间查询覆盖中国国债收益率、整体中短票信用利差、美债收益率和期货会员多空比。信用利差继续按同日同期限信用收益率减国债收益率换算bp，缺国债为null，不插值。会员走势每日选择持仓规模最大合约，并列取合约码较小者；保留实际合约身份，绝不当作价格。若截断发生在某日合约集合中间，该日全部跳过，避免用不完整样本猜测主力。

10秒提示针对支持该提示的MySQL SELECT执行阶段，不是端到端网络/连接池超时保证；不修改共享连接池配置。客户继续使用原适配器的超时/响应大小/HTTPS限制。全流程只读，不重试切源、不写入快照或启动采集任务。

legacy显式传as_of时不执行SQL，返回无合格样本及限制说明；其库中可能存在事后修订，不能据日期伪装历史时点数据。默认不传as_of仅用于当前视角浏览历史日期序列。customer请求截止点直接交给适配器，若客户未遵守截止约定，原适配器可整批拒绝，服务不回退。snapshot只接纳observed_at和available_at均不晚于as_of的观测；冻结日期可晚于as_of，但不能利用晚发布记录。

客户和快照的可获得时间及版本须由数据供应方准确提供；point_in_time_verified仅表示本次样本满足已有时点字段约束，不表示正式研究/训练资格，也不替代数据供应方历史修订真实性验收。first_seen_at_retrieval和validation_only不会提升为历史验证通过。

### 3. 日频聚合与严格校验

日期精度观测保留来源交易日期；datetime精度按资产市场时区（Asia/Shanghai或America/New_York）归日。图表按日期升序返回，最终选择区间内最早limit个合格日，截断明确标记，不取决于上游数组顺序。

每根价格K线必须同时满足：

1. open/high/low/close各恰好一条，不接纳重复字段或多份修订，不按顺序覆盖旧值。
2. 同一规范标的、具体合约、交易日、source及source_version；还须具有相同observed_at和精度，不从不同盘中时点拼出四价。
3. 单位正确，所有值非null、有限且非负；low≤open/close≤high，low≤high。
4. 来源和版本明确，合约与请求一致，可获得时间不晚于as_of；missing/invalid质量不可用。

版本筛选在聚合前进行。指定v2后缺少的开盘价不能从v1借用；未指定版本而同日存在多个修订时拒绝该日，不自动选“最新”。现有客户适配器/固定清单对完全相同观测键的重复可更早整批拒绝，版本参数不会绕过这种校验。

收盘价、收益率、利差、持仓等单指标图每天也只接受一条观测，同日多时点不自动取收盘或求均值。单指标close只能返回折线，不能转成四价相同的K线。缺失值不改为0；真实0保留。无交易日/缺行情日不补点、不前向填充；只对样本中出现但未合格的日期报告拒绝原因。没有交易日历完备证明，不虚构“缺失交易日数量”。

### 4. 响应结构与状态

统一响应 `{"data": DailyChartReply}`，OpenAPI包含DailyChartReply、HistoryReply、DailyValue、DailyCandle、ChartIssue等模型。

| 字段 | 含义 |
| --- | --- |
| interval、chart_type | 1D及所选指标图形（line/candlestick/bar） |
| state | available/partial/insufficient_data或原来源失败状态 |
| points | 合格单指标日点：day、value、evidence；K线请求为空 |
| bars | 合格柱：day/open/high/low/close/contract/source/source_version/evidence；单指标请求为空 |
| issues | 日期、稳定原因码、缺失字段列表；无法识别日期时day=null |
| rejected_day_count | 出现过候选但被拒绝的日期数量，不包含完全缺少记录的日期 |
| output_truncated | 合格日点超过最终limit，截取最早limit个 |
| data_snapshot_id | 合格输出、上下文、日期区间、as_of及选定版本的内容摘要；无合格输出时null |
| history | 有界原始观测、上下文、实际来源、as_of、读取时点、覆盖、计数、限制及证据状态 |

history.points为诊断用原始候选，不是通过图表校验的输出；source_version参数只筛选图表候选，不改写原始读取证据。前端后续只能用顶层points/bars绘图，并利用issues呈现缺口；不要把history.points直接当K线。

data_snapshot_id是响应内容标识，不是数据库中已持久化的快照键，也不自动具备下游研究资格。默认as_of为当前读取时点，故重复请求摘要可变化；固定as_of和相同输出证据时摘要稳定，与同日原始四价排列顺序无关。

- available：存在合格图点、无被拒绝数据/输出截断/上游截断，覆盖不为unknown，且本次样本时点字段验证通过；只表示该清单/查询中的绘图结果，不保证全交易日覆盖。
- partial：有合格图点但存在缺口、未知覆盖、未验证时点或截断。legacy和当前customer通常为partial，不能被界面渲染成完整历史。
- insufficient_data：无合格图点或完整K线；返回空数组及原因。四价不全时可查issues中的missing_fields，不填造柱。
- 来源timeout/unauthorized/forbidden/not_configured/configuration_error/invalid_data/connection_error/not_found保持原状态、空图形；SQL超时3024映射timeout；不读取其他来源。
- HTTP422为非法区间/参数/组合，404为未知资产/标的，503为功能禁用。合法读取的业务失败为HTTP200，必须检查data.state。

主要原因码：incomplete_ohlc、duplicate_or_revision_conflict、mixed_source_version_or_contract、mixed_observation_times、unit_mismatch、missing_or_nonfinite_value、unusable_quality、missing_price_provenance、contract_mismatch、invalid_ohlc_range、after_as_of、no_qualified_daily_data。它们是机器码，后续用户摘要层负责中文解释，不能直接透出原异常。

### 5. 实施文件与验证

- `backend/research/daily_chart.py`：日频校验及输出；`backend/research/history_reader.py`：继承B02来源工厂的有界历史服务。
- `backend/repositories/market_history_repository.py`：独立参数化SQL，不改原仓储方法。
- `backend/routers/research_market.py`：仅新增图表入口，原assets/market/performance、B01/B02与客户接口保留。
- 新增测试：`test_daily_chart.py`、`test_history_reader.py`、`test_market_history_repository.py`、`test_daily_chart_routes.py`，覆盖缺四价、版本与合约冲突、时区/截止、SQL范围及哨兵、来源错误及HTTP契约。

不调用LLM，不访问真实客户接口，不修改生产数据。真实客户完整区间协议、全交易日覆盖及正式研究资格仍需后续接入与B05逐项验收，不能用mock通过替代。

#### 验证结果

本轮229项全部通过（新增B03测试+B01/B02及旧市场/客户适配器回归）。Ruff检查、`git diff --check`通过；三个B03新模块行覆盖率均100%。由于B01/B02尚未提交，本地对HEAD的strict增量检查覆盖三批累计552/552新增可执行行，100%，通过60%门槛。覆盖文件仅保留在 `.pytest_cache/b03-coverage.xml`，不提交测试产物。

复验命令：

```powershell
uv run --no-sync ruff check backend/research/history_reader.py backend/research/daily_chart.py backend/repositories/market_history_repository.py backend/routers/research_market.py tests/unit/research/test_daily_chart.py tests/unit/research/test_history_reader.py tests/unit/research/test_market_history_repository.py tests/unit/routers/test_daily_chart_routes.py
uv run --no-sync pytest tests/unit/research/test_daily_chart.py tests/unit/research/test_history_reader.py tests/unit/research/test_market_history_repository.py tests/unit/routers/test_daily_chart_routes.py tests/unit/research/test_source_reader.py tests/unit/routers/test_source_reader_routes.py tests/unit/research/test_instrument_catalog.py tests/unit/routers/test_instrument_catalog_routes.py tests/unit/routers/test_research_market.py tests/unit/research/test_market_service.py tests/unit/test_customer_market_data.py -q --cov=backend.research.daily_chart --cov=backend.research.history_reader --cov=backend.repositories.market_history_repository --cov=backend.research.source_reader --cov=backend.research.instrument_catalog --cov=backend.routers.research_market --cov-report=xml:.pytest_cache/b03-coverage.xml
uv run --no-sync python scripts/check_diff_coverage.py --base HEAD --xml .pytest_cache/b03-coverage.xml
```

本机执行沿用B01/B02环境处理：uv缓存改为可写临时目录；pytest指定全新 `.pytest_cache/b03-<随机标识>` basetemp；HTTP测试在允许asyncio本机socketpair的执行环境运行。测试使用mock仓储和适配器，无真实数据库或生产验收。


## B04 覆盖与用户摘要接口

日期：2026-12-21。新增两类只读用户摘要接口；复用B01标的、B02来源及B03日频校验，不改前端、旧接口数据结构、业务门槛、数据库或模型配置。

### 1. 覆盖接口

`GET {API_PREFIX}/research/market-data/coverage`，默认API_PREFIX为 `/sapi`。

| 参数 | 规则 |
| --- | --- |
| source_mode | 必填，legacy/customer/snapshot；无自动切源 |
| start、end | 必填日期闭区间，最多366个自然日 |
| asset_scope | 可选，规范资产名或旧简称；省略检查四资产 |
| as_of | 可选带时区时间，不能晚于当前时间；end不能晚于所选资产市场的截止日期 |
| snapshot_key | 仅snapshot必填；不采用环境默认快照键 |
| contract | 可选具体期货合约；格式和品种沿用B01；非期货资产筛选不接受该参数 |

```http
GET /sapi/research/market-data/coverage?source_mode=customer&start=2026-01-01&end=2026-01-31
GET /sapi/research/market-data/coverage?source_mode=snapshot&snapshot_key=my-snapshot&asset_scope=futures&contract=T2703&start=2026-01-01&end=2026-01-31
```

返回 `{"data":{"start":...,"end":...,"source_name":...,"items":[MarketSummary],"note":...}}`。

customer/snapshot覆盖客户契约的16标的；legacy覆盖旧配置的23标的，包括原有期限和整体信用曲线，不将其换成AAA收益率。客户一次请求最多200条原始观测（四资产合计），快照只读一次清单，然后在内存中按标的复用B03校验，不按标的重复调用客户接口或读取快照。没有新增全局缓存或跨请求共享结果。

legacy按标的执行独立有界区间查询，最多23次；建议页面按asset_scope请求（每资产最多9次），沿用B03每条SQL的范围、201行哨兵和执行时间提示。显式历史as_of时，旧库缺少对应时点证据，不读取SQL或返回伪造历史资格。

期货价格以完整四价为覆盖目标。未传contract时返回“待选择合约”，contract_options仅列本次样本在日期区间和截止点内出现的具体合约，不默认选择主力。传T2703只核验T品种该合约，其他品种仍待选择。选项存在不等于完整四价存在，也不等于正式可交易。legacy期货继续使用会员多空比，不能替代价格。

无样本表示“本次有界读取没有合格样本”，不证明客户全部历史不存在。客户始终明确“完整历史覆盖尚待确认”；固定快照明确非实时。状态没有覆盖百分比、交易日完备率或正式资格通过率，避免将未知总量当作全量。

### 2. 单资产用户摘要

`GET {API_PREFIX}/research/{asset_scope}/panel-summary`

必填source_mode/start/end；instrument_id和selector至少一个。dataset_kind、metric、contract、snapshot_key、source_version、as_of沿用B01/B03。期货价格仍须具体contract，价格与持仓歧义仍拒绝。新增horizon（1D/5D/20D，默认1D）和forecast_type（direction/qualitative/probability/magnitude/interval，默认direction），仅用于匹配现有预测登记，不执行预测。

```http
GET /sapi/research/cgb/panel-summary?source_mode=legacy&selector=10Y&start=2026-01-01&end=2026-01-31
GET /sapi/research/credit/panel-summary?source_mode=customer&instrument_id=AAA_MTN_10Y&start=2026-01-01&end=2026-01-31&horizon=5D
GET /sapi/research/futures/panel-summary?source_mode=snapshot&snapshot_key=my-snapshot&selector=T&metric=ohlc&contract=T2703&start=2026-01-01&end=2026-01-31
```

响应仅包含 `{"data":{"market":MarketSummary,"capabilities":[CapabilitySummary]}}`。行情摘要使用B03合格points/bars，不使用原始候选点作为价格；K线不完整时不偷偷降级为收盘折线并宣称K线可用。摘要最多核验200个合格日，数据总量仍受上游200观测约束。

### 3. 返回字段白名单

所有新业务响应模型及嵌套模型采用extra=forbid。只在服务端显式构造以下字段，禁止把仓储行、适配器响应或门控结果整体展开到用户响应。

| 对象 | 允许字段 |
| --- | --- |
| MarketSummary | asset_scope、asset_name、instrument_id、instrument_name、metric_name、unit、source_name、contract、contract_options、status、missing_conditions、next_steps、latest_date、latest_value、change_value、change_unit、valid_days、coverage_note |
| CapabilitySummary | name、status、missing_conditions、next_steps |
| CoverageSummary | start、end、source_name、items、note |
| PanelSummary | market、capabilities |
| 错误响应 | detail，固定中文字符串 |

asset_scope/instrument_id/contract是必要产品定位字段，名称、指标、单位、来源摘要及状态使用中文。source_name仅为“旧行情/客户行情/固定快照”，不透传客户提供的来源字符串或地址。

latest_date/latest_value是本次有界、合格输出中最新有效观测，非全库最新或实时行情承诺。change_value比较相邻两个有效观测，不代表连续两个交易日；收益率差乘100并用基点，其他使用指标本身单位。无上一条数据时变化为null；真实0保留，缺失不填0，数值溢出不输出无穷值。valid_days只数本次合格日，不计算未知的缺失交易日。

明确不返回：source_version、data_snapshot_id、candidate哈希、target_key、内部状态枚举、原始issues/reasons/blockers、evidence、components、参数凭证、数据库信息、端点、认证设置、环境变量名、异常类型/堆栈/原文、上游message和时间诊断字段。B01–B03原证据接口保留原行为，本阶段不删除审计/计算证据。

### 4. 中文状态及恢复建议

| 内部结果（仅供开发对照） | 对外状态 | 建议方向 |
| --- | --- | --- |
| available | 可查看 | 查看行情和研究证据 |
| partial | 部分可用 | 核对缺口与完整覆盖 |
| insufficient_data | 数据不足 | 补充有效日频数据；缺四价时指出完整四价条件 |
| not_configured | 尚未接入 | 联系管理员接入 |
| configuration_error | 接入待完善 | 联系管理员核对接入 |
| timeout/connection_error | 暂时不可用 | 重试或联系管理员 |
| unauthorized/forbidden | 暂无访问权限 | 联系管理员核对数据访问权限 |
| missing_fields | 数据待补齐 | 联系数据提供方补齐字段 |
| invalid_data | 数据待核对 | 核对数据口径后重试 |
| not_found | 暂无数据 | 确认选择项与接入状态 |
| 资产隔离/运行开关关闭 | 功能暂不可用 | 联系管理员确认开放安排 |
| 期货未选合约 | 待选择合约 | 从合约选项中明确选择 |
| 未知状态 | 状态待核验 | 重试或联系管理员 |

四价缺失、日内观测混用、重复修订、合约/单位/来源不一致、截止后数据等采用固定中文条件，不返回原始机器码、字段值或诊断。达到数量上限时建议缩小日期范围，不伪装覆盖完整。

### 5. 资格门控不变

capabilities固定涵盖历史事件研究、因子验证、预测、组合风险和正式回测。这些是只读提示，不是执行许可；接口不返回allowed/can_execute/资格凭证，不训练、不生成、不计算风险或启动回测。

- 历史事件/因子：没有指定审核事件或因子证据，显示“待核验”，提示到原专题核验，不根据行情数量认定通过。
- 预测：按规范资产、标的、指标、horizon和forecast_type精确查询原ForecastCapabilityRegistry。AAA收益率不映射成信用利差；会员多空比不映射成期货价格；只对close/ohlc声明价格目标映射。不匹配为“口径不适用”，非formal登记为“尚未开放”。即使登记formal，当前版本数据与独立评价尚需原业务校验，仍只显示“待核验”。
- 风险：未提供持仓、估值和风险参数上下文，不调用组合查询或绕过所有权检查。说明对应资产所需的现金流、久期/凸性、信用利差久期、可交割券/转换因子/保证金、币种换算等条件，待原P6凭证、版本和有效期校验。
- 正式回测：调用原P7 formal预检，传具体contract或规范instrument_id，不将FUT_T替换为连续研究序列，也不将期限点替换成活跃券。原预检拒绝时“尚未开放”；预检允许也仍待版本绑定、交易及执行证据核验。
- 所有能力先检查原运行开关，开关只能降级。门控查询异常时该能力“待核验”，不影响已读行情、不泄漏错误，更不默认为通过。

最终执行必须走原业务接口的原有门控；中文摘要不能作为放行依据。未改变原P4/P5/P6/P7样本门槛、校准、审核、持仓权限或正式执行条件。

### 6. 错误、权限及兼容

新路由单独使用PublicSummaryRoute，将参数错误422、未知目标404及意外错误503投影成固定中文detail字符串；不返回Pydantic的input/loc/type诊断。OpenAPI为这些错误声明PublicError模型。旧路由的参数错误及响应模型完全保留。

应用既有全局行情开关会在路由前拦截coverage。仅为这一新路径，原运行中间件改用安全中文503，不返回business_status或运行开关原因；其余旧路径保留原503结构。单资产摘要仍能返回中文“功能暂不可用”，不读取被关闭资产的数据。全局认证中间件顺序和权限不变，研究员/管理员都只获得同一必要字段，不提供配置编辑或连接测试操作。

来源错误是合法请求中的业务结果，以200和中文status返回；固定来源失败不读其他来源。错误提示和next_steps来自静态白名单，不转发上游message或门控blockers。实现中没有LLM调用、付费生成、生产写入或新权限。

### 7. 实施与验证

实现：`backend/research/user_summary.py`、`backend/routers/research_summary.py`。由原research_market路由挂载新入口；运行拒绝体的定向白名单在platform_readiness.operational_rejection中，旧应用中间件仅复用该函数，不改旧路由行为。

测试：`tests/unit/research/test_user_summary.py` 与 `tests/unit/routers/test_research_summary_routes.py`，覆盖严格字段集合、恶意诊断内容、中文错误、16标的一次远程读取、旧23标的口径、缺四价/合约选择、门控拒绝/异常/假设formal状态均不放行、运行开关和旧错误兼容。中间件测试提取应用实际函数执行，不导入数据库启动钩子或可选ML模型。

#### 本轮验证结果

291项相关测试全部通过，包含B04、P8运行开关及B01–B03/原市场/客户契约回归。Ruff检查和 `git diff --check` 通过。新用户摘要模块行覆盖228/229（99.6%），新路由34/34（100%）；对HEAD的strict增量检查累计821/823（99.8%），通过60%门槛。由于此前批次未提交，该增量包含B01–B04，不冒充独立B04提交差异。

本地报告 `.pytest_cache/b04-coverage.xml` 不提交。未覆盖的是摘要数值溢出的防御分支及应用模块新增导入语句；应用实际运行开关函数已通过隔离测试执行。未启动完整应用或执行真实数据/生产验收。

复验命令：

```powershell
uv run --no-sync ruff check backend/research/user_summary.py backend/routers/research_summary.py backend/research/platform_readiness.py backend/app.py backend/routers/research_market.py tests/unit/research/test_user_summary.py tests/unit/routers/test_research_summary_routes.py
uv run --no-sync pytest tests/unit/research/test_user_summary.py tests/unit/routers/test_research_summary_routes.py tests/unit/research/test_p8_platform_readiness.py tests/unit/research/test_daily_chart.py tests/unit/research/test_history_reader.py tests/unit/research/test_market_history_repository.py tests/unit/routers/test_daily_chart_routes.py tests/unit/research/test_source_reader.py tests/unit/routers/test_source_reader_routes.py tests/unit/research/test_instrument_catalog.py tests/unit/routers/test_instrument_catalog_routes.py tests/unit/routers/test_research_market.py tests/unit/research/test_market_service.py tests/unit/test_customer_market_data.py -q --cov=backend --cov-report=xml:.pytest_cache/b04-coverage.xml
uv run --no-sync python scripts/check_diff_coverage.py --base HEAD --xml .pytest_cache/b04-coverage.xml
```

执行环境沿用前几批处理：uv使用可写临时缓存；pytest通过basetemp指定全新 `.pytest_cache/b04-<随机标识>`；HTTP测试允许asyncio本机socketpair，所有来源使用mock，不访问真实数据库、客户服务或LLM。


## B05 事件→因子→预测→组合→回测来源对接

日期：2026-12-21。交付显式来源的后端对接路径，不修改前端，不将旧调用静默切换到客户数据，不放宽业务资格，不执行生产部署或真实数据任务。

### 1. 统一数据边界

`SourceResearchLoader`通过B03 `DailyChartService` / `BoundedHistoryReader`读取已校验的日频数据，不另建第三条行情读取路径。结果冻结为不可变JSON值；各消费者重新解码副本，不可修改其他环节正在使用的数据。同次研究可复用同一BoundResearchData对象而不重复读取来源。

研究绑定包括规范资产、规范标的、数据集、指标、具体期货合约、来源模式、日期范围、带时区截止时间、选定来源版本及合格行情证据。`research-data:<64位摘要>`是这些内容的标识，不是审批或参数核验凭证。

首次预览返回data_version；后续入口必须传expected_data_version并重新核对实际数据。修订、来源变化、区间/截止点变化、证据/质量变化均不能继续复用旧版本。绑定包含真实retrieved_at；客户适配器重新获取记录会改变获取时间，因此不能把每次实时读取冒充同一冻结输入。需要跨环节稳定复用时，应使用已存在的不可变快照或服务端冻结的同一数据对象；本轮没有新增持久化快照写入接口。

版本冲突或未指定前一步版本返回409。来源超时、缺配置或读取失败返回503，不当作新修订、不回退其他来源。空或不合格样本可做条件预览，但不能进入研究计算。

### 2. 公共来源请求

新增入口或可选来源字段使用ResearchSourceRequest，extra=forbid；不能上传行情、marks、审批通过声明或服务端凭证。

| 字段 | 规则 |
| --- | --- |
| asset_scope | 规范资产或原简称，最终按规范身份绑定 |
| source_mode | legacy/customer/snapshot，显式选择 |
| instrument_id | 必填规范标的，不用ALL、默认10Y或活跃券补位 |
| metric、dataset_kind | 必填，沿用B01实际支持的组合 |
| start、end | 必填，B03闭区间，最多366个自然日 |
| as_of | 必填，带时区，不能晚于当前时间 |
| contract | 期货价格必须明确具体合约，不推定主力或连续序列 |
| snapshot_key | 仅snapshot必填，其他来源禁止提供 |
| source_version | 可选，精确选择来源批次，不自动挑最新修订 |
| expected_data_version | 首次预览可省略，后续环节必填，形如research-data加64位摘要 |

示意请求（实际能否通过取决于所选快照证据，而非示例名称）：

```json
{
  "asset_scope": "cn_gov_bond",
  "source_mode": "snapshot",
  "instrument_id": "CN_GB_10Y",
  "metric": "yield",
  "dataset_kind": "curve_yield",
  "start": "2026-09-14",
  "end": "2026-10-13",
  "as_of": "2026-12-13T16:00:00+08:00",
  "snapshot_key": "existing-verified-manifest"
}
```

### 3. 按顺序对接的入口

所有路径相对API_PREFIX（默认/sapi）。新增source-research入口保持只读，未增加execute或付费生成选项。

| 顺序 | 接口/入口 | 对接及保留的门控 |
| --- | --- | --- |
| 准备 | POST `/research/source-research/data-preview`，body为公共来源请求 | 返回source_binding和中文准备状态，formal_qualification始终false；仅表示可进入后续证据核验 |
| 事件 | POST `/research/source-research/event-study`，body为source+plan | 用绑定数据替换原P4市场输入；从原服务端仓储核验P3发布凭证、当前P2对象及审批，不接受客户端signals |
| 因子 | POST `/research/source-research/factor-study?factor_id=...`，body同上 | 在同一P4事件研究门控上核对每个应用的真实factor_id，禁止混入其他因子或资产应用，不重跑提取/LLM审核 |
| 预测预览 | POST `/forecast/dataset-preview/source`，body为source+target_key | 原方向数据集构建器读取绑定数据，仅exploratory；不训练、不输出正式预测、不开放概率/幅度/区间 |
| 预测资格 | POST `/research/source-research/forecast-admission?target_key=...`，body为source+plan | 原P5资格流程；精确选择一个目标，必须引用已发布且current、与同一行情绑定对应的P4凭证，保留样本/切分/校准门槛 |
| 组合 | 原POST `/research/portfolios/{id}/risk-calculations`，新增可选market_sources | 所有权及服务端持仓版本核对之后才读取来源，调用原P6风险计算，不传入verified_receipts或测试参数放行开关 |
| 回测 | 原POST `/research/strategies/backtest-results/assess`，新增可选market_source | 核对具体工具、资产、行情版本及时间范围后调用原P7执行证据评估，禁止借用连续序列或别名资格 |

### 4. 事件和因子：原审核凭证不可替代

source+plan请求中的plan仍为原StudyPlan：application_ids（最多32个）、validation_cutoff_at、expected_server_uuid、snapshot_key、calendars。plan截止点必须与source.as_of一致；最多4套日历，每套最多400个显式估值时刻。snapshot来源的plan.snapshot_key须等于所选快照键；其他来源须引用本次data_version，而不是虚构快照键。

接口沿用EventStudyRepository.inputs：数据库必须满足原_test限制并匹配expected_server_uuid；应用须eligible且研究有效，定义active且未过期；核对当前reviewer审核、程序检查、P3发布凭证、当前P2事件/证据/影响、对象/指标/方向/周期、原近三个月新闻窗口。不因行情已接入便创建审批记录。

公共HTTP请求中的calendar.valuation_time_verified即使为true也强制按false做对齐预览，不能自授服务端日历核验。原仓储构造的event.available_at_verified也保持原false，不伪造历史可获得时间。P4原样本数20、事件族去重、窗口重叠、方向周期映射等规则保持原行为；描述性统计不等于预测资格。

**边界：事件/因子及P5资格预检仍受原测试库和凭证限制，不是已开放生产发布能力。** 不连接生产库验证，不移除require_test，不通过新增入口写P4/P5凭证。新入口只执行execute=False；原内部作业接口仍保留其原执行约束。

### 5. 预测：预览与资格分开

dataset-preview/source请求示意如下；64个0仅为格式占位，必须替换为data-preview实际返回的data_version，否则返回409：

```json
{
  "target_key": "cn_gov_bond:CN_GB_10Y:yield:1D:direction",
  "source": {
    "asset_scope": "cn_gov_bond",
    "source_mode": "snapshot",
    "instrument_id": "CN_GB_10Y",
    "metric": "yield",
    "dataset_kind": "curve_yield",
    "start": "2026-09-14",
    "end": "2026-10-13",
    "as_of": "2026-12-13T16:00:00+08:00",
    "snapshot_key": "existing-verified-manifest",
    "expected_data_version": "research-data:0000000000000000000000000000000000000000000000000000000000000000"
  }
}
```

目标按原登记精确解析。仅允许明确的close/ohlc→futures_price研究映射；会员持仓不能作为价格，AAA收益率不能作为credit_spread，旧整体信用利差ID也不能替换AAA目标。中国国债/美债在原P4领域中的10Y期限ID与CN_GB_10Y/UST_10Y通过显式资产专属映射对接，不能跨资产复用。

探索预览沿用build_direction_dataset，只输出方向样本规模与exploratory限定，不输出幅度、价格收益率数值或模型表现。返回的source-dataset版本绑定原构建器版本及market_data_version，截止点变化不能共用同一个源数据集版本。登记blocked或非direction目标不会生成方向数据集。

正式资格预检使用SourceForecastAdmissionRepository，复用原ForecastAdmissionRepository._admit；只替换来源输入与精确目标选择，不改资格算法。仍要求持久化且current的P4结果、60个独立事件、训练/验证/测试最低20/10/10、原时间切分与隔离、独立校准要求。临时事件预览不能代替P4发布凭证。原CLI默认仍处理原目标集及原快照路径，不自动切源。

### 6. 组合：逐持仓绑定，拒绝假参数资格

原RiskCalculationRequest可选增加market_sources，为 `{position_id: ResearchSourceRequest}`。省略或null时原响应和行为不变。选择来源路径时须覆盖服务端合同的全部持仓，每个持仓恰好一个绑定，不得出现其他持仓；最多32个绑定，同一请求中完全相同的来源请求只加载一次。

先按request.state.username读取服务端合同、核对portfolio版本，再读取行情，不使用客户端合同中的标的代替已保存持仓。具体债券不能套用期限曲线；期货T2703不能借用T2706或FUT_T品种的身份。每个绑定的截止点须等于valuation_as_of，持仓时点不得晚于估值时点。

风险参数须显式记录 `metadata.market_data_version`，并匹配实际观测的来源版本、观测/可获得/获取时间；期货contract_price还必须等于绑定具体合约价格。不从收益率自动生成市值、久期、凸性、信用利差久期、转换因子或保证金。

这些一致性检查只增加拒绝条件。原P6来源、完整现金流、参数有效期、持仓版本、服务端核验凭证、测试参数隔离和币种规则照常执行。客户端metadata或provenance声明不是verified_receipt；缺凭证仍返回缺失风险数值，绝不补0。

有来源绑定时响应追加source_bindings；逐持仓结果保留market_data_version引用，持久化去重摘要同时绑定全部行情版本。即使风险参数为空，行情修订也不会复用另一版本的风险run。保存时继续由原仓储核对所有权及锁定持仓版本，无新schema。

### 7. 回测：内容版本不是成交证据

原BacktestAssessmentRequest可选增加market_source。启用后evidence.data_snapshot_version必须精确等于本次research-data版本；能力登记与证据中的instrument_code须等于具体contract或规范标的，资产登记须匹配。禁止将FUT_T或T2703改成FCT_T_MAIN以借用配置。

回测开始/结束须带时区、落在绑定观测区间及截止点内；成交记录的工具及截止时间也须一致。通过这些检查后仍调用原assess_backtest，不提供服务端执行凭证、不生成交易、不调用外部执行服务。技术成功、实验通过和正式回测依旧分开；当前正式门控拒绝时保持blocked。

### 8. 来源准备状态与当前缺口

研究计算比展示读取严格：无截断、无冲突、区间覆盖不能为unknown，值/质量合格，完整保留来源版本、datetime精度和历史可获得依据；observed_at≤available_at≤retrieved_at≤as_of。OHLC全部四价的质量问题都必须核验，不仅检查收盘价。

本轮补齐HistoryPoint.quality_issues的保留，避免原来源警告被历史适配丢失而进入P4/P5。旧B03历史证据响应仅增加该字段；B04白名单仍不返回这些诊断信息。

当前legacy缺历史版本与可获得时间，不能伪造估值时刻；customer原协议单次最多200观测，覆盖仍unknown；快照中的date精度、validation_only、first_seen或质量警告均不能升级。信用债AAA收益率仍缺符合原研究指标的利差配对，原门控继续拒绝；不临时用整体曲线或国债目标补位。因此“接口已对接”不等于这些来源已经具备正式研究资格。

### 9. 兼容性及返回边界

原事件分析、因子提取/审核、市场图表、B04用户摘要、预测GET接口、P4/P5 CLI保持默认路径和门槛。组合和回测只在新增可选字段存在时执行绑定逻辑；旧请求不增加source_binding字段。用户显示继续使用B04白名单，本文件的source_binding是跨服务追溯元数据，不能当作审批凭证或直接当成用户摘要。

新增来源研究路由对无效参数422、未知目标404、来源不可用/功能关闭503、版本不匹配409返回固定中文错误，不泄漏SQL、地址、密钥或异常原文。旧请求的错误结构继续保持。没有新环境变量、迁移、定时任务、模型调用或前端改动。

### 10. 实施文件和测试

- 核心：source_binding.py；事件/因子：source_studies.py；P5资格：source_forecast.py。
- 原P4市场读取抽成market_inputs钩子，默认SQL及锁行为保留；原P5目标登记抽成targets钩子，默认目标集保留。
- 预测预览：ForecastEngineeringService.dataset_preview_from_source；组合：portfolio/source_risk.py；回测：strategy/source_assessment.py。
- 接口：routers/source_research.py及原forecast/portfolio_research/strategy_research的显式新增分支。
- 新测试：test_source_binding.py、test_source_consumers.py、test_source_research_routes.py，覆盖不可变数据、修订冲突、质量证据、五环节真实门控调用、原凭证限制、持仓所有权、持久化摘要、区间/合约/指标错配及旧请求兼容。

测试均使用标明用途的合成样本与mock仓储，不访问真实数据库/客户服务或执行付费模型；不将单元测试当作生产准入。

#### 本轮验证结果

743项相关测试通过：包括B05新增测试、完整research和strategy单元目录、P3因子、P6风险/资格、各来源接口与B01–B04回归。所有本轮修改的Python文件及新增测试Ruff检查通过，`git diff --check`通过。未修改前端，因此不涉及前端构建验证。

source_binding、source_studies和source_forecast新模块行覆盖率均为100%；source_risk为94.9%、source_assessment为94.7%。当前B01–B05仍在同一未提交工作区，对HEAD的strict增量检查为1171/1188（98.6%），通过60%门槛。没有把累计工作区覆盖率当作单独B05提交的覆盖率。

本地覆盖文件 `.pytest_cache/b05-coverage.xml` 不提交。主要复验命令：

```powershell
uv run --no-sync pytest tests/unit/research tests/unit/routers/test_source_research_routes.py tests/unit/routers/test_research_summary_routes.py tests/unit/routers/test_daily_chart_routes.py tests/unit/routers/test_source_reader_routes.py tests/unit/routers/test_instrument_catalog_routes.py tests/unit/routers/test_research_market.py tests/unit/routers/test_forecast_p5_routes.py tests/unit/routers/test_portfolio_research_p6_routes.py tests/unit/routers/test_research_factors.py tests/unit/strategy tests/unit/test_p6_qualification.py tests/unit/test_p6_portfolio_risk.py tests/unit/test_customer_market_data.py tests/unit/factor/test_research_factor.py -q --cov=backend --cov-report=xml:.pytest_cache/b05-coverage.xml
uv run --no-sync python scripts/check_diff_coverage.py --base HEAD --xml .pytest_cache/b05-coverage.xml
git diff --check
```

本机沿用之前批次的执行环境处理：uv缓存指定可写临时目录；pytest basetemp为全新 `.pytest_cache/b05-<随机标识>`；HTTP测试允许asyncio本机socketpair。没有连接或更新真实测试库/生产库、没有生成部署包、没有开启付费或外部策略执行。
