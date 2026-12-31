# 自动化回归与生产诊断

按用户确认保留自动化测试和 CI。演示启动器、独立小样本验证、测试快照导入/生成和测试任务恢复脚本已删除，不再提供 `start-demo.ps1` 等人工测试库入口。历史原件见[归档说明](archive/README.md)。

## 自动化回归

```powershell
uv run --no-sync ruff check backend tests scripts
uv run --no-sync pytest -m "not slow and not integration"
cd frontend
npm run typecheck
npm run test
npm run build
```

数据库集成测试仍在 `tests/integration/`，浏览器回归仍在 `frontend/e2e/`。只有显式声明以 `_test` 结尾的 `MYSQL_TEST_DATABASE` 并核验端点后，才运行数据库测试。CI 使用任务内临时 MySQL 容器，不重建京东云或大前台保留的共享测试库。

## CI 必需工具

| 文件 | 自动化用途 |
| --- | --- |
| `scripts/check_diff_coverage.py` | PR 增量覆盖率门禁 |
| `scripts/migrate_test_db.py` | 在 CI 隔离 MySQL 中准备权威测试结构 |
| `scripts/mock_llm_server.py` | 确定性假模型，避免测试调用真实供应商 |
| `scripts/run_e2e_backend.py` | 校验 `_test` 目标后启动 Playwright 测试后端 |
| `scripts/news_pipeline_fixture.py` | 浏览器整链测试独占夹具的建立与清理 |
| `scripts/export_multi_asset_handoff.py`、`scripts/multi_asset_handoff_fixtures.py` | B06 接口契约与合成样例漂移检查 |

以上工具不会部署到服务器；生产载荷仅取 `scripts/deploy/`。CI、业务回归与当前网页不依赖已移除的独立样本 CLI。删除入口不放宽 P2/P3、事件研究、预测或策略的业务资格门槛。

## 研究计划验证

`scripts/run_research_plan.py` 继续用于自动化回归及隔离测试库中的研究计划核验。它不属于已退出的固定样本演示工具，不随服务器部署。事件研究与预测资格使用同一份 `StudyPlan`：

| 字段 | 要求 |
| --- | --- |
| `application_ids` | 明确列出的 P3 应用，最多 32 项；不默认扫描新闻池 |
| `validation_cutoff_at` | 带时区的冻结截止点 |
| `expected_server_uuid` | 预期测试实例身份，执行时重新核验 |
| `snapshot_key` | 明确的行情快照及来源版本 |
| `calendars` | 各资产独立当地交易日历、估值时刻及来源依据 |

连接使用显式进程环境；`MYSQL_DATABASE` 和 `MYSQL_TEST_DATABASE` 必须明确指向同一已核验的隔离 `*_test` 库。即使只读预览也拒绝生产库；不在保留的共享测试库上自动重建结构。计划、输出和连接凭据由维护者本地管理，不提交 Git。

```powershell
# 使用自己准备的本地计划；默认只读，不调用模型或启动后台任务。
uv run python scripts/run_research_plan.py event-study --plan .codex_tmp/plan.json --output .codex_tmp/study-preview.json
uv run python scripts/run_research_plan.py event-study --plan .codex_tmp/plan.json --output .codex_tmp/study-result.json --execute
# 先执行并保存同计划的事件研究，再核验预测资格。
uv run python scripts/run_research_plan.py forecast-admission --plan .codex_tmp/plan.json --output .codex_tmp/admission-preview.json
uv run python scripts/run_research_plan.py forecast-admission --plan .codex_tmp/plan.json --output .codex_tmp/admission-result.json --execute
```

只有显式 `--execute` 才持久化结果；来源、审核或 P4 指纹变化时拒绝，不通过扩大新闻范围、降低样本门槛或重写既有版本取得资格。业务口径见[事件研究](research-capabilities.md#事件研究)和[预测资格](research-capabilities.md#预测资格)。

```powershell
uv run pytest tests/unit/research/test_event_study.py tests/unit/research/test_event_study_repository.py tests/unit/research/test_research_plan_cli.py
# 仅在确认隔离测试目标后另行运行：
uv run pytest tests/integration/test_event_study_db.py
```

## 生产维护工具

`scripts/export_prod_schema.py` 只读导出和比较目标结构；`scripts/audit_database_release_readiness.py` 按明确库名及服务器 UUID 读取结构、行数和队列状态。显式进程环境优先于 env 文件，生产审计需传入 `--production-readonly`，输出只是证据，不代表发布批准。测试库专用阶段汇总及明细参数已移除。

独立模型连通性测试脚本已一并删除；生产使用既有模型配置与业务调用链，自动化测试使用 mock 服务。

生产代码、镜像及前端发布使用现有部署入口，见[统一部署指南](../DOCKER_DEPLOY.md)。当前网页的分析、事件研究、预测、组合和策略继续使用领域服务与现有 API，不通过独立测试脚本执行。
