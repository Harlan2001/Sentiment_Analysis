# sql/

此目录保存**测试库 schema 的权威来源**，以及本地生成的生产库/测试库结构审阅快照：

- `schema_full.sql` —— 测试库的**权威结构快照**：以生产库只读导出为基线，包含分阶段开发结构；
  P3 自动管线新增结构的真实测试库验证尚待完成，尚未执行生产迁移。`scripts/migrate_test_db.py`
  据此重建 `Sentiment_analysis_test`；禁止将该含 `DROP TABLE` 的快照导入生产库。
- `prod/` —— `export_prod_schema.py` 默认生成的大前台/SaaS 生产 DDL、
  `Sentiment_analysis_test` 测试库 DDL 与三组两两差异报告，仅用于本地结构审阅和
  比对，不参与 `migrate_test_db.py` 的测试库重建；该目录已加入 `.gitignore`，
  避免把每次导出的 AUTO_INCREMENT 等噪声提交到仓库。
- `041_user_agreement_columns.sql` —— 为 `users` 表增量补充轻量化合规协议字段
  `agreement_version` 与 `agreement_accepted_at`（MySQL 5.7/8.0 幂等兼容），同步更新
  至 `schema_full.sql`。未迁移环境后端自动降级兼容，不会阻断登录。

系统技能等业务数据由目标环境自行维护，不包含在结构快照中，也不再随本目录提供种子脚本。

`043_p3_pipeline_tasks.sql` 为本轮 P3 增量迁移：新增 `research_factor_analysis_task`，并将
`research_factor_event` 的唯一键扩展到具体 P2 影响 ID。它不含费用字段或处理总量限制，
不包含业务数据删除。升级已有测试库时需明确核验 `_test` 目标；重建测试库使用更新后的
`schema_full.sql`，不必再重复执行该迁移。不能在后端启动时自动对生产库应用迁移。

`044_event_synthesis_tasks.sql` 新增 `research_event_synthesis_task`，同一张表保存独立综合研判
任务及结果，继续使用原 AI 队列、租约和执行日志。已有环境应先完成 `043`，再在显式核验的
测试库验证 `044` 和 P2/P3/综合研判联调；本地开发尚未执行这两项迁移。全量快照已包含新表，
重建专用测试库后无需重复执行增量迁移。新表是本版队列的启动前置条件，不自动创建生产表。

其余历史结构迁移已合并进 `schema_full.sql` 并移除。需要升级既有环境时，应先对比目标库
与权威快照，单独审核并生成可执行的结构变更；不得直接将含 `DROP TABLE` 的全量快照导入
生产库。后续新增结构变更仍使用 `NNN_*.sql` 并同步快照，生产执行并重新导出后，可在后续
变更中清理已合并的迁移文件。

## 如何对比两套生产库和测试库

在能访问相应内网 MySQL 的可信机器上，从仓库根目录运行（只读，必须显式确认）：

```bash
uv run python scripts/export_prod_schema.py --confirm-prod
```

脚本读取 `release/bigfrontend.env`、`release/Saas.env`（后者不存在时兼容
`release/saas.env`）和 `release/test.env`。测试库 env 需显式配置
`MYSQL_HOST/PORT/USER/PASSWORD`，并将 `MYSQL_DATABASE` 设为
`Sentiment_analysis_test`；该文件匹配 `.gitignore` 的 `*.env`，不要提交密码。
大前台和测试库默认直连；SaaS 如需跳板机，会自动读取被 `.gitignore` 忽略的
`release/schema_export.local.env` 中的
`SAAS_SSH_HOST/PORT/USER/PASSWORD/KEY_FILE`，也可用 `SAAS_SSH_*` 环境变量覆盖。
当前机器已能直连 SaaS 时加 `--no-saas-ssh`。生成：

- `sql/prod/schema_bigfrontend.sql`：大前台结构快照；
- `sql/prod/schema_saas.sql`：京东云 SaaS 结构快照；
- `sql/prod/schema_test.sql`：`Sentiment_analysis_test` 结构快照；
- `sql/prod/schema_diff_report.md`：大前台↔SaaS、大前台↔测试库、SaaS↔测试库
  三组比较的汇总和明细，包括仅单库存在的表，以及共同表的列、索引、外键、
  CHECK、分区和表选项差异。

只需要原有的双生产库比较时，加 `--skip-test-db`。默认即使存在差异也返回 0；
加 `--check` 后，任意一组存在差异时退出码为 1。可用 `--output-dir`、
`--bigfrontend-env`、`--saas-env`、`--test-env` 覆盖默认路径。快照含
`DROP TABLE`，只能用于结构审阅或重建测试库，禁止导入生产库。

## 如何更新测试库权威快照

只导出一个环境时，使用单库兼容模式。例如用大前台 env 更新 `schema_full.sql`：

```bash
uv run python scripts/export_prod_schema.py --confirm-prod \
  --env-file release/bigfrontend.env --output sql/schema_full.sql
git add sql/schema_full.sql && git commit -m "schema: 同步生产表结构"
```

也保留了旧的 `--db/--host/--port/--user/--password` 单库参数；未显式传
`--env-file` 或 `--output` 等单库参数时，默认执行上述三库导出与比较。
单库模式仍拒绝 `*_test` 库名；测试库只通过三库模式的专用 `--test-env` 目标导出。

## 2026-12-09 审计差异的处理口径

- **索引升降序**：`workbench_research_cards` 的 DESC/ASC 元数据差异不做物理重建。
  MySQL 5.7 会忽略 DESC，反向扫描普通复合索引即可满足当前排序；比较器在任一库为
  5.7 时忽略 A/D 方向，但两个 MySQL 8 环境之间仍会报告真实方向差异。
- **物理列顺序**：`workbench_skill_attachments` 的顺序差异来自历史 `011` 的不同
  执行方式，业务 SQL 均使用显式列名。比较器不再报告公共列顺序，避免为字面一致
  重建生产表。
- **遗留表**：两套生产均已不存在 `news_vectors`、checkpoint 等 14 张旧表；
  权威测试快照已移除这些表，向量存储只维护 Faiss 索引和 `id_map`。

第四阶段新闻重要性评分复用现有 `news_importance_score`，版本写为 `multi_asset_v2`，分组解释与来源保存在原 `signals_json`，没有新增 DDL 或迁移。前序 `043`、`044` 的测试库验证仍按原要求单独执行。
