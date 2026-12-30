# 大前台生产环境部署手册（T15 审核用，T16 获二次批准且京东云验证通过后执行）

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../../../README.md)。


> 遵循 [服务器环境与数据库操作规范.md](../../../../../服务器环境与数据库操作规范.md)（3.2 节标准顺序：**测试库验证 → 知会相关开发 → 先京东云 SaaS → 后大前台**）。如运维窗口中用户书面批准仅先部署大前台，须在 T16 审批记录中显式说明。

- **应用服务器**：`internal-host.example.invalid`（内网直连，前端产物路径 `/data/ksfc/app/nginx/html/ui/sentiment` 或对应 Nginx 站点目录）
- **目标数据库**：`internal-host.example.invalid:3306 / Sentiment_analysis`（MySQL `8.0.13`，与测试库 `Sentiment_analysis_test` 同机不同库）
- **预期实例 UUID**：`[INSTANCE_UUID]`
- **禁止项**：禁止导入 `sql/schema_full.sql`；禁止迁移 `_test` 测试数据或测试夹具；禁止启动历史全量回填或默认每日采集 Cron；严禁将真实凭据写入仓库。

## 1. 部署前准备与备份点

1. 确认已满足前置条件：
   - 京东云 SaaS 环境已完成部署并验收通过（或用户已明确批准调整顺序）；
   - 已取得用户对 T16 生产写入、目标库、维护窗口与备份状态的二次明确批准；
   - 已暂停任何外部写库脚本或批处理入口，确保无正在写入 `llm_usage_log` / `users` 的长事务。
2. 执行只读预检并留存输出：
   ```bash
   mysql -h internal-host.example.invalid -P 3306 -u <PROD_USER> -p Sentiment_analysis < docs/t15_delivery/bigfrontend/01_precheck_readonly.sql
   ```
   核对：`current_db = Sentiment_analysis`、`server_uuid = [INSTANCE_UUID]`、`base_table_count = 94`、`INNODB_TRX` 无长事务阻塞。
3. 创建一致性逻辑备份（含表结构与数据，保存时间戳备份点）并做最小可恢复校验（验证文件非空、含 `CREATE TABLE` 与 `Dump completed` 尾部标记）：
   ```bash
   BACKUP_FILE="backup_bigfrontend_$(date +%Y%m%d_%H%M%S).sql"
   mysqldump -h internal-host.example.invalid -P 3306 -u <PROD_USER> -p \
     --single-transaction --routines --triggers --set-gtid-purged=OFF \
     Sentiment_analysis > "${BACKUP_FILE}"
   tail -n 5 "${BACKUP_FILE}"
   ```
   同步记录应用服务器 `internal-host.example.invalid` 当前线上 git commit SHA 与旧前端构建产物备份目录，作为应用回滚点。

## 2. 执行最小增量 SQL 迁移

```bash
mysql -h internal-host.example.invalid -P 3306 -u <PROD_USER> -p Sentiment_analysis < docs/t15_delivery/bigfrontend/02_migrate_incremental.sql
```

- **显式库名防混淆**：脚本全部采用 `` `Sentiment_analysis`.`table` `` 显式限定，彻底规避同机 `Sentiment_analysis_test` 误操作风险。
- **预计影响**：仅 `Sentiment_analysis.llm_usage_log` 新增 1 个可空 `JSON` 列 `audit_json`（当前 4,184 行，约 1.2 MB）。`users.agreement_version` 与 `agreement_accepted_at` 幂等跳过。
- **锁表风险**：MySQL 8.0.13 末尾新增可空列走 `INSTANT`/毫秒级 MDL，不拷贝数据行、不锁全表；如遇 `Waiting for table metadata lock` 超过 5 秒立即中止排查。

执行迁移后只读核验：
```bash
mysql -h internal-host.example.invalid -P 3306 -u <PROD_USER> -p Sentiment_analysis < docs/t15_delivery/bigfrontend/04_postcheck_readonly.sql
```

## 3. 代码、依赖与配置部署

1. 在应用服务器 `internal-host.example.invalid` 更新服务端代码至审核通过的发布提交（含 T14 阻断修复 `query_news` 抽离）。
2. 同步后端依赖：
   ```bash
   uv sync --locked
   ```
3. 按 `docs/t15_delivery/bigfrontend/env_delta.example` 核对并补充新增环境变量（不覆盖线上既有数据库连接与密钥；`P8_EXTERNAL_LLM_APPROVED=false`、`P8_DREAM_STRATEGY_APPROVED=false`）。
4. 构建前端（Node 24+/26 LTS，按当前站点根路径或子路径配置构建）：
   ```bash
   cd frontend && npm ci && npm run build
   ```
5. 重启后端 FastAPI（推荐 `--timeout-keep-alive 10`），发布新前端静态资源并重启 Nginx。

## 4. 一次性上线验收（接入 T17）

- `GET /health` 返回 `{"status":"ok"}`。
- `GET /sapi/auth/status` 返回 `latest_agreement_version: "v1.0"`、`watermark_enabled: true`。
- `GET /sapi/research/market-data/status` 返回 HTTP 200 且正确反映客户接口配置状态（未配置为 `not_configured`，配置后支持管理员 `POST /connection-test`）。
- `GET /sapi/forecast/capabilities`、`GET /sapi/research/strategies/capabilities` 返回 HTTP 200 且门控状态与资格边界正常。
- `GET /sapi/dashboard/usage/audit` 返回 HTTP 200（`audit_json` 可正常读取）。
- 验证空白日期新闻总结异步任务正常收敛为 `empty`，不再触发 `'Query' object has no attribute 'split'`。

## 5. 回滚方法

1. **应用回滚（优先）**：在 `internal-host.example.invalid` 切回部署前记录的 git commit SHA，执行 `uv sync --locked` 并恢复旧前端静态产物，重启服务与 Nginx。因 `audit_json` 为可空末尾列，旧版代码可无损兼容，**通常无需删列**。
2. **结构回滚（仅当需要完全还原 DDL）**：
   ```bash
   mysql -h internal-host.example.invalid -P 3306 -u <PROD_USER> -p Sentiment_analysis < docs/t15_delivery/bigfrontend/03_rollback.sql
   ```
3. **极端灾难回滚**：在维护窗口内停写后使用步骤 1 生成的 `${BACKUP_FILE}` 恢复。
