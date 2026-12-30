# P3 真因子流水线

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../README.md)。


> 本页介绍显式小样本验证工具，其清单和预算规则不用于自动 P3。
> 自动管线复用同一提取、审核、发布业务流程，使用原 AI 队列的独立 factor_analysis 任务，
> 不要求费用配置、不限制累计处理总量，详见[第二阶段实施文档](第二阶段_P3多资产因子接入开发文档.md)。

`scripts/run_factor_pipeline.py` 从显式指定的近期已完成 P2 新闻进入，默认 dry-run，
仅允许 `_test` 且服务器 UUID 匹配。发布时间下界固定不早于 2026-11-22，按
`pub_time DESC, id DESC` 读取；同一公共事件只提取一次，不按每个资产重复发送新闻。
本入口不启动调度器，也不执行市场事件研究、训练或策略生成。

## 输入与操作

复制 `config/factor_pipeline.example.json` 到本地忽略目录，填写测试新闻 ID、固定截止点、
服务器身份及核定单价。显式进程环境变量优先；不要在清单或命令行放密码、Key。
`context_hashes` 使用 `backend.factor.pipeline_contracts.snapshot_hash()`，绑定当前事件、
证据版本与 current 影响。可在已初始化并校验的测试连接上通过
`FactorPipelineRepository.contexts(policy)` 只读获取上下文，然后计算哈希。
所有指定新闻须在窗口内且 P2 为 completed；来源缺失或版本变化拒绝执行。

```powershell
# MYSQL_DATABASE 须由安全配置显式设为 *_test，不能沿用生产默认值。
uv run python scripts/run_factor_pipeline.py --manifest .codex_tmp/p3-manifest.json --dry-run
uv run python scripts/run_factor_pipeline.py --manifest .codex_tmp/p3-manifest.json --execute --idempotency-key approved-p3-example --stop-file .codex_tmp/P3_STOP
uv run python scripts/run_factor_pipeline.py --manifest .codex_tmp/p3-manifest.json --execute --stop-key approved-p3-example
```

每事件最多一次 `factor_extract` 和一次 `factor_review`，调用是两个独立上下文。
核定模型目前固定为 `deepseek-v4.1-flash-1017`；独立性指 reviewer 不接收提取器推理、
匹配结果或审批建议，并不声称同一供应商模型的误差互相独立。
每次输出上限 2,000 Token，不启用 thinking，无 SDK/网络/JSON 自动重试。
小样本总费用最多 0.50 元；缺核定单价只能 dry-run。每次实际请求先持久化请求号与预留费用，
未知计费、用量超限、首次请求/schema/任务失败或人工停止会暂停后续调用。

批账本为 `task_name=factor_pipeline_batch`、幂等前缀 `p3-batch:`。
同一计划的费用不能通过更换幂等键清零。`--resume` 使用原账本恢复已验证阶段，
不会自动重发失败或外部状态未知的请求；须先核对响应、用量及剩余预算。
事件级发布标记 `factor_event_publication` 在同一事务内落库，跨批次复查同版本可零调用复用。

## 提取、审核与程序校验

提取器每事件最多提议两个可复用因子、每因子最多四个应用，仅对有方向的
`impact_identified` 当前影响提议应用；失败、证据不足、无显著影响均不创造方向。
无合格有方向影响、缺证据或非公开证据在调用前跳过。

正式定义按稳定键、标准名称、已批准且有效的别名精确匹配，并校验资产与事实状态范围。
不使用模糊相似度自动合并；多个正式定义命中时进入歧义待补证，不取第一个，也不另建 candidate。
只有无可靠匹配才创建 candidate，稳定键绑定命名空间、事实状态和规范化标签。

独立 reviewer 逐候选应用输出且只能输出 `approved`、`rejected` 或 `needs_evidence`。
提议应用是待审对象，不是 reviewer 的事实依据；原事件、证据及 current P2 影响另行提供。
程序再核对资产、标的、指标、周期、方向、证据归属、金融契约、直接冲突和重复，
并在提交前锁定并重读 P2 版本。来源变化、租约失效或停止请求阻止原子发布。

仅当 reviewer=approved 且程序通过时生成 `research_factor_application`：

| 资格 | P3 初始值 |
| --- | --- |
| research_eligible | true |
| validation_eligible | false |
| forecast_eligible | false |
| strategy_eligible | false |

拒绝一条应用不会降级已有正式定义，也不会授予其他资产资格。冲突只比较同资产、
同标的、同指标、同周期的相反方向；CGB 收益率下降与期货价格上涨不构成直接冲突。
信用 ALL 仅表示应用资产范围，不能当作全部信用债或 AAA 中短票价格。

## 手工治理 API 的边界

`POST /sapi/research-factors/{id}/reviews` 记录提交的审核意见，客户端 `program_checks`
不能使其发布或修改正式定义状态；不再接受 conflict/insufficient_evidence 作为 reviewer outcome。
`PUT .../{id}/applications` 不创建新的应用，服务端独立发布证明存在时才允许管理已有应用；
不得通过该入口授予验证、预测或策略资格，也不能直接恢复已撤销的研究资格。
P4 通过后的资格提升由后续专用门控实现，本任务未实现或运行该阶段。

无需 schema 迁移，使用既有 94 表。完整模型响应只留测试账本及本地受控产物，控制台打印汇总。
新闻详情的三个冻结区域及旧 `factor/news_factor` 展示链路未改造。
