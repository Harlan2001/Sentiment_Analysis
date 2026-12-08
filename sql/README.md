# sql/

此目录只保留**测试库 schema 的权威来源**：

- `schema_full.sql` —— 测试库的**权威结构快照**：以生产库只读导出为基线，并纳入已在
  测试库验证、但尚未获得生产迁移授权的分阶段结构。`scripts/migrate_test_db.py`
  据此重建 `Sentiment_analysis_test`；禁止将该含 `DROP TABLE` 的快照导入生产库。
- `039_chat_artifacts_and_research_cards.sql` —— 对话内嵌图表/多来源引用持久化字段（`workbench_messages.charts_json` / `citations_json`）及工作台研究卡归档表（`workbench_research_cards`）。

系统技能等业务数据由目标环境自行维护，不包含在结构快照中，也不再随本目录提供种子脚本。

其余历史结构迁移已合并进 `schema_full.sql` 并移除。需要升级既有环境时，应先对比目标库
与权威快照，单独审核并生成可执行的结构变更；不得直接将含 `DROP TABLE` 的全量快照导入
生产库。后续新增结构变更仍使用 `NNN_*.sql` 并同步快照，生产执行并重新导出后，可在后续
变更中清理已合并的迁移文件。

## 如何更新

生产 schema 演进后，在可信内网环境重新导出并提交：

```bash
uv run python scripts/export_prod_schema.py --db Sentiment_analysis --confirm-prod --output sql/schema_full.sql
git add sql/schema_full.sql && git commit -m "schema: 同步生产表结构"
```
