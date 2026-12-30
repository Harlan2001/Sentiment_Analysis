# scripts 目录约定

按**运行位置和部署边界**分类，而不是按“是否暂时没有调用方”分类。

## 1. `scripts/` 根目录：开发、CI 与构建机工具

这里的文件不会进入服务器部署包。

| 文件 | 用途 |
| --- | --- |
| `check_diff_coverage.py` | CI 增量覆盖率检查 |
| `migrate_test_db.py` | 重建集成测试/E2E 测试库 |
| `mock_llm_server.py` | 本地及 CI 的 mock LLM |
| `run_e2e_backend.py` | Playwright 后端启动与测试环境防护 |
| `audit_database_release_readiness.py` | 生产发布前的只读结构和队列审计；无独立测试数据核查入口 |
| `export_prod_schema.py` | 在可信内网只读导出大前台/SaaS 生产库和 `Sentiment_analysis_test`，生成三组两两比较报告；SaaS 支持经 SSH 跳板机连接，属于开发维护工具 |
| `deploy_backend_code.sh` | 构建机后端代码部署入口 |
| `deploy-backend-image.sh` | 构建机后端镜像部署入口 |
| `deploy_frontend.sh` | 构建机前端镜像部署入口 |
| `deploy_common.sh` | 三个部署入口共用的目标预检、配置打包、传输与远端安装函数库（由入口 source） |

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
旧固定事件验证、T16 候选保护及迁移重演工具已归档；不要从历史报告复制已移除的旧命令。
归档原件及恢复边界见[历史索引](../docs/archive/README.md)。
