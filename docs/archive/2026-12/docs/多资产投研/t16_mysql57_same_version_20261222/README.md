# MySQL 5.7 同版本隔离证据

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../../../README.md)。


对应[验收报告](../../../../README.md)。这是本机独占 `_test` 实例的验收资料，不是生产迁移或发布回执；完整稳定性及收尾记录生成后方可引用最终结论。

| 文件 | 用途 |
|---|---|
| `environment.json` | 实际测试实例版本/UUID、资源和源库参数 |
| `loaded-image.json` | 官方镜像内容摘要与实际容器镜像核对 |
| `restore-command.json`、`restore-summary.json` | 同版本恢复工具状态、字节数、总表数/行数和逐表计数检查结论 |
| `restore-structure.json` | 恢复时与实际源库规范化结构差异 |
| `migration.json` | 单列迁移、真实 MDL 超时、幂等、历史数据保留 |
| `integration.json`、`integration-source-validation.json`、`test-summary.json` | 真实写入及保护测试结果，实际加载的冻结后端模块摘要 |
| `runtime-validation.json` | 冻结包逐文件检查、本地运行时及离线模型摘要；不冒充生产后端镜像构建 |
| `agreement-boundary.json` | 缺协议列时签署响应与实际持久化的差别 |
| `maintenance-route-status.json`、`maintenance-route-cleanup.json` | 路由创建被 Windows 拒绝及事后无新增路由的状态 |
| `boot.json`、`source-file-sha256.json` | 完整生命周期启动元信息和冻结后端源码摘要 |
| `soak.json` | 30 秒预热后的完整 1800 秒计时、门槛、路径计数、资源样本 |
| `post-soak.json`、`shutdown.json`、`cleanup.json` | 稳定性后数据/结构/队列检查、正常关闭与本地资源保留 |
| `private-storage.json` | 本地验收目录 ACL 收敛状态；不包含账号、密码或 Windows SID |
| `evidence-sha256.json` | 最终生成的证据文件内容校验清单 |

原始备份、数据库业务行、测试账号凭据、JWT、数据库密码、完整请求日志不进入本目录。接口路径中的动态标识在稳定性公开记录中归一化；并不改写指标或删除失败样本。

迁移保护测试可独立执行：

```powershell
uv run pytest tests/unit/test_mysql57_audit_rehearsal.py -q
uv run ruff check scripts/mysql57_audit_rehearsal.py tests/unit/test_mysql57_audit_rehearsal.py
```

数据库写入与稳定性重演必须重新建立并验证自有隔离实例/库，不得直接复用生产连接配置。原始恢复和运行编排保留于本机受控验收目录；若重演，应重新生成当前时间和当前目标身份的证据，不能覆盖历史结果冒充新验证。
