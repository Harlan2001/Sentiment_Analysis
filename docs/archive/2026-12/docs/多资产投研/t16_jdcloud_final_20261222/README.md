# 京东云最终执行准备证据

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../../../README.md)。


对应[最终执行清单](../../../../README.md)。仅包含脱敏事实、版本、文件摘要和验证结果，不包含生产环境变量值、源码原始备份、账号凭据或数据库业务行。

| 文件 | 用途 |
|---|---|
| `host-inventory.json` | 当前镜像、容器、挂载和磁盘基线 |
| `backup-result.json` | 服务器内源码及配置备份/恢复、权限属主和旧镜像各层校验 |
| `isolated-validation.json` | 无网络旧版本恢复及新候选的源码、依赖、API/MCP 导入核对，未执行生命周期或数据库连接 |
| `frozen-runtime-comparison.json` | 原线上与冻结锁的 87 项生产依赖差异，保留修正前事实 |
| `candidate-runtime-comparison.json` | 独立候选在 105 包目录完全核对基础上的 87 项冻结依赖一致结果 |
| `mcp-runtime-comparison.json` | MCP 与后端 Python/依赖/实际数据库目标一致 |
| `compatibility-source-comparison.json` | 当前与候选审计模块相同，auth 文件不假称全文相同 |
| `filelock-wheel.json` | 冻结锁要求的轮子来源、大小和 SHA256 |
| `candidate-freeze.json` | 未发布候选镜像 ID、归档、全部镜像层校验及当前线上仍为旧版本 |
| `compose-plan-validation.json` | 覆盖文件只改变 backend/mcp 镜像，环境及前端生效配置未变 |
| `deploy.override.yml`、`rollback.override.yml` | 已比对服务器端摘要的可审阅覆盖文件，不含环境变量 |
| `final-database-readonly.json` | 最终实际数据库身份及审计/协议列仍未迁移 |
| `preparation-validation-summary.json` | 仅本轮改动守卫的定向检查；明确没有重复业务或稳定性测试 |
| `final-live-status.json` | 收尾源文件/私有配置未变、当前容器未重启及临时容器已清理 |
| `evidence-sha256.json` | 最终证据文件的内容校验清单 |

原始备份仅在应用主机 `/data/codex-t16-jdcloud-c81c477f4c` 的 0700 目录；含凭据归档跨主机下载被自动审批拒绝，未执行。服务器内恢复核验已完成，本目录中的结果不是生产迁移、发布或回切回执。
