# 四资产分析管线架构与维护

本页整合原第一至第四阶段设计。原始设计保留在[历史目录](archive/README.md)，用于对照实施记录；本页描述当前代码的维护入口。

## 自动分析的数据流

新闻入库后的爬虫触发进入 `backend/routers/pipeline.py`，P2 统一事件与四资产影响保存完成后，交给 P3 因子分析，P3 发布完成后交给独立综合研判任务，最后刷新新闻重要性和各读取投影。任务共用 `backend/task_execution/queue.py`、`dispatcher.py` 的排队、租约、心跳和重试机制；领域仓储保存各阶段结果。

| 阶段 | 实现入口 | 维护重点 |
| --- | --- | --- |
| P2 事件与四资产影响 | `backend/event_analysis/service.py`、`contracts.py`、`policy.py` | 同一事件的证据、版本及资产影响；自动分析新闻起点由 `NEWS_START` 定义 |
| P3 因子提取、复核与发布 | `backend/factor/pipeline.py`、`backend/repositories/factor_analysis_task_repository.py` | 使用 P2 current 上下文；独立审核和程序校验共同决定发布资格 |
| 综合研判 | `backend/analysis/synthesis.py`、`backend/repositories/event_synthesis_repository.py` | 冻结 P2/P3 输入，保留来源和冲突；同事务保存结果及任务终态 |
| 新闻重要性 | `backend/recommend/importance.py`、`backend/repositories/news_importance_repository.py` | `multi_asset_v2` 公式、资产分组解释、当前来源版本校验 |
| 统一读取 | `backend/repositories/news_research_repository.py`、`backend/routers/news.py`、`discover.py` | 列表筛选、排序、详情与榜单使用一致的有效结果 |

自动管线使用北京时间 `2026-11-22 00:00:00` 的新闻边界（以 `policy.py` 为准）。显式小样本验证工具的预算和清单约束不用于自动管线；自动路径没有累计处理条数或费用上限。旧 `news-auto` 状态端点仍保留停用提示，不控制当前队列；旧轮询器的独立预算仓储及策略已清理。

## 幂等、版本和故障恢复

任务保存输入指纹、领域 ID 和执行租约；输入变更使旧版本失效，不能把旧 P2/P3 或旧评分冒充当前结果。失败后沿现有任务中心和领域重试接口恢复，执行前重新核验来源；不得跳过审核或直接修改任务终态制造成功。

P3 与综合研判分别记录任务和结果，单阶段重试不应重跑已经完成且来源未变的上游阶段。综合结果与成功终态须在同一事务提交，避免结果已保存但任务仍等待重跑。

## 结构与部署边界

`sql/schema_full.sql` 是测试库重建的权威结构。已有环境升级须分别审核 `043_p3_pipeline_tasks.sql` 和 `044_event_synthesis_tasks.sql`；不能把含 DROP 的全量快照作为生产升级脚本。版本、部署和恢复检查见[发布清单](release-checklist.md)。

服务器运维脚本只来自 `scripts/deploy/`；`scripts/` 根目录的开发、诊断和验证工具不下发。前端继续使用现有新闻、因子和市场页面，不另建一套长期数据链路。

## 验证入口

普通回归覆盖自动接力、重复触发、版本过期、租约失败与当前读取。真实数据库的自动整链及迁移测试位于 `tests/integration/test_news_pipeline_e2e_db.py`、`test_news_pipeline_migrations_db.py`、`test_news_pipeline_read_scale_db.py`。浏览器套件位于 `frontend/e2e/tests/`，使用 mock LLM。具体命令见[验证工具指南](validation-tools.md)。
