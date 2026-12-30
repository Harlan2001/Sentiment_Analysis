# T12：P7 策略执行和回测资格

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../README.md)。


P7 分别记录 `generation`、`code_review`、`sandbox`、`experimental_backtest` 和
`formal_backtest`。生成代码、静态审查通过、HTTP 200 或进程退出成功，都不代表正式回测通过。

## 当前能力

| 能力 | 状态 |
| --- | --- |
| 明确阈值规则的本地确定性模板生成 | 可用，不调用模型或付费服务 |
| 代码审查和受限信号语言执行 | 可用于 `_test` 的 `development_test` 样本 |
| 固定开发样本的期货实验回测 | 可用，模拟下一可观测报价成交、手续费、滑点、保证金和结算；不是真实成交 |
| 任意 Python / KSAPI 代码的通用沙箱 | blocked，没有接入通过验收的隔离执行器 |
| 正式回测 | blocked，没有已核验的交易级数据、独立证据核验和正式标的能力 |
| Dream 或其他付费策略执行 | 没有单独批准时拒绝；本轮未调用 |

只读页面为 `/strategy/research?attempt=<运行ID>`，显示五阶段、冻结版本与七类正式证据。
该页面不会执行策略。原有策略生成入口的关闭开关保持关闭；旧链路的日志/验收结论不再被当作 P7 执行或正式回测资格。

## 接口

| 方法和路径（前缀 `/sapi/research/strategies`） | 行为 |
| --- | --- |
| POST `/requirements` | 保存需求；测试需求必须 `usage=development_test` |
| POST `/requirements/{id}/intelligence-packages` | 保存按可得时间筛选的情报包；继承需求 usage，拒绝将开发包混入普通需求 |
| POST `/requirements/{id}/generate-local` | `upper_threshold`、`lower_threshold`、情报包版本及显式 confirmed；生成固定阈值信号模板，不解析自由文本为任意策略 |
| POST `/requirements/{id}/versions` | 保存用户提供代码，生成和代码审查分别记录；确认不是运行许可 |
| GET `/versions/{id}` | 读取当前用户的冻结版本 |
| POST `/versions/{id}/development-runs` | 受控 `_test` 研究执行，返回 attempt、result 和 replayed |
| GET `/attempts/{id}/result` | 读取所属用户的冻结证据及五阶段评估 |
| POST `/backtest-results/assess` | 非持久化评估；客户端 JSON 自述不产生服务端执行凭据 |
| POST `/versions/{id}/attempts` | 兼容入口没有注册执行器时保存拒绝状态，不产生无人消费的队列任务 |
| POST `/attempts/{id}/complete` | 客户端不能自行完成执行，返回 409；只有注册执行器能写可信执行结果 |
| GET `/sandbox-policy` | 区分受限信号解释器与尚未开放的通用 Python 隔离执行 |

`development-runs` 请求包含 `idempotency_key`、`timeout_seconds`（1–10 秒）、
`max_steps`（1–50,000）和 `snapshot`。固定快照必须声明：

- `usage=development_test`、source、source_version、retrieved_at、validation_cutoff_at。
- 研究标的及具体 TS/TF/T/TL 合约；当前实验核算只实现期货，不把连续序列当作正式成交标的。
- 2–512 条价格观测，逐条有 observed_at、available_at；全部在截止时间前可得，下一报价晚于上一个信号可得时点。
- 初始资金、价格乘数、每手手续费、滑点价格、保证金率、最大持仓及允许方向，全部明确为开发假设。

需求的 `max_abs_contracts`、资本币种/金额、方向、日期范围和具体合约品种必须与快照一致。
缺失结构化持仓约束或标的映射不一致会拒绝，不能从自由文本猜测风险限制。

## 受限执行范围

`p7-signal-dsl-v1` 是受限信号语言解释器，使用 Python 语法描述一个
`strategy(bar)` 函数，只支持有限算术、条件、局部赋值、`bar['close']` 和有数量上限的
`buy`/`sell` 意图。没有 `exec`/`eval`，不调用用户 Python 函数，也不执行导入、属性访问、
循环、动态调用、文件、网络或环境变量读取。未知语法在执行前拒绝。

输入大小、AST 节点数、报价数、每报价意图数、数值、步数和时限均有上限。
这是有结构边界的解释器，不是容器或操作系统级任意 Python 沙箱；旧表中的
`memory_limit_mb=64` 是兼容元数据，不宣称宿主进程具备 64MB 的操作系统内存隔离。
未接通容器时不会回退到本机无约束 Python 执行。

实验成交发生在下一可观测报价，最后一条报价产生的意图保留为未成交。持仓超限、方向违反和保证金不足有独立原因。
手续费、滑点、逐次现金变化、保证金及期末权益必须与台账相符；无信号、数据不足、规则拒绝、运行失败和超时分开保存。
实验模型不实现真实逐笔撮合、跨合约换月、强平或真实账户核算。

期货现金逐日结算的概念参考 [CME Mark-to-Market](https://www.cmegroup.com/education/courses/introduction-to-futures/mark-to-market)；
成交与滑点模型的区分参考 [QuantConnect Trade Fills](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/trade-fills/key-concepts)。
开发样本的下一报价模型仅用于功能测试，不能作为真实成交证据。

## 正式门控

正式通过还需：正式登记的具体交易标的、已核验的执行凭据，以及交易级价格、换月/合约映射、
成交、成本、滑点、保证金和结算七组真实来源证据。证据需包含 source/source_version、内容 SHA-256、
available_at、retrieved_at 和记录数；版本字符串、客户端 passed 或任务编号本身都不能认证真实性。

账本需校验委托与成交对应、信号先于成交、窗口/币种/模型一致、手续费/滑点合计、连续结算、
净值/保证金以及期末权益与已结算净损益。当前实验账本不支持一笔委托多次部分成交的正式核算。
账本核对通过也只表示这些已实现的算术检查通过，不代表七组真实来源已经独立核验。

`verified_receipts` 和 `verified_formal_receipts` 只能由可信服务端适配器提供，绑定整个证据内容；
HTTP 无权设置这些集合。当前没有启用真实交易级证据核验适配器，也没有开放正式标的能力，
因此正式结果继续 blocked。后续接入须核验原始记录、适用范围、完整性和实际成交/结算，不能仅对客户端 JSON 计算哈希后授予资格。

任何 `development_test` 数据即使实验通过，也不能变成正式结果。仓储保存时重新评估，忽略调用方伪造的正式结论。
历史未带 v2 执行/证据凭据的 P7 结果只读展示为待核验，不写回或自动升级历史行。

## 隔离、幂等与故障

需求、情报包、版本、执行输入、证据和评估继承 `development_test`。
仓储写入前核对实际 `SELECT DATABASE()`，非 `_test` 立即拒绝；不以进程环境变量代替会话身份。
不得将这些数据复制到生产，也不得通过重新包装成 research 情报包消除测试来源。

同 owner/幂等键必须绑定同策略版本、固定快照、资源限制和执行器版本；相同输入返回原运行，变化则 409。
版本锁序列化并发执行。需求相同代码重复生成复用业务版本，显式确认可以确认已审阅的草稿而不新增重复版本。

执行是短时同步纯计算，不安装 worker 或定时任务。运行与结果在同一事务内保存；异常退出回滚，重试相同幂等请求可恢复。
已有终态失败/超时会原样重放，新实验需要新键。此处不承诺远程付费系统 exactly-once。

## 付费执行授权

Dream 生成和独立回测两处底层调用，以及确认草稿入口，均要求：

```dotenv
P8_DREAM_STRATEGY_APPROVED=false
P7_PAID_EXECUTION_APPROVAL_REFERENCE=
```

只有另行获得明确批准、记录批准范围后，才可由部署管理者配置启用和批准记录。
普通 LLM 小额调用批准、确认草稿或仅设置已有开关，不等于本次付费策略服务批准。
本轮没有配置批准记录，没有调用任何付费策略或模型服务。其他付费执行器未接入，不能通过 development-runs 选择提供商。

没有新增表、DDL 或生产变更；新增配置已写入 `.env.example`。验证完成后停止，不执行 T13。
