# 清理变更明细

本文件按合并主分支后的 PR 差异整理，包含具体文件名和处理原因；PR 正文仅描述改动类型。
数据库备份、个人配置、验证日志、完整快照及未脱敏运维证据均不在本提交中。
数据库维护是已完成的授权操作，PR 不携带自动执行删除的脚本。

## 范围概览

| 类别 | 数量 |
| --- | --- |
| 删除废弃代码、独立工具、专用测试及重复演示材料 | 23 |
| 历史说明脱敏并迁移 | 37 |
| 原始运维证据仅保留私有归档 | 83 |
| 修改现有文件 | 19 |
| 新增维护文档（含本文件） | 10 |

## 删除的文件

| 文件名 | 作用与删除原因 |
| --- | --- |
| `config/factor_pipeline.example.json` | 已删除独立样本 CLI 的配置示例，不是生产配置。 |
| `config/p2_batch.example.json` | 已删除独立样本 CLI 的配置示例，不是生产配置。 |
| `docs/management_demo.md` | 已退出演示的说明或截图，原件只保存在私有归档。 |
| `docs/management_demo/four-asset-commentary.png` | 已退出演示的说明或截图，原件只保存在私有归档。 |
| `docs/management_demo/market-commentary.png` | 已退出演示的说明或截图，原件只保存在私有归档。 |
| `docs/management_demo/market-source.png` | 已退出演示的说明或截图，原件只保存在私有归档。 |
| `docs/management_demo/news-four-assets.png` | 已退出演示的说明或截图，原件只保存在私有归档。 |
| `docs/management_demo/verification.json` | 已退出演示的说明或截图，原件只保存在私有归档。 |
| `docs/多资产投研/T13_P8全链路与非功能验证报告_2026-12-17.md` | 重复历史报告副本；保留合并后的脱敏说明。 |
| `docs/多资产投研/T13_剩余问题修复与复验交接报告_2026-12-18.md` | 重复历史报告副本；保留合并后的脱敏说明。 |
| `docs/多资产投研/T14_测试效果验收清单_2026-12-18.md` | 重复历史报告副本；保留合并后的脱敏说明。 |
| `frontend/src/api/homeLayout.ts` | 没有调用方的服务端布局客户端；当前首页的本地布局继续保留。 |
| `frontend/src/api/mcp.ts` | 没有调用方的飞书连接客户端；后端已接入能力保留。 |
| `frontend/src/features/monitor/components/DeptOverviewPanel.tsx` | 未挂载的旧部门监控面板。 |
| `frontend/src/features/monitor/components/MyUsagePanel.tsx` | 已撤下页签对应的旧个人使用面板。 |
| `scripts/demo_process_lifetime.py` | 已退出演示入口的 Windows 进程生命周期辅助。 |
| `scripts/generate_market_commentary.py` | 测试行情快照的独立模型解读生成入口。 |
| `scripts/import_market_validation.py` | 独立测试行情快照导入入口。 |
| `scripts/run_test_demo.py` | 固定测试环境的前后端演示启动器。 |
| `start-demo.ps1` | 测试库演示的一键启动入口。 |
| `tests/unit/test_demo_process_lifetime.py` | 仅服务已删除演示、独立 CLI 或历史恢复工具的专用测试；业务回归继续保留。 |
| `tests/unit/test_test_demo_node.py` | 仅服务已删除演示、独立 CLI 或历史恢复工具的专用测试；业务回归继续保留。 |
| `tests/unit/test_test_demo_ports.py` | 仅服务已删除演示、独立 CLI 或历史恢复工具的专用测试；业务回归继续保留。 |

## 脱敏后迁移的历史说明

只提交脱敏说明；未经改写的原件和完整证据仍在私有归档。

| 原文件名 | 新文件名 |
| --- | --- |
| `docs/T04_batch_runner.md` | `docs/archive/2026-12/docs/T04_batch_runner.md` |
| `docs/T05_customer_market_data.md` | `docs/archive/2026-12/docs/T05_customer_market_data.md` |
| `docs/T07_p2_sample_batch.md` | `docs/archive/2026-12/docs/T07_p2_sample_batch.md` |
| `docs/T08_factor_pipeline.md` | `docs/archive/2026-12/docs/T08_factor_pipeline.md` |
| `docs/T09_event_study.md` | `docs/archive/2026-12/docs/T09_event_study.md` |
| `docs/T10_forecast_admission.md` | `docs/archive/2026-12/docs/T10_forecast_admission.md` |
| `docs/T11_portfolio_risk_qualification.md` | `docs/archive/2026-12/docs/T11_portfolio_risk_qualification.md` |
| `docs/T12_strategy_execution_gates.md` | `docs/archive/2026-12/docs/T12_strategy_execution_gates.md` |
| `docs/T13_remaining_fixes.md` | `docs/archive/2026-12/docs/T13_remaining_fixes.md` |
| `docs/T13_runtime_validation.md` | `docs/archive/2026-12/docs/T13_runtime_validation.md` |
| `docs/T14_acceptance.md` | `docs/archive/2026-12/docs/T14_acceptance.md` |
| `docs/t15_delivery/bigfrontend/deploy_runbook.md` | `docs/archive/2026-12/docs/t15_delivery/bigfrontend/deploy_runbook.md` |
| `docs/t15_delivery/optional_cron_template.md` | `docs/archive/2026-12/docs/t15_delivery/optional_cron_template.md` |
| `docs/t15_delivery/saas/deploy_runbook.md` | `docs/archive/2026-12/docs/t15_delivery/saas/deploy_runbook.md` |
| `docs/四资产分析管线分阶段开发计划.md` | `docs/archive/2026-12/docs/四资产分析管线分阶段开发计划.md` |
| `docs/多资产投研/T01_四个MySQL应用库只读审计报告_2026-12-14.md` | `docs/archive/2026-12/docs/多资产投研/T01_四个MySQL应用库只读审计报告_2026-12-14.md` |
| `docs/多资产投研/T02_两个测试库重建与验证报告_2026-12-14.md` | `docs/archive/2026-12/docs/多资产投研/T02_两个测试库重建与验证报告_2026-12-14.md` |
| `docs/多资产投研/T03_P7回归修复补充报告_2026-12-15.md` | `docs/archive/2026-12/docs/多资产投研/T03_P7回归修复补充报告_2026-12-15.md` |
| `docs/多资产投研/T03_两个测试库回归与真实样本报告_2026-12-14.md` | `docs/archive/2026-12/docs/多资产投研/T03_两个测试库回归与真实样本报告_2026-12-14.md` |
| `docs/多资产投研/T06_DeepSeek代表性样本计划与费用评估_2026-12-15.md` | `docs/archive/2026-12/docs/多资产投研/T06_DeepSeek代表性样本计划与费用评估_2026-12-15.md` |
| `docs/多资产投研/T07_P2四资产代表性样本验证报告_2026-12-15.md` | `docs/archive/2026-12/docs/多资产投研/T07_P2四资产代表性样本验证报告_2026-12-15.md` |
| `docs/多资产投研/T08_P3真因子流水线验证报告_2026-12-15.md` | `docs/archive/2026-12/docs/多资产投研/T08_P3真因子流水线验证报告_2026-12-15.md` |
| `docs/多资产投研/T09_P4真实事件研究验证报告_2026-12-15.md` | `docs/archive/2026-12/docs/多资产投研/T09_P4真实事件研究验证报告_2026-12-15.md` |
| `docs/多资产投研/T10_P5四资产多期限预测资格验证报告_2026-12-17.md` | `docs/archive/2026-12/docs/多资产投研/T10_P5四资产多期限预测资格验证报告_2026-12-17.md` |
| `docs/多资产投研/T11_P6组合和风险资格验证报告_2026-12-17.md` | `docs/archive/2026-12/docs/多资产投研/T11_P6组合和风险资格验证报告_2026-12-17.md` |
| `docs/多资产投研/T12_P7策略沙箱和回测门控验证报告_2026-12-17.md` | `docs/archive/2026-12/docs/多资产投研/T12_P7策略沙箱和回测门控验证报告_2026-12-17.md` |
| `docs/多资产投研/T15_双环境平台交付包与DryRun报告_2026-12-18.md` | `docs/archive/2026-12/docs/多资产投研/T15_双环境平台交付包与DryRun报告_2026-12-18.md` |
| `docs/多资产投研/t16_jdcloud_final_20261222/README.md` | `docs/archive/2026-12/docs/多资产投研/t16_jdcloud_final_20261222/README.md` |
| `docs/多资产投研/t16_mysql57_same_version_20261222/README.md` | `docs/archive/2026-12/docs/多资产投研/t16_mysql57_same_version_20261222/README.md` |
| `docs/开发规范化.md` | `docs/archive/2026-12/docs/开发规范化.md` |
| `docs/更新跳板机前端.md` | `docs/archive/2026-12/docs/更新跳板机前端.md` |
| `docs/本地合并记录_20261229.md` | `docs/archive/2026-12/docs/本地合并记录_20261229.md` |
| `docs/第三阶段_多资产综合研判开发文档.md` | `docs/archive/2026-12/docs/第三阶段_多资产综合研判开发文档.md` |
| `docs/第二阶段_P3多资产因子接入开发文档.md` | `docs/archive/2026-12/docs/第二阶段_P3多资产因子接入开发文档.md` |
| `docs/第五阶段_完整管线联调回归测试及部署准备开发文档.md` | `docs/archive/2026-12/docs/第五阶段_完整管线联调回归测试及部署准备开发文档.md` |
| `docs/第四阶段_新闻重要性评分及数据读取开发文档.md` | `docs/archive/2026-12/docs/第四阶段_新闻重要性评分及数据读取开发文档.md` |
| `docs/部署与定时任务指南.md` | `docs/archive/2026-12/docs/部署与定时任务指南.md` |

## 不提交的原始运维证据

以下旧文件从运行仓库退出。它们不是新的数据库迁移，不随 PR 重新发布；原件和校验清单只在本机私有归档中保留。

| 原文件名 | 处理 |
| --- | --- |
| `docs/t15_delivery/bigfrontend/01_precheck_readonly.sql` | 原始配置或验证证据，仅私有归档 |
| `docs/t15_delivery/bigfrontend/02_migrate_incremental.sql` | 原始配置或验证证据，仅私有归档 |
| `docs/t15_delivery/bigfrontend/03_rollback.sql` | 原始配置或验证证据，仅私有归档 |
| `docs/t15_delivery/bigfrontend/04_postcheck_readonly.sql` | 原始配置或验证证据，仅私有归档 |
| `docs/t15_delivery/bigfrontend/env_delta.example` | 原始配置或验证证据，仅私有归档 |
| `docs/t15_delivery/dry_run_report.json` | 原始配置或验证证据，仅私有归档 |
| `docs/t15_delivery/saas/01_precheck_readonly.sql` | 原始配置或验证证据，仅私有归档 |
| `docs/t15_delivery/saas/02_migrate_incremental.sql` | 原始配置或验证证据，仅私有归档 |
| `docs/t15_delivery/saas/03_rollback.sql` | 原始配置或验证证据，仅私有归档 |
| `docs/t15_delivery/saas/04_postcheck_readonly.sql` | 原始配置或验证证据，仅私有归档 |
| `docs/t15_delivery/saas/env_delta.example` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/release_gate_20261222/cleanup.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/release_gate_20261222/integration.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/release_gate_20261222/migration.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/release_gate_20261222/postchecks.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/release_gate_20261222/soak.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/release_gate_20261222/verification.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/release_readiness_20261221/bigfrontend.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/release_readiness_20261221/openapi-review.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/release_readiness_20261221/production_observation.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/release_readiness_20261221/readonly_routes.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/release_readiness_20261221/test.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/release_readiness_20261221/verification.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_execution_20261222/execution-result.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/backup-result.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/candidate-freeze.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/candidate-runtime-comparison.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/compatibility-source-comparison.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/compose-plan-validation.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/deploy.override.yml` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/evidence-sha256.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/filelock-wheel.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/final-database-readonly.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/final-live-status.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/frozen-runtime-comparison.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/host-inventory.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/isolated-validation.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/mcp-runtime-comparison.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/preparation-validation-summary.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_jdcloud_final_20261222/rollback.override.yml` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/audit.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/frozen-sql-static.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/isolated-schema-compatibility.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/maintenance-connectivity.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/maintenance-routes.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/maintenance-wlan-probe.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/readonly-routes.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/restore-cleanup.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/restored-structure.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/runtime-compatibility.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/schema-degradation.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/structure-vs-documented8.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_20261222/verification.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/agreement-boundary.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/boot.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/cleanup.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/environment.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/evidence-sha256.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/integration-source-validation.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/integration.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/loaded-image.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/maintenance-route-cleanup.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/maintenance-route-status.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/migration.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/post-soak.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/private-storage.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/restore-command.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/restore-structure.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/restore-summary.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/runtime-validation.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/shutdown.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/soak.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/source-file-sha256.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_mysql57_same_version_20261222/test-summary.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_preparation_20261222/backup-restore-summary.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_preparation_20261222/bigfrontend-restore-cleanup.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_preparation_20261222/bigfrontend-restored-structure.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_preparation_20261222/final-production-readonly.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_preparation_20261222/production-structure-comparison.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_preparation_20261222/recovery-tools-manifest.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_preparation_20261222/release-manifest.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_preparation_20261222/saas-restore-cleanup.json` | 原始配置或验证证据，仅私有归档 |
| `docs/多资产投研/t16_preparation_20261222/saas-restored-structure.json` | 原始配置或验证证据，仅私有归档 |

## 修改的现有文件

| 文件名 | 变化 |
| --- | --- |
| `.env.example` | 统一数据库密码示例占位符。 |
| `.gitignore` | 补充个人配置和私有维护归档的忽略规则。 |
| `AGENTS.md` | 整合开发规约，明确保留自动化测试/CI和两套原始共享测试库。 |
| `DOCKER_DEPLOY.md` | 统一部署、静态前端和定时任务说明，移除明文凭据及运维实例细节。 |
| `README.md` | 修正依赖和启动说明，统一文档入口，移除旧明文连接示例。 |
| `docs/screenshots/four-asset-pipeline-pr/README.md` | 修正文档整合后的引用、导航或脱敏内容。 |
| `docs/多资产投研/B06/INTEGRATION.md` | 修正文档整合后的引用、导航或脱敏内容。 |
| `docs/多资产投研/B06/README.md` | 修正文档整合后的引用、导航或脱敏内容。 |
| `docs/多资产投研/B06/VERIFICATION.md` | 修正文档整合后的引用、导航或脱敏内容。 |
| `docs/服务器环境与数据库操作规范.md` | 记录两套共享测试库的保留规则，使用私有配置核验身份并移除明文凭据。 |
| `docs/第五阶段_验收报告与发布准备清单.md` | 修正文档整合后的引用、导航或脱敏内容。 |
| `docs/首页一页式总览设计.md` | 修正首页样式文件链接。 |
| `frontend/e2e/tests/p5-forecast.spec.ts` | 补充四资产三期限深链刷新及只读断言，修正旧文案定位并检查旧报告不会串资产。 |
| `frontend/e2e/tests/p8-research-context.spec.ts` | 补充接口失败、无业务写请求及无页面异常的回归。 |
| `frontend/src/features/auth/CommercialProtection.test.tsx` | 等待原生对话框控件可访问后再交互，消除协议重签测试的异步时序不稳定；不改产品逻辑。 |
| `scripts/README.md` | 列明继续保留的生产维护及 CI 工具，删除过时入口说明。 |
| `scripts/audit_database_release_readiness.py` | 保留生产只读审计，扩展实际队列覆盖并支持结果类型序列化；不保留测试专用明细。 |
| `tests/unit/test_database_release_readiness.py` | 验证显式进程环境优先于配置文件。 |
| `tests/unit/test_market_commentary.py` | 仅移除演示启动与独立生成器的断言，行情解读业务回归保留。 |

## 新增维护文档

| 文件名 | 用途 |
| --- | --- |
| `docs/README.md` | 当前维护文档的统一导航。 |
| `docs/architecture.md` | 四资产自动管线的当前架构和维护入口。 |
| `docs/archive/README.md` | 脱敏历史说明与不入库私有原件的索引。 |
| `docs/cleanup-20261230.md` | 最终清理范围、数据库维护事实及验证边界。 |
| `docs/cleanup-change-manifest.md` | 本逐文件清单，供 PR 审阅。 |
| `docs/interfaces.md` | 整合原分散的 B01–B05 接口契约。 |
| `docs/market-data.md` | 正式行情和客户来源接入说明。 |
| `docs/release-checklist.md` | 当前发布、验证和恢复检查。 |
| `docs/research-capabilities.md` | 预测、组合和策略能力与业务门控说明。 |
| `docs/validation-tools.md` | 自动化回归及生产维护入口，明确 CI 必需工具。 |

## 自动化测试与 CI 保留范围

`tests/` 中的业务单元/集成测试、前端单元测试、`frontend/e2e/` 和 `.github/workflows/ci.yml` 继续保留。
下列非生产脚本属于自动化回归的必要依赖，按用户确认保留且不进入服务器部署包：

- `scripts/check_diff_coverage.py`
- `scripts/migrate_test_db.py`
- `scripts/mock_llm_server.py`
- `scripts/run_e2e_backend.py`
- `scripts/news_pipeline_fixture.py`
- `scripts/export_multi_asset_handoff.py`
- `scripts/multi_asset_handoff_fixtures.py`

生产运维脚本目录 `scripts/deploy/`、现有发布入口、数据库权威结构、增量迁移和依赖锁文件继续保留。

## 验证与提交检查

- 最终后端快速回归：1,799 项通过；共享库上的集成测试不在本次提交准备中运行。
- 前端类型检查、421 项单元测试和生产构建通过；Ruff 和空白检查通过。
- 此前隔离数据库与关键浏览器回归的范围和限制见 `docs/cleanup-20261230.md`。
- 实际暂存文件清单检查、私有凭据精确匹配和通用敏感模式检查通过；Gitleaks 8.24.3 扫描未发现泄露。本地配置、备份与机器专属路径不提交。
- 文档链接只指向仓库内文件或公开资源；不依赖维护者电脑上的私有目录。

## 后续开发过程文档收敛

本节记录清理 PR 合并后的后续收敛。上文迁移表保留首次整理时的路径记录，不再表示这些阶段文档仍存在。当前替代入口为[开发与验收历史总结](archive/development-summary.md)、[研究能力](research-capabilities.md)和[研究计划验证](validation-tools.md#研究计划验证)。

删除 23 份 T 编号文档、3 份旧交付说明、2 份执行证据目录说明，以及包含 24 张截图在内的 27 份离线验收材料，共 55 份、4,318,393 字节。原件全部先归档，再逐文件核验大小与 SHA-256；仓库不保留重复备份。现有冻结候选、自动化测试和 CI 未改动。

本轮新增和修改的文档：

| 文件名 | 处理内容 |
| --- | --- |
| `docs/archive/development-summary.md` | 唯一新增的历史总结，合并阶段结论、真实失败、未完成复验及账单限制。 |
| `docs/README.md` | 文档首页直接链接历史总结。 |
| `docs/archive/README.md` | 归档索引改用总结入口，说明原件的私有保留边界。 |
| `docs/cleanup-20261230.md` | 补充后续文档收敛结果。 |
| `docs/cleanup-change-manifest.md` | 本文件，记录完整删除和修改文件名。 |
| `docs/market-data.md` | 数据接入维护入口替代旧阶段报告和 Cron 模板引用。 |
| `docs/release-checklist.md` | 发布检查不再引用旧交付目录。 |
| `docs/research-capabilities.md` | 承接事件研究、预测资格规则，并按当前代码纠正已退出的策略入口开关说明。 |
| `docs/validation-tools.md` | 承接仍在使用的研究计划命令、输入要求与测试入口。 |
| `scripts/README.md` | 两个研究计划子命令改指当前维护说明。 |
| `docs/多资产投研/多资产平台交付补齐审查与后续逐项提示词.md` | 数据接入证据引用改为当前说明和历史总结。 |
| `docs/archive/2026-12/docs/部署与定时任务指南.md` | 修正引用检查发现的旧标题锚点。 |
| `docs/服务器环境与数据库操作规范.md` | 修正测试库清理记录的旧标题锚点。 |

本地验证：158 个 Markdown 本地链接（含标题锚点）全部有效；55 份归档原件逐文件核验通过；54 项相关研究单元测试、Ruff 和接口交接一致性检查通过。差异仅涉及文档和离线展示材料，没有修改业务代码、测试、CI、SQL 或依赖；前端和数据库全套回归交由 PR 的原有 CI 执行。

| 删除文件名 | 作用与处理原因 |
| --- | --- |
| `docs/archive/2026-12/docs/T04_batch_runner.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/T05_customer_market_data.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/T07_p2_sample_batch.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/T08_factor_pipeline.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/T09_event_study.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/T10_forecast_admission.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/T11_portfolio_risk_qualification.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/T12_strategy_execution_gates.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/T13_remaining_fixes.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/T13_runtime_validation.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/T14_acceptance.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/t15_delivery/bigfrontend/deploy_runbook.md` | 旧交付手册或 Cron 模板；当前部署与发布指南已承接，不再保留过期执行命令。 |
| `docs/archive/2026-12/docs/t15_delivery/optional_cron_template.md` | 旧交付手册或 Cron 模板；当前部署与发布指南已承接，不再保留过期执行命令。 |
| `docs/archive/2026-12/docs/t15_delivery/saas/deploy_runbook.md` | 旧交付手册或 Cron 模板；当前部署与发布指南已承接，不再保留过期执行命令。 |
| `docs/archive/2026-12/docs/多资产投研/T01_四个MySQL应用库只读审计报告_2026-12-14.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/多资产投研/T02_两个测试库重建与验证报告_2026-12-14.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/多资产投研/T03_P7回归修复补充报告_2026-12-15.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/多资产投研/T03_两个测试库回归与真实样本报告_2026-12-14.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/多资产投研/T06_DeepSeek代表性样本计划与费用评估_2026-12-15.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/多资产投研/T07_P2四资产代表性样本验证报告_2026-12-15.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/多资产投研/T08_P3真因子流水线验证报告_2026-12-15.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/多资产投研/T09_P4真实事件研究验证报告_2026-12-15.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/多资产投研/T10_P5四资产多期限预测资格验证报告_2026-12-17.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/多资产投研/T11_P6组合和风险资格验证报告_2026-12-17.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/多资产投研/T12_P7策略沙箱和回测门控验证报告_2026-12-17.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/多资产投研/T15_双环境平台交付包与DryRun报告_2026-12-18.md` | 逐阶段开发、样本验证或验收报告；长期规则并入当前维护文档，历史结论并入单份总结。 |
| `docs/archive/2026-12/docs/多资产投研/t16_jdcloud_final_20261222/README.md` | 历史执行准备或同版本隔离证据目录说明；不能证明生产发布，结果边界并入历史总结。 |
| `docs/archive/2026-12/docs/多资产投研/t16_mysql57_same_version_20261222/README.md` | 历史执行准备或同版本隔离证据目录说明；不能证明生产发布，结果边界并入历史总结。 |
| `docs/t14_acceptance/api-summary.json` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/index.html` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/01-market-snapshot.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/02-news-list.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/03-impact-cgb.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/03-impact-credit.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/03-impact-futures.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/03-impact-ust.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/04-news-evidence.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/05-factor-applications.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/06-market-performance.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/07-forecast-cgb.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/07-forecast-credit.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/07-forecast-futures.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/07-forecast-ust.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/08-event-research.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/09-empty-research-portfolio.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/10-strategy-gate.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/11-strategy-empty-evidence.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/12-task-queued.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/13-permission-anonymous.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/13-permission-user.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/14-error-not-found.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/15-task-failed.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/16-token-audit.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/screenshots/16a-monitor-readonly-error.png` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
| `docs/t14_acceptance/verification.json` | 历史网站展示图册、截图或响应证明；原件已校验归档，关键失败与限制并入历史总结。 |
