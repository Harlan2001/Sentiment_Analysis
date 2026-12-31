# T09 P4 事件研究

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../README.md)。

运行 `scripts/run_research_plan.py event-study` 可预览事件研究结果。只有显式传入 `--execute` 才会写入测试库。两种模式均只允许连接 `*_test`，不会启动行情采集、后台回填或模型调用。

```powershell
uv run python scripts/run_research_plan.py event-study --plan .codex_tmp/plan.json --output .codex_tmp/study-preview.json
uv run python scripts/run_research_plan.py event-study --plan .codex_tmp/plan.json --output .codex_tmp/study-result.json --execute
```

计划包含明确的 `application_ids`（最多 32）、带时区的 `validation_cutoff_at`、`expected_server_uuid`、`snapshot_key` 和按资产划分的 `calendars`。数据库连接使用显式进程环境，生产库不接受 dry-run 或执行。不要在计划或输出中加入凭据。

## 来源与时点

仓储读取 P3 服务器发布凭证，验证最新独立审核为 `approved`、程序校验通过、应用可研究、正式定义有效。重新核对 P2 current 事件/证据/影响哈希及提取对象的标的、指标、方向、周期。新闻边界固定为北京时间 `2026-09-14 00:00:00` 至验收截止点，按发布时间、新闻 ID 从新到旧处理；没有有效发布凭证直接拒绝。

信息时间取因子事件、公共事件及其引用证据 `available_at` 的最大值，按事件记录的来源时区解释。审核时间单独记录。审核后回看事件反应是事后研究，不代表当时已存在可交易的模型信号。

当前 P3 来源表没有历史可用时间核验断言，因此仓储保留 `available_at_verified=false` 并排除；不能用一份新近抓取的文章或字段非空代替时点核验。纯计算层可接收已经核验的信号，单元测试使用明确标记的算术夹具验证该路径；夹具不计入真实样本。

## 日历与行情

`TradingCalendar` 必须给出资产、当地时区、**独立于报价的显式有序估值时刻列表**、来源、版本及链接。`valuation_time_verified` 默认为 false；节假日表不能自动证明某条行情的实际估值时间。银行间债券日历、中金所日历、美债市场日历分别配置，不以自然工作日或现有报价日期推断交易日。

T 是信息可用后首个系列估值时刻（允许同一时刻）；基线是 T 之前一个交易日的估值。T、T+1、T+5、T+20 均相对该基线计算，T+N 按日历索引定位。缺失某日报价不能压缩窗口或顺延到下一条报价。超出日历覆盖、估值/公布/抓取晚于截止点、基线在事件之后才可用，均排除。

行情必须包含 `observed_at`、`available_at`、`retrieved_at`、可用时间依据、来源与版本、质量状态和明确单位。日期粒度、`first_seen_at_retrieval`、质量不合格、时间错配及多版本歧义均排除，禁止前向填充。固定快照适配保留原始质量标记，读取时不升级资格。

| 指标 | 变化口径 | 限制 |
| --- | --- | --- |
| 国债/美债收益率 | `(终点收益率%-基线收益率%)*100`，bp | 不解释为价格收益 |
| 信用利差 | `终点利差bp-基线利差bp` | 明确曲线与相同基准；组件法仅匹配同期限、同时点收益率 |
| 国债期货价格 | `(终点价格/基线价格-1)*100`，% | 同一具体合约、正价格；换月不自动衔接 |

会员持仓不作为价格。`ALL` 不代替具体标的；AAA 中短票曲线不代替所有信用债或城投债风险。P3 自由文本周期保留原文，不自动映射到日窗口；只有明确且兼容的周期映射才进入方向命中率分母。

## 统计与持久化

每个 application、标的、窗口分别计算；同事件族去重并排除相互重叠的合格窗口。跨因子、跨期限或跨窗口不能堆成独立样本数。

输出候选、排除、有效样本及方向分母；方向命中率；同一方向样本集上的涨/跌/平多数类基准；均值、中位数、样本标准差（ddof=1）；命中率 Wilson 95% 区间。至少 20 个样本时才给出均值的正态近似 95% 区间，注明描述性、非因果。任一必要分母不足 20 返回 `insufficient_samples`。n=0 时统计量为 null；n=1 时标准差为 null。主要排除原因互斥计数，完整诊断允许多原因重叠。

执行在 P3 发布锁及行锁内重新读取凭证，原子写入 `research_signal_evaluation` 和不可覆盖的 `task_runs` 账本。每个 application 一条评价，四个窗口的完整统计/证据保存在 `metadata_json.windows`，顶层统计保持 null，避免跨窗口混算。原 P3 周期不改写。输入、快照、日历、截止点、计算版本参与幂等指纹；重放不新增写入；同一评价键绑定不同输入会拒绝并回滚。未更改现有 94 表结构。

本入口不授予 validation/forecast/strategy 资格。旧 `/research/event-study/calculate` 仅为手工算术预览，固定标记 `unverified_input`，不能成为 P4 凭证。

## 验证

单元测试覆盖四类资产口径、时区、非交易日、缺失日、不足窗口、未来数据、质量、去重、分母与不确定性。数据库集成测试仅 `_test`，使用可识别夹具逐项清理，覆盖只读 dry-run、原子回滚、审核/来源变更、并发及幂等；不清空共享表。

```powershell
uv run pytest tests/unit/research/test_event_study.py tests/unit/research/test_event_study_repository.py tests/unit/research/test_research_plan_cli.py tests/unit/routers/test_research_market.py
# 另行明确配置 MYSQL_TEST_DATABASE（必须 *_test）及测试端点后运行：
uv run pytest tests/integration/test_event_study_db.py
```
