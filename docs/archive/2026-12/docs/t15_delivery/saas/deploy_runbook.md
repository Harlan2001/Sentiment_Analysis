# 京东云 SaaS 生产环境部署手册（T15 审核用，T16 获二次批准后第一顺位执行）

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../../../README.md)。


> 遵循 [服务器环境与数据库操作规范.md](../../../../../服务器环境与数据库操作规范.md)（3.2 节标准顺序：**测试库验证 → 知会相关开发 → 先京东云 SaaS → 后大前台**）与 [更新跳板机前端.md](../../更新跳板机前端.md)。

- **跳板机**：`ssh-gateway.example.invalid:2222`
- **应用服务器**：`internal-host.example.invalid`（经跳板机访问）
- **目标数据库**：`internal-host.example.invalid:24336 / Sentiment_analysis`（MySQL `8.0.46`，账号 `zl_dev`，端口必须为 `24336`）
- **前端部署路径**：`/data/ksfc/app/nginx/html/ui/sentiment`（Vite `base=/ui/sentiment/`，Nginx 位于 `/data/ksfc/midware/nginx`）
- **禁止项**：禁止导入 `sql/schema_full.sql`；禁止用大前台库或 `_test` 库数据覆盖 SaaS；禁止启用默认每日采集 Cron；严禁将真实凭据写入仓库。

## 1. 部署前准备、隧道核验与备份点

1. 确认已满足前置条件：
   - 已在测试库 `Sentiment_analysis_test` 完成 SQL 与功能验证；
   - 已知会相关开发人员（重要变更）；
   - 已取得用户对 T16 生产写入、目标库、维护窗口与备份状态的二次明确批准。
2. 经跳板机建立 SSH 隧道（显式绑定远端 `24336` 端口，用完即关）：
   ```bash
   ssh -N -L 127.0.0.1:3307:internal-host.example.invalid:24336 -p 2222 <SSH_USER>@ssh-gateway.example.invalid
   ```
3. 执行只读预检并核验实例 UUID 绝非大前台 UUID（`[INSTANCE_UUID]`）：
   ```bash
   mysql -h 127.0.0.1 -P 3307 -u zl_dev -p Sentiment_analysis < docs/t15_delivery/saas/01_precheck_readonly.sql
   ```
   核对：`current_db = Sentiment_analysis`、`mysql_version = 8.0.46`、`base_table_count = 94`、`total_column_count = 1177`（若自 T01 后已出现其他结构漂移，立即中止并先对齐差异）。
4. 创建 SaaS 数据库逻辑备份与前端静态资源备份点（并做最小可恢复校验）：
   ```bash
   BACKUP_FILE="backup_saas_$(date +%Y%m%d_%H%M%S).sql"
   mysqldump -h 127.0.0.1 -P 3307 -u zl_dev -p \
     --single-transaction --routines --triggers --set-gtid-purged=OFF \
     Sentiment_analysis > "${BACKUP_FILE}"
   tail -n 5 "${BACKUP_FILE}"

   # 备份远端当前前端产物（防止 rsync --delete 后无法秒级回退）
   ssh -p 2222 <SSH_USER>@ssh-gateway.example.invalid \
     "cp -a /data/ksfc/app/nginx/html/ui/sentiment /data/ksfc/app/nginx/html/ui/sentiment.bak_$(date +%Y%m%d_%H%M%S)"
   ```

## 2. 执行最小增量 SQL 迁移

```bash
mysql -h 127.0.0.1 -P 3307 -u zl_dev -p Sentiment_analysis < docs/t15_delivery/saas/02_migrate_incremental.sql
```

- **显式库名防混淆**：脚本全部采用 `` `Sentiment_analysis`.`table` `` 显式限定，不依赖 `USE`。
- **预计影响**：仅 `Sentiment_analysis.llm_usage_log` 新增 1 个可空 `JSON` 列 `audit_json`（T01 基准 3,968 行）。MySQL 8.0.46 末尾新增可空列走 `ALGORITHM=INSTANT`，亚毫秒完成、不拷贝数据行。
- 执行迁移后只读核验：
  ```bash
  mysql -h 127.0.0.1 -P 3307 -u zl_dev -p Sentiment_analysis < docs/t15_delivery/saas/04_postcheck_readonly.sql
  ```

## 3. 后端与前端代码部署

1. 在应用服务器 `internal-host.example.invalid`（经跳板机登录）更新后端代码至审核通过的发布提交，同步依赖 `uv sync --locked`，并按 `docs/t15_delivery/saas/env_delta.example` 补齐增量环境变量（不覆盖既有密钥），重启后端进程（建议 `--timeout-keep-alive 10`）。
2. 构建并发布 SaaS 前端（`base=/ui/sentiment/`，Node 24+/26 LTS）：
   - Linux/Bash 自动化部署：`bash scripts/deploy_saas_frontend.sh`
   - Windows 手工构建（参考 `docs/更新跳板机前端.md`，PowerShell 勿用 `npm run build -- --base=...`）：
     ```powershell
     cd frontend
     npx vite build --base=/ui/sentiment/
     ```
     将 `frontend/dist/` 同步至 `/data/ksfc/app/nginx/html/ui/sentiment` 后在服务端重启 Nginx（`/data/ksfc/midware/nginx/usr/sbin/nginx -c /data/ksfc/midware/nginx/nginx.conf`）。

## 4. 一次性上线验收（通过后方可进入大前台部署）

- 访问 `http://ssh-gateway.example.invalid/ui/sentiment/` 验证静态资源加载、`/sapi/auth/status`、`AUTH_ENABLED=true` 下登录前协议勾选与登录后后四位手机号水印。
- 验证 `/sapi/research/market-data/status`（默认 `not_configured`）、`/sapi/forecast/capabilities`、`/sapi/research/strategies/capabilities`、`/sapi/dashboard/usage/audit` 及空白日期新闻总结任务收敛为 `empty`。
- 确认无异常后，方可进入大前台环境部署。

## 5. 回滚方法

1. **应用回滚（优先）**：
   - 应用服务器 `internal-host.example.invalid` 切回旧 commit SHA，执行 `uv sync --locked` 并重启；
   - 将步骤 1 备份的 `/data/ksfc/app/nginx/html/ui/sentiment.bak_<ts>` 覆盖回 `/data/ksfc/app/nginx/html/ui/sentiment` 并重启 Nginx。
   - 因 `audit_json` 为末尾可空列，旧版本代码可无损兼容，**通常无需删列**。
2. **结构回滚（仅当需要严格还原 DDL）**：
   ```bash
   mysql -h 127.0.0.1 -P 3307 -u zl_dev -p Sentiment_analysis < docs/t15_delivery/saas/03_rollback.sql
   ```
3. **极端灾难回滚**：停写后使用 `${BACKUP_FILE}` 逻辑恢复。
