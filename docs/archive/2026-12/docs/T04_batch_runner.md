# T04：批处理选择、幂等与任务恢复

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../README.md)。


本次只实现并验证 T04。未启动生产回填，未执行生产写入，未部署定时任务，未进入 T05。执行、停止标记和恢复写操作均在读取 `SELECT DATABASE()` 后要求库名以 `_test` 结尾；生产只允许预览和只读诊断。

## 选择与断点

`backend/common/db_news.py` 按目标模型选数：

```sql
WHERE n.pub_time >= '2026-09-14 00:00:00'
  AND NOT EXISTS (
    SELECT 1 FROM analysis a
    WHERE a.news_id = n.id AND a.model = :current_model
  )
ORDER BY n.pub_time DESC, n.id DESC
LIMIT :bounded_page_size
```

已有其他模型的结果不再阻止当前模型补齐。模型名必须是已启用的登记模型，拼写错误不会静默回退到其他模型并错标结果。显式新闻 ID、强制重跑和更早的起始参数也不能绕过日期硬边界。每页使用 `(pub_time, id)` 严格小于上一游标的条件，避免同时间新闻遗漏、失败新闻反复占据首批。

默认只预览，`limit=100`、`batch_size=20`；最大分别为 10000 和 1000。`limit` 计入成功、失败、跳过，最后一页按剩余条数缩小。门控执行有效并发为 1；兼容保留 `--max-concurrent` 参数，不承诺其加速。

执行使用现有 `task_runs`、`task_events`，没有新增表或 DDL。`payload_json` 保存政策指纹、冻结的截止时间、执行租约和停止标记；`result_json` 保存游标、各状态计数、请求/Token/费用预留及在途新闻。每条完成后持久化断点。同幂等键参数不一致会拒绝，完成后重复请求直接重放，暂停或中断须显式 `--resume`，不会重置费用和计数。

## 并发与恢复

- 任务键及“新闻 ID + 模型”各持有 MySQL 会话级 `GET_LOCK`，作用域包含数据库名，避免不同测试库或模型互相阻塞。
- 锁随数据库会话释放。每次保存断点和每次发起模型请求前都核验会话锁及租约 Token；旧执行器不能覆盖新执行器的结果。
- 心跳每租约时长的三分之一续期，默认租约 120 秒。恢复受管任务必须同时满足租约过期、无活动锁执行器；实际修改期间持有相同任务锁，并对原状态、更新时间、载荷做条件更新。
- 恢复只把核验后的 running 标为 failed，保留任务、事件和断点；不会删除任务或自动重新调用模型。之后续跑仍须显式指定原键。
- 硬中断留下的在途新闻，若对应模型结果已落库则核对为成功；否则标记为不确定失败并推进游标，避免把未知是否已收费的请求自动重发。强制重跑在途项也按不确定失败处理。
- 无租约的旧 `analysis_trigger` 不因“时间长”自动恢复。必须超过 24 小时并附独立核验的执行器失活证据；证据字符串是操作者审计声明，系统不能替代服务器日志或进程核验。本轮没有对生产旧任务提交此类恢复。

## 费用与停止

执行要求正数费用上限和明确的输入、输出单价（人民币/百万 Token），缺价格只允许 dry-run。示例中的价格不可作为供应商报价。每次实际请求及每次网络重试前，先按 UTF-8 输入字节数加协议余量、显式输出上限预留费用并落盘；不允许大于 2000 的输出上限和超过 100000 字节上界的输入。禁用 SDK 隐式重试，让外层每次重试都经过预算门控。

预留不因失败、缺少 usage 或重启而退款；供应商 usage 另记 Token 和估算费用。如果实际 usage 超出预留上界，立即暂停待核验。该门控依赖操作者提供的适用单价及供应商协议，不是供应商实际账单；本次实际请求数、Token 和费用均为 0。批次不再自动入队 P2，也不隐式运行向量批处理。

默认尝试至少 1 条后，失败率达到 20% 即暂停，可显式调整 `--max-failure-rate` / `--min-attempts`。停止文件、数据库停止标记和执行器 `request_stop()` 均在下一条及下一次请求前生效；已发出的 HTTP 请求仍可能完成。正常取消保存暂停断点；硬退出通过过期租约与在途核对处理。

## dry-run 示例（已加载对应环境凭据）

只在一个明确环境中操作；不得把两个环境的整库数据相互复制。SaaS 先按已有操作规范建立隧道：本地 `127.0.0.1:3307` 指向远端 `<SAAS_MYSQL_REMOTE_HOST>:24336`。密码和 Key 从忽略的本地配置或显式进程环境加载，不写入命令。

```powershell
# 大前台测试库；SaaS 改用 MYSQL_HOST=127.0.0.1、MYSQL_PORT=3307
$env:MYSQL_HOST = '<BIGFRONTEND_MYSQL_HOST>'
$env:MYSQL_PORT = '3306'
$env:MYSQL_DATABASE = 'Sentiment_analysis_test'
$env:MYSQL_TEST_DATABASE = 'Sentiment_analysis_test'
uv run python -m backend.analysis.analyzer_runner --dry-run --model deepseek --mode model_missing --start-time '2026-09-14 00:00:00' --limit 5 --batch-size 2

# 仅预览强制重跑，不调用模型、不写结果
uv run python -m backend.analysis.analyzer_runner --dry-run --model deepseek --mode force_rerun --limit 5 --batch-size 1

# 下一页须同时携带上一页输出的两个游标字段；日期/ID 取实际输出
uv run python -m backend.analysis.analyzer_runner --dry-run --model deepseek --mode force_rerun --limit 5 --cursor-time '2026-12-13 20:18:00' --cursor-id 6

# 旧任务恢复诊断：默认只读；不给失活证据不会把旧任务判为可恢复
uv run python -m backend.analysis.analyzer_runner --dry-run --recover-run-id <TEST_RUN_ID>
```

两库实际预览均返回 `writes=0, llm_requests=0`，前后新闻、分析、任务、事件、用量记录数一致。现有两个真实新闻样本均已覆盖 DeepSeek，因此 `model_missing` 选中 0；`force_rerun` 仅预览 2 条并按发布时间倒序输出。额外的数据库契约测试覆盖同一发布时间按 ID 倒序、其他模型已有但当前模型缺失、日期边界前一秒和边界时刻。

### 测试库执行与停止用法

以下是接口用法，未用其执行生产任务。先取得适用的真实单价，放入 `$env:T04_INPUT_PRICE` / `$env:T04_OUTPUT_PRICE`；不得用臆造单价运行实际模型请求。

```powershell
if (-not $env:MYSQL_DATABASE.EndsWith('_test')) { throw 'Only _test is allowed' }
$batchArgs = @('--execute', '--model', 'deepseek', '--mode', 'model_missing',
  '--idempotency-key', 't04-reviewed-sample', '--limit', '2', '--batch-size', '1',
  '--max-cost-cny', '1', '--input-cny-per-million', $env:T04_INPUT_PRICE,
  '--output-cny-per-million', $env:T04_OUTPUT_PRICE,
  '--max-failure-rate', '0.2', '--min-attempts', '1', '--stop-file', '.t04-stop')
uv run python -m backend.analysis.analyzer_runner @batchArgs
# 暂停后清除人工停止文件，再以同一参数、同一键显式恢复
uv run python -m backend.analysis.analyzer_runner @batchArgs --resume
# 从另一个已配置为同一 _test 的终端写入停止标记
uv run python -m backend.analysis.analyzer_runner --execute --stop-key t04-reviewed-sample
```

`POST /sapi/internal/pipeline/trigger` 复用同一执行器，新增 `dry_run`（默认 true）、`resume`、`batch_size`、费用及失败率门控字段。`limit=null` 不再允许；`run_vector_index` 默认 false，显式 true 返回 422。已同步 OpenAPI 快照。这是有意的行为变更：现有调用方须明确适配，不能通过旧调用隐式启动无界分析或向量任务。两份部署补偿脚本也显式使用 dry-run，本轮未在服务器运行或安装它们。

## 验证结果（2026-12-15）

| 项目 | 结果 |
| --- | --- |
| 后端非慢速、非数据库回归 | 1048 passed，72 deselected |
| 新增批处理单元测试 | 30 passed |
| 增量覆盖率（HEAD 对工作区） | 83.6%（463/554），原门槛 60%，严格导入检查通过 |
| 大前台 MySQL 8.0.13 `_test` | 12 passed |
| SaaS MySQL 8.0.46 `_test`，远端端口 24336 | 12 passed |
| Ruff：backend 与 tests | 通过 |
| diff 空白检查 | 通过 |
| 两库 dry-run | 零写入、零模型调用 |
| 测试库样本保留 | 大前台 94 表/265 行；SaaS 94 表/238 行；本轮 UUID 任务无残留 |

新增集成用例用明确标记的契约夹具验证代码，不把它们作为真实业务表现或覆盖率结论。仅清理夹具自己的 UUID 新闻、分析和任务行，不清空共享表。已有 T03 真实样本不变。所有数据库测试通过显式 `_test`、主机/端口和服务器 UUID 核验；生产复核由独立只读事务及限制游标执行。

本地证据目录为 `.codex_tmp/t04_20261215/`：`unit.log`、`big_integration.xml`、`saas_integration.xml`、两份 `*_audit.json`、两份 `*_dry_run.json` 及 `coverage_root.xml`。覆盖率使用仓库根相对路径供现有检查脚本读取；最后新增模型预检后，已移除该文件旧版本的行号数据，重新采集后合并，未改检查门槛或排除本次变更。临时目录包含环境内部元数据，未纳入 Git，不包含密码或 Key 的报告输出。

## 旧 11 条 running：事实、原因和边界

两生产库只读复核均发现 11 条历史任务（实际 ID 保留在本地审计资料）。均为 `analysis_trigger/model_missing`，`total_count=processed_count=event_count=0`，无完成时间、无 `_batch_lease`；前 10 条始于 2026-07-10 至 07-13，最后一条始于 2026-12-11 08:05:42。

旧路由先提交 running，然后等待完整分析及可选向量流程，结束才统一提交事件和最终状态；过程中没有持久化游标、进度心跳或任务租约。进程退出、部署重启、异步取消等中断可留下这种记录；`except Exception` 也不能覆盖所有取消或进程退出情况。旧选数未区分当前模型、按最早批次重复扫描，强制重跑仍查重跳过，也会加剧停滞和误判。

代码路径已修复并有取消、断点、并发和租约测试。历史任务的具体进程退出原因仍受阻于缺少当时执行器日志和独立失活证据，不能仅凭数据库年龄确认。11 条记录保持原状，没有删除、批量失败、续跑或重发模型请求。

通过：选数、日期/游标、条数、幂等、并发锁、停止、预算续存、租约恢复、旧 Token 拦截。

修复后通过：强制模式误跳过已有结果；首批反复选择；API 契约随门控字段同步；预算停止信号保留暂停状态。

失败：最终测试无失败。

受阻：旧生产任务逐条历史根因和失活证据确认；本轮不据此修改生产任务。供应商真实账单核验未涉及，实际 LLM 调用为 0。

公开评审版：内部连接地址、历史任务标识、逐值快照及页面截图保留在本地完整验收资料，未随本 PR 发布。
