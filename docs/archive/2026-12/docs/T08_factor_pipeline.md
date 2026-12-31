# P3 因子流水线回归

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../README.md)。

自动管线通过 `factor_analysis` 任务提取、审核和发布因子，详见[第二阶段实施文档](./第二阶段_P3多资产因子接入开发文档.md)。原有小样本命令已移除。`config/factor_pipeline.example.json` 记录历史测试批次的策略字段，自动任务无需读取它。

## 验证方式

单元测试分别覆盖自动任务和历史批次使用的业务逻辑。

```powershell
uv run pytest tests/unit/factor/test_factor_analysis_service.py tests/unit/factor/test_factor_pipeline.py
```

先核实连接地址，将 `MYSQL_DATABASE` 与 `MYSQL_TEST_DATABASE` 显式设为同一个隔离的 `*_test` 库，再验证自动衔接、发布、去重和回滚。

```powershell
uv run pytest tests/integration/test_p2_p3_pipeline_db.py tests/integration/test_factor_pipeline_db.py
```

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
