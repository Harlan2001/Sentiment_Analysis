# T14 测试效果验收清单

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../README.md)。


日期：2026-12-18。真实网站展示已完成并停止，等待用户验收；未执行 T15，未生成生产迁移，未连接生产库。本次发现真实异步任务错误，建议修复后再批准进入生产。

[打开全部 24 张截图图册](../../../t14_acceptance/index.html) · [接口响应摘要](../../../t14_acceptance/api-summary.json) · [数据、状态与截图哈希证明](../../../t14_acceptance/verification.json)

## 展示环境与数据

仅连接大前台 MySQL `internal-host.example.invalid:3306 / Sentiment_analysis_test`，实际核验数据库名、服务器 UUID 和事务身份。网站后端所有数据库会话为 READ ONLY；独立的临时数据准备、认证和精确任务执行脚本只写同一 `_test`，没有连接京东云或任一生产库。前后端曾在本机 `8013/5180` 展示，现已停止；图册可离线查看，不依赖仍在运行的网站。

使用真实 FastAPI、Vite/React、浏览器及数据库，不使用接口假响应。浏览器业务写请求为 0；离页遥测写请求被拦截。关闭应用 lifespan 和全局调度器，只显式执行本轮拥有的一个任务；付费能力关闭。本轮没有修改业务代码、数据库结构或新闻详情冻结区域。

- 固定快照：40 条观测、16 个标的，均保留 `validation_only`；观测锚定日为 **2026-12-11**。
- 验证冻结截止：**2026-12-15T01:53:38.751249Z**，即北京时间 2026-12-15 09:53:38.751249。`observed_at`、`available_at`、`retrieved_at` 和来源版本保留；历史可获得时间未核定，不能授予正式训练或回测资格。
- 测试库中 `pub_time >= 2026-09-14` 的新闻为 9 条，时间为 2026-11-25 21:32 至 2026-12-14 12:53；这是已有测试子集，不是生产候选池数量。展示链路从该范围选择，没有补导入或处理更早新闻。
- 旧市场卡片各自显示实际数据日期，不能因固定快照日期一致就认为旧序列同步或实时。快照中的美债 5Y 可用，也不代表旧市场表现接口已拥有其完整窗口。
- AAA 中短票基准曲线不代表全部信用债；期货价格与会员持仓分别展示，不互相替代。缺少每日行情或全量历史本身不记为平台失败。

## 逐页展示与关键交互

18 项本轮界面、导航和状态检查通过，0 页面未处理异常。这个计数只说明相应界面断言成立，不能覆盖真实业务执行失败，也不代表获得生产资格。

| 项目 | 实际展示与交互 | 状态及证据 |
| --- | --- | --- |
| 市场与客户接口 | 打开市场页，展开固定快照；真实显示 `not_configured`、截止日期、16 标的与来源，客户连接按钮禁用 | 展示通过；[市场快照](../../../t14_acceptance/screenshots/01-market-snapshot.png) |
| 新闻列表 | 读取已有真实新闻，没有生成标题、正文或分析 | 展示通过；[新闻列表](../../../t14_acceptance/screenshots/02-news-list.png) |
| 四资产影响 | 逐次点击中国国债、信用债、国债期货、美债，查看当前影响与引用 | 展示通过；[国债](../../../t14_acceptance/screenshots/03-impact-cgb.png)、[信用](../../../t14_acceptance/screenshots/03-impact-credit.png)、[期货](../../../t14_acceptance/screenshots/03-impact-futures.png)、[美债](../../../t14_acceptance/screenshots/03-impact-ust.png) |
| 证据 | 实际点击 E 编号，打开证据详情与“可获得于”时间 | 展示通过；[证据详情](../../../t14_acceptance/screenshots/04-news-evidence.png) |
| 因子 | 查看正式定义、资产应用、历史有效性；预测/策略资格没有自动开放 | 展示通过；[因子详情](../../../t14_acceptance/screenshots/05-factor-applications.png) |
| 市场表现 | 保留资产、具体标的、5D 与截止时间；点击“研究分析”再到预测页，确认跨页上下文 | 展示通过；[市场表现](../../../t14_acceptance/screenshots/06-market-performance.png) |
| P4 事件研究 | 明确结果是事件研究；没有合格历史样本时展示不足，不虚构统计 | 正确拒绝；[事件研究](../../../t14_acceptance/screenshots/08-event-research.png) |
| 四资产预测 | 四个代表目标的 5D 页面均显示“证据不足／拒绝版本”，没有默认回退 CGB 10Y | 正确拒绝；[国债](../../../t14_acceptance/screenshots/07-forecast-cgb.png)、[信用](../../../t14_acceptance/screenshots/07-forecast-credit.png)、[期货](../../../t14_acceptance/screenshots/07-forecast-futures.png)、[美债 5Y](../../../t14_acceptance/screenshots/07-forecast-ust.png) |
| 研究组合 | 展示空白目标配置组合，0 条持仓，说明研究与真实持仓的区别和风险参数限制 | 仅验证空状态与门控；未宣称验证真实 DV01/CS01；[组合](../../../t14_acceptance/screenshots/09-empty-research-portfolio.png) |
| 策略 | 展示真实策略入口、未选择运行证据的状态；没有造策略版本或回测结果 | 生成/执行未在本轮演示成功；正式回测受阻；[入口](../../../t14_acceptance/screenshots/10-strategy-gate.png)、[证据空状态](../../../t14_acceptance/screenshots/11-strategy-empty-evidence.png) |
| 权限 | 管理员、普通用户、匿名分别读取接口；普通用户只能看到自己的空组合，匿名需登录 | 展示通过；[普通用户](../../../t14_acceptance/screenshots/13-permission-user.png)、[匿名](../../../t14_acceptance/screenshots/13-permission-anonymous.png) |
| 异步任务 | 查看排队任务；执行后打开详情、错误和时间线 | 界面错误传递通过，**业务执行失败**；[排队](../../../t14_acceptance/screenshots/12-task-queued.png)、[真实失败](../../../t14_acceptance/screenshots/15-task-failed.png) |
| 错误状态 | 请求不存在新闻得到真实 404；非法资产参数得到真实 422 | 展示通过，无接口假响应；[不存在新闻](../../../t14_acceptance/screenshots/14-error-not-found.png) |
| 用量与费用 | 打开 Token 监控，显示历史用量完整性未知、价格未配置和未核账 | 只读费用页通过；[费用追溯](../../../t14_acceptance/screenshots/16-token-audit.png) |
| 核心数据看板 | 旧 GET 会写持久化缓存，在本轮只读服务中真实返回 500，界面显示加载失败 | 本次只读展示限制；没有屏蔽或伪装为成功；[真实错误](../../../t14_acceptance/screenshots/16a-monitor-readonly-error.png) |

首次截图时展示进程从仓库根目录启动，导致 Tailwind 内容扫描路径不对；已改为从 `frontend` 启动并完整重做首轮 16 项截图。图册仅收录修正启动目录后的原始截图，旧预检图片另存于忽略目录；未为截图修改业务样式或业务数据。

## 真实接口与资格摘要

| 接口或只读数据 | 响应摘要 |
| --- | --- |
| `/sapi/research/market-data/status` | HTTP 200；`state=not_configured`、`configured=false`、不要求定时更新 |
| `/sapi/research/market-data/observations?mode=snapshot` | HTTP 200；40 条观测，16 个标的；正式训练资格 0 |
| `/sapi/research/{asset}/performance` | 四资产接口 HTTP 200；按各自指标、单位、窗口和 `quality_status` 返回，未合并成策略 PnL |
| P2 current（全库计数） | 41 条当前影响；展示关联选择近期真实新闻，保留原始 `instrument_id` 和证据 |
| P3 application | 8 条，覆盖四资产；全部仅 `research_eligible=1`，validation/forecast/strategy 均为 0 |
| P4 evaluation | 8 条全部 `insufficient_samples`；不把不足统计写成零收益或准确率 |
| `/sapi/forecast/capabilities` | HTTP 200；240 个登记目标，96 个 `engineering_only`、144 个 `blocked`；方向 48 个，即 16 标的 × 1D/5D/20D |
| `/sapi/forecast/research-history` | HTTP 200；240 个已有版本，96 个 `insufficient_samples`、144 个 `target_not_enabled`；未训练新模型 |
| `/sapi/research/portfolios/:id` | 管理员自身空组合 HTTP 200、positions=0；普通用户/匿名读取该组合为 404 |
| `/sapi/research/strategies/capabilities` | HTTP 200；登记 10 个能力，正式回测开放数为 0 |
| `/sapi/research/strategies/preflight` | 真实只读能力预检 POST，HTTP 200；`allowed=false`、`business_status=capability_rejected`，没有启动生成或回测 |
| 管理员用户接口 | 管理员 200；普通用户和匿名均 403；没有在截图中展示实际用户清单 |
| `/sapi/dashboard/usage/audit` | HTTP 200；36 条历史记录均 `legacy_unverified`，账单金额已知数为 0 |

全部接口摘要保存在图册旁的 JSON；它们只含状态、计数、来源和资格，不含新闻全文、提示词、认证凭据或持仓明细。

## 新发现的真实异步失败

任务范围为 **2026-12-12**，已从真实新闻表确认当天为 0 条。首次直接调用真实新闻总结服务时抛错；仅恢复本轮精确任务的已过期租约后显式重试，再由真实 `AITaskDispatcher._execute` 执行一次，重复得到相同错误。没有启动全局任务轮询器或生产批处理。

真实状态为 `pending → running → failed`，最终执行记录 371 为 failed；错误内容为 **`'Query' object has no attribute 'split'`**。定位到 `backend/news_summary/service.py:106` 直接调用 `backend/routers/news.py:get_news`，未显式传入 `keyword`，普通 Python 调用取得 FastAPI 的 `Query` 默认对象，随后在 `news.py:334` 执行 `.split()` 出错。需要修复服务层的查询复用，并补真实 dispatcher 空新闻路径的集成回归；本轮 T14 不修业务代码。

当前没有卡住任务，错误已真实传到任务详情；这证明错误传递工作，不能据此把新闻总结业务执行记为通过。没有任何 LLM 请求或费用。

## 测试库新增、更新及清理

| 阶段 | 表数 | 总行数 |
| --- | ---: | ---: |
| 展示前 | 94 | 911 |
| 临时账号、空组合和任务准备后 | 94 | 919 |
| 两次实际执行记录及事件产生后 | 94 | 924 |
| 清理后只读复核 | 94 | 911 |

本轮实际新增 13 行：users 3、research_portfolios 2、research_portfolio_profiles 2、daily_news_summary_tasks 1、task_runs 2、task_events 3。未新增金融观测、持仓、策略、模型结果或回测结果。

更新范围仅限本轮新建的 2 个登录账号（协议确认）、1 个领域任务和 2 个执行记录，共 5 个记录对象；任务经历多次状态更新，此数不是 SQL 累计受影响行数。原有 911 行没有写入路径；网站事务为只读，独立写脚本均限定本轮唯一账号、组合和任务 ID。

本轮临时 13 行及级联记录已清理。最终逐表计数与基线一致，来源因子资格标记未变，活跃任务为 0；历史 LLM 日志仍为 36 行。自增序列因真实创建与清理自然前进，不声称数据库字节完全未变。没有删历史任务或重建库。

展示服务及构建子进程已停止，8013/5180 无监听；临时 JWT/账号密码文件已删除。14 份日志/文本及 28 个公开验收文件扫描未发现凭据；24 张图像哈希一致，六个冻结新闻组件与 HEAD 一致。离线图册的图片显示、分类筛选及零远程请求检查通过。

## DeepSeek、Token 与费用

本轮 DeepSeek 和其他模型请求 **0**，输入/输出 Token **0/0**，模型时延不适用，新增模型费用 **CNY 0**；Dream 和其他付费服务调用为 0。

复用的历史记录为 36 次、输入 89,033 Token、输出 12,973 Token，共 102,006 Token。31 条缺 request_id，全部没有新审计快照或供应商账单，保持未知/未核账。原 T07/T08 摘要估算分别为 CNY 0.181582、0.067994；T03 金额未核定。这些不是本轮费用，也不能相加称为完整实付账单。

## 验收状态与停止边界

- [x] 展示真实测试网站、关键交互、24 张截图和接口摘要。
- [x] 展示四资产、样本不足、客户接口未配置、权限和真实错误状态。
- [x] 公布临时数据增量、更新范围、模型费用并完成逐表清理核验。
- [ ] 新闻总结真实异步执行通过：当前失败，建议列为发布阻断并先修复。
- [ ] T13 完整 30 分钟稳定性复验：此前由用户在约 20 分钟时停止，仍未完成，未降低原门槛。
- [ ] 历史供应商账单核对：证据不足，仍未核账。
- [ ] 用户认可测试效果并明确允许进入两个生产库：**等待用户明确意见**。

P4/P5 的正确拒绝、空白研究组合和 P7 正式回测受阻均已披露，不能被描述成正式业务能力已开放。SaaS 拓扑、完整 lifespan、多进程及生产容量不在本轮展示证明范围内。

本轮到此停止。未执行 T15、未生成生产迁移或交付包、未连接任何生产库。即使用户认可展示，后续生产实际写入仍须按总计划另行核验与批准。

**请确认：是否认可本次测试效果，并明确允许进入大前台和京东云 SaaS 两个生产库？** 当前建议先修复上述真实异步错误后再批准生产放行；未收到明确的“可以进入生产”前，不进入 T15。
