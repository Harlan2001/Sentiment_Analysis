# P2 代表性样本验证入口

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../README.md)。


`scripts/run_p2_sample_batch.py` 仅接受显式内容版本清单；默认 dry-run，执行只允许
`MYSQL_DATABASE` 指向 `_test` 且服务器 UUID 匹配。不会扫描整个候选池，不启动调度器，
不写生产库，不触发后续因子应用或训练。

## 配置与预览

复制 `config/p2_batch.example.json` 到本地忽略目录，填写实际测试新闻 ID、正文 SHA-256、
获批计划 SHA-256、服务器 UUID、截止点和经过确认的模型单价依据。正文哈希为
`sha256((title + "\n" + (content or "")).encode("utf-8"))`，不含凭据。
环境变量配置数据库与模型连接，显式进程变量优先；不要在命令行参数中传密码或 Key。

```powershell
# MYSQL_DATABASE 须由本地安全配置显式设置为 *_test；不要使用生产默认值。
uv run python scripts/run_p2_sample_batch.py --manifest .codex_tmp/p2-manifest.json
```

日期下界固定不早于 `2026-09-14`，发布时间列按 Asia/Shanghai 解释；
`end_time` 必须和带时区的 `validation_cutoff_at` 对应。按 `pub_time DESC, id DESC` 处理，
新闻 ID 必须全部存在于窗口，最多 8 条，批次大小及并发为 1。缺行、正文变化或提示词哈希变化拒绝执行。

`review_decisions` 支持 `analyze`、`non_financial`、`insufficient_text_evidence`。
人工审核绑定到同一正文哈希；程序仍先拦截缺正文、提示注入及超长输入，不允许通过人工 `analyze` 绕过。
关键词仅用于保守预筛，不能把出现“就业”等词当作金融语义已审核。
有效短快讯不因统一字数阈值而被拒绝。重复正文先拒绝，已完成的同版本、模型、证据、截止点结果直接复用。

## 执行、停止与重试

```powershell
uv run python scripts/run_p2_sample_batch.py --manifest .codex_tmp/p2-manifest.json --execute --idempotency-key approved-p2-example --stop-file .codex_tmp/P2_STOP

# 写入该任务的人工停止标志；也可在本地创建前述停止文件。
uv run python scripts/run_p2_sample_batch.py --manifest .codex_tmp/p2-manifest.json --execute --stop-key approved-p2-example

# 先只读检查是否满足“租约过期、无活动执行器”，再显式执行恢复；不删除任务。
uv run python scripts/run_p2_sample_batch.py --manifest .codex_tmp/p2-manifest.json --recover-run-id 123
uv run python scripts/run_p2_sample_batch.py --manifest .codex_tmp/p2-manifest.json --execute --recover-run-id 123

# 继续同一账本。已知响应的失败阶段需要显式 retry-failed，已完成阶段不再付费。
uv run python scripts/run_p2_sample_batch.py --manifest .codex_tmp/p2-manifest.json --execute --idempotency-key approved-p2-example --resume --retry-failed
```

重试不增加既定预算和请求上限。SDK、网络和 JSON 自动修复均为 0；每次实际请求先持久化预留费用、
请求号和 in-flight 阶段，再发送。网络超时、崩溃或供应商用量未知的请求保留预留额度，恢复时阻止自动重发，
须先核对外部响应与账单。不存在通过重建幂等键清零同一任务费用的恢复方式。

代表性验证最多 25 次实际 HTTP、费用上限不超过 2 元、每次最多 2,000 输出 Token，
累计输入预留代理不超过 682,259。未确认正数单价只能 dry-run；UTF-8 字节预留并非供应商 tokenizer 的严格保证，
实际用量超预留或未知时停止并报告。费用为经核定 Token 单价的估算，供应商实际账单金额单独核对。

失败率默认为 20%、最小尝试数 1，同时采用更严格的首次请求/schema/任务失败即停止后续调用。
`insufficient_evidence` 和 `no_significant_impact` 是有效业务状态。人工停止在每个阶段和发送请求前检查，
已发送的请求不能假定撤销或免费。

## 结果、证据与租约

每个合格样本一次事件标准化、CGB/信用/期货/美债各一次。提示词批版本为 `event-impact-v7`，
标准化 `event-normalize-v2`；美债必须分别返回 2Y、5Y、10Y、30Y，证据不足用明确状态，不能漏期或造行情。
信用 `ALL` 表示资产范围，不代表全部信用债定价；会员持仓不能冒充期货价格。

批账本复用 `task_runs` / `task_events`，任务名 `event_analysis_batch`，幂等键前缀 `p2-batch:`。
记录实际请求数、保守预留、实际 Token、估算费用、供应商请求标识、阶段时延和响应断点。
子任务独立租约；同一批及相同证据分别用连接所有的 MySQL advisory lock，停止/费用/租约异常不得被资产循环吞掉。
最终写入以租约 token、活动 run ID、未过期时间共同 fencing；过期所有者的影响写入整笔回滚。
部分失败保留已完成资产与未执行/失败状态，领域任务为 failed；全部资产失败不能标为完成。

只读 dry-run 与执行输出均不打印模型响应正文，完整阶段断点只留在测试库及本地受控产物中。
此入口无需新表或迁移，仍使用权威 94 表结构；不自动迁移生产、不启动每日采集。

美债 5Y 一次性验证行情可使用[美国财政部官方每日收益率曲线](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve)，
保留观察日期、首次获取时间、来源版本、质量状态和验收截止点。行情展示资格不等于历史训练资格，
也不意味着把该行情作为原新闻时刻已经可得的信息。测试快照与新闻证据分别记录，未提供给模型的数值不得声称被模型引用。
