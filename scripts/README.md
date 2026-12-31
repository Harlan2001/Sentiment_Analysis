# scripts 目录约定

按运行位置和部署边界分类。一次性验收记录保存在 `docs/`，这里列出仍在使用的工具。

## 1. `scripts/` 根目录：开发、CI 与构建机工具

这里的文件不会进入服务器部署包。

| 文件 | 用途 |
| --- | --- |
| `check_diff_coverage.py` | CI 增量覆盖率检查 |
| `migrate_test_db.py` | 重建集成测试/E2E 测试库 |
| `mock_llm_server.py` | 本地及 CI 的 mock LLM |
| `run_e2e_backend.py` | Playwright 后端启动与测试环境防护 |
| `news_pipeline_fixture.py` | Playwright 新闻管线用例的测试数据准备和清理 |
| `run_research_plan.py` | 用同一份研究计划在测试库做事件研究或预测资格核验 |
| `export_multi_asset_handoff.py`、`multi_asset_handoff_fixtures.py` | 从实际路由生成和校验多资产接口文档、离线样例与错误响应 |
| `audit_database_release_readiness.py` | 对照完整库表结构，只读检查目标库、服务器身份与队列状态 |
| `export_prod_schema.py` | 在可信内网只读导出大前台/SaaS 生产库和 `Sentiment_analysis_test`，生成三组两两比较报告；SaaS 支持经 SSH 跳板机连接，属于开发维护工具 |
| `deploy_backend_code.sh` | 构建机后端代码部署入口 |
| `deploy-backend-image.sh` | 构建机后端镜像部署入口 |
| `deploy_frontend.sh` | 构建机前端镜像部署入口 |
| `deploy_saas_frontend.sh` | SaaS 独立静态前端发布入口 |
| `deploy_common.sh` | 三个部署入口共用的目标预检、配置打包、传输与远端安装函数库（由入口 source） |

### 常用开发验证

在仓库根目录执行。集成测试应先显式指定并核实 `*_test` 测试库。

```bash
uv run pytest tests/unit/test_event_batch.py tests/unit/research/test_research_plan_cli.py
uv run pytest tests/integration/test_event_batch_db.py tests/integration/test_factor_pipeline_db.py
uv run python -m scripts.export_multi_asset_handoff --check
```

研究计划入口默认只读，显式加 `--execute` 才会写入测试库。两个子命令使用同一份计划，核验预测资格时需要已保存的事件研究结果。详见[研究计划验证](../docs/validation-tools.md#研究计划验证)、[事件研究](../docs/research-capabilities.md#事件研究)和[预测资格](../docs/research-capabilities.md#预测资格)。

## 2. `scripts/deploy/`：服务器部署包源目录

这个目录会被三个部署入口通过 `deploy_common.sh` **整体复制**到部署包，
不维护额外的生产文件白名单。需要随服务器发布的脚本必须放在这里；只用于开发或 CI
的脚本不得放入。

目录内容在服务器上展开为：

| 环境 | 部署后的脚本目录 |
| --- | --- |
| 大前台 | `/opt/sentiment/scripts/` |
| SaaS | `/data/sentiment/scripts/` |

### 共用运维 Python 脚本

- `recompute_news_importance.py`：新闻重要性分全量/窗口回算。
- `run_factor_backtest.py`：因子事件研究批量回算。
- `backfill_futures_position.py`：国债期货历史持仓回填。
- `macro/import_macro_data.py`：宏观指标 CSV 导入。

开发环境从仓库根目录使用 `scripts.deploy` 模块前缀，例如：

```bash
uv run python -m scripts.deploy.recompute_news_importance --window 30
uv run python -m scripts.deploy.run_factor_backtest 50
uv run python -m scripts.deploy.backfill_futures_position 60
uv run python -m scripts.deploy.macro.import_macro_data --preview
```

部署后 `deploy` 这一层被展开，容器内使用 `scripts` 模块前缀，例如：

```bash
docker compose exec -T backend /app/.venv/bin/python \
  -m scripts.recompute_news_importance --window 30
```

### 服务器 cron 包装脚本

`*_bigfrontend.sh` 和 `*_saas.sh` 是两套环境模板。部署脚本会移除另一环境的模板，
并将目标环境模板改为不带后缀的名称，例如：

```text
analysis_fallback_bigfrontend.sh → analysis_fallback.sh（大前台）
analysis_fallback_saas.sh         → analysis_fallback.sh（SaaS）
```

因此服务器 cron 始终调用 `scripts/analysis_fallback.sh` 等实际名称，不调用仓库模板名。

## 3. 新增或删除脚本的规则

1. 只服务开发、测试或 CI：放 `scripts/` 根目录，并登记调用入口。
2. 需要在服务器容器内手动执行或由 cron 调用：放 `scripts/deploy/`。
3. 只在构建机执行部署：放 `scripts/` 根目录，不要放入服务器载荷目录。
4. 删除前先检查 CI、Playwright、前端提示、文档和业务恢复流程；无调用方不代表无价值。
5. 不提交或部署 `__pycache__/`、`.pyc` 等生成文件。

演示启动器、独立 P2/P3/P4/P5 样本 CLI、快照导入/生成、测试任务恢复及独立模型连通性测试脚本已删除。
`migrate_test_db.py`、`mock_llm_server.py`、`run_e2e_backend.py`、`news_pipeline_fixture.py`
用于 CI/Playwright；`export_multi_asset_handoff.py` 与 `multi_asset_handoff_fixtures.py`
用于自动化接口契约回归，按用户确认保留。它们不会进入服务器部署包。
回归流程和生产诊断见[验证工具指南](../docs/validation-tools.md)。
旧固定事件验证、候选保护及迁移重演工具已归档；不要从历史报告复制已移除的旧命令。
归档原件及恢复边界见[历史索引](../docs/archive/README.md)。
