# sql/

此目录保留**测试库 schema 的权威来源**和仍需独立执行的系统技能数据脚本：

- `schema_full.sql` —— 测试库的**权威结构快照**：以生产库只读导出为基线，并纳入已在
  测试库验证、但尚未获得生产迁移授权的分阶段结构。`scripts/migrate_test_db.py`
  据此重建 `Sentiment_analysis_test`；禁止将该含 `DROP TABLE` 的快照导入生产库。
- `012_workbench_system_skills_v2.sql`、`013_workbench_system_skills_research_suite.sql`
  —— 8 个系统技能的初始化/升级数据脚本。结构快照不含业务数据，需要系统技能的
  环境应按编号顺序执行；`migrate_test_db.py` 只重建表结构，不会自动执行这两个脚本。
- `030_chat_attachments.sql` —— Agent 消息级文件附件结构迁移；部署前先审核并手工执行。
- `031_strategy_paper_skill.sql` —— “金融论文审阅”系统 Skill 种子；结构迁移后手工执行，
  用户还需在 Skills 页面启用。两者均不匹配后端启动时自动执行的 `*_workbench_*.sql`。
- `032_workbench_message_thinking.sql` —— 为 `workbench_messages` 增加 `thinking` 字段以持久化助手思维链（已同步至 `schema_full.sql`）；部署前需手工执行。
- `033_home_layout.sql` —— 新增账号级首页自由栅格布局表，保存双断点配置和乐观锁 revision；
  已同步结构快照。文件名刻意不匹配启动自动迁移 glob，部署前需审核并手工执行。
- `033_research_event_analysis.sql` —— P2 公共事件、证据、多资产影响及事件分析任务的增量结构；开发/测试库先执行，生产部署需另行审核，本阶段不自动上线。
- `034_research_event_impact_versioning.sql` —— 保留事件影响重跑历史，并以 `is_current` 明确当前版本。
- `035_research_factors.sql` —— P3 统一因子定义、版本化别名、事件映射、独立审核、
  生命周期、资产应用资格、历史有效性接入契约及轻量传导关系；已同步测试库权威快照，
  生产部署仍需单独审核和授权。开发测试库可运行 `scripts/apply_p3_test_migration.py` 增量应用。
- `036_research_forecast.sql` —— P5版本化数据集、测试/正式模型隔离、不可变预测版本和
  分类评价结构；当前仅允许开发/测试库执行，生产迁移与正式训练需分别审核授权。
  开发测试库使用`scripts/apply_p5_test_migration.py`，脚本强制数据库名以`_test`结尾。
- `037_p6_portfolio_risk.sql` —— P6 组合模式、多资产专业持仓、不可变组合版本、风险结果
  与情景定义/运行/结果结构；仅允许开发及测试数据库执行。为保护现有人民币债券组合及
  CSV 契约，本迁移使用增量 companion tables，不猜测迁移历史组合。结构已同步测试快照，
  不代表已执行生产迁移。
- `038_workbench_p6_monitoring.sql` —— P6 自选对象扩展、版本化监控规则、规则评估与去重/冷却提醒结构；
  仅允许开发及测试数据库执行，不包含交易、下单或任何下游自动操作。
- `039_chat_artifacts_and_research_cards.sql` —— 对话内嵌图表/多来源引用持久化字段（`workbench_messages.charts_json` / `citations_json`）及工作台研究卡归档表（`workbench_research_cards`）。
- 已合并进快照的历史结构迁移不再保留。后续新增结构迁移使用 `NNN_*.sql`，
  生产执行并重新导出 `schema_full.sql` 后，可在后续变更中清理已合并的迁移文件。

## 如何更新

生产 schema 演进后，在可信内网环境重新导出并提交：

```bash
uv run python scripts/export_prod_schema.py --db Sentiment_analysis --confirm-prod --output sql/schema_full.sql
git add sql/schema_full.sql && git commit -m "schema: 同步生产表结构"
```
