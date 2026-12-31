# P2 事件分析回归

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../README.md)。

日常开发通过自动新闻管线和批次测试验证 P2。旧的代表性样本命令已移除。正式提交使用 `backend.analysis.analyzer_runner`，无需准备小样本清单或费用参数。

## 验证方式

单元测试使用模拟模型和数据库边界，覆盖新闻筛选、批次重试和异常恢复。

```powershell
uv run pytest tests/unit/test_event_pipeline.py tests/unit/test_event_batch.py
```

先核实连接地址，将 `MYSQL_DATABASE` 与 `MYSQL_TEST_DATABASE` 显式设为同一个隔离的 `*_test` 库，再运行集成测试。

```powershell
uv run pytest tests/integration/test_event_batch_db.py tests/integration/test_event_pipeline_db.py
```

`config/p2_batch.example.json` 记录历史批次策略字段。下文的账本和租约说明适用于 `EventBatchRunner` 的历史批次回归。

## 结果、证据与租约

每个合格样本一次事件标准化、CGB/信用/期货/美债各一次。提示词批版本为 `event-impact-v7`，
标准化 `event-normalize-v2`；美债必须分别返回 2Y、5Y、10Y、30Y，证据不足用明确状态，不能漏期或造行情。
信用 `ALL` 表示资产范围，不代表全部信用债定价；会员持仓不能冒充期货价格。

批账本复用 `task_runs` / `task_events`，任务名 `event_analysis_batch`，幂等键前缀 `p2-batch:`。
记录实际请求数、保守预留、实际 Token、估算费用、供应商请求标识、阶段时延和响应断点。
子任务独立租约；同一批及相同证据分别用连接所有的 MySQL advisory lock，停止/费用/租约异常不得被资产循环吞掉。
最终写入以租约 token、活动 run ID、未过期时间共同 fencing；过期所有者的影响写入整笔回滚。
部分失败保留已完成资产与未执行/失败状态，领域任务为 failed；全部资产失败不能标为完成。

美债 5Y 一次性验证行情可使用[美国财政部官方每日收益率曲线](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve)，
保留观察日期、首次获取时间、来源版本、质量状态和验收截止点。行情展示资格不等于历史训练资格，
也不意味着把该行情作为原新闻时刻已经可得的信息。测试快照与新闻证据分别记录，未提供给模型的数值不得声称被模型引用。
