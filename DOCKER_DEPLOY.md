# Docker 部署指南

> 前端 Nginx + 后端 FastAPI 双容器部署。后端代码通过 volume 挂载，日常更新只传文件不重打镜像；依赖或运行环境变化时，在构建机生成后端镜像并上传到服务器。服务器无需访问镜像仓库或互联网。

## 1. 部署架构

```
┌─────────────────┐     ┌─────────────────┐
│   frontend      │────►│   backend       │
│   Nginx :80     │     │   FastAPI :8000 │
│                 │     │                 │
│        (不挂载)  │     │ main.py ←volume │
│                 │     │ backend/←volume │
└─────────────────┘     └────────┬────────┘
                                 │
               ┌─────────────────┼─────────────────┐
               │ ./data          │ ./logs           │ ./models
               │ (持久化)         │ (持久化)         │ (只读)
               └─────────────────┴──────────────────┘
```

- 前端 Nginx 负责静态资源和 `/api/*`、`/health` 反向代理
- 后端代码通过 `:ro` 只读 volume 挂载，更新代码 = 传文件 + restart
- 前端不挂 volume，变动时走镜像重建

## 2. 部署目标

| 名称 | 地址 | 用户 | 密码 | 路径 | 连接方式 |
|------|------|------|------|------|----------|
| **大前台** | `internal-host.example.invalid` | `admin` | `[LOCAL_SECRET]` | `/opt/sentiment` | 直连 SSH |
| **Saas** | `internal-host.example.invalid` | `root` | `<SAAS_WINDOWS_JUMP_PASSWORD>` | `/data/sentiment` | 跳板机 → 见下文 |

**Saas 跳板机**：
- 地址：`ssh-gateway.example.invalid`，端口 `2222`
- 用户：`root`，密码：`<SAAS_WINDOWS_JUMP_PASSWORD>`
- SSH 命令示例：`ssh -o "ProxyCommand=ssh -p 2222 root@ssh-gateway.example.invalid -W %h:%p" root@internal-host.example.invalid`

## 3. 运行要求

- Docker 20.10+
- Docker Compose v2+
- 至少 8GB 内存，推荐 16GB
- 至少 20GB 可用磁盘空间
- 外部 MySQL 5.7+ 数据库

## 4. 环境变量

环境变量分两层管理：

- **`release/{target}.env`**（构建机）— 各目标服务器的完整配置，三个部署入口都会在重启服务前将其复制到服务器并重命名为 `.env`
- **服务器 `.env`** — `docker-compose.yml` 同级目录，Docker Compose 自动加载

`release/bigfrontend.env` / `release/saas.env` 示例（完整列表见 `docker-compose.yml`）。
SaaS 目标也兼容历史文件名 `release/Saas.env`，但新构建机应统一使用小写 `saas.env`：

```env
# Model connection
LLM_API_KEY=<LLM_API_KEY>
LLM_BASE_URL=http://api-inner.kingstarinfotech.cn/dmx/openai/v1

# ===== MySQL 数据库 =====
MYSQL_HOST=internal-host.example.invalid
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=[LOCAL_SECRET]
MYSQL_DATABASE=Sentiment_analysis
MYSQL_CHARSET=utf8mb4
MYSQL_AUTOCOMMIT=true

# ===== 分析模型 =====
ANALYSIS_MODEL_NAME=glm
CHAT_MODEL_NAME=glm

# ===== 网络代理 =====
OUTBOUND_PROXY_ENABLED=true
HTTP_PROXY=http://internal-host.example.invalid:8889
HTTPS_PROXY=http://internal-host.example.invalid:8889

# ===== 运行时 =====
PYTHONUNBUFFERED=1
```

> **注意**：`HTTP_PROXY` / `HTTPS_PROXY` 是操作系统级环境变量，httpx 和 requests 库会自动读取。如果 `OUTBOUND_PROXY_ENABLED=false` 但容器内仍设置了这两个变量，OpenAI SDK 仍会走代理。确保两边同步关闭或通过 `proxy={}` 在代码层防御（已修复）。

## 5. 三种部署模式

三个部署入口都通过 `scripts/deploy_common.sh` 执行相同的前置流程：

1. 校验目标；`both` 会先检查两套环境的配置文件，再开始构建或部署。
2. 打包并覆盖更新 `docker-compose.yml`、目标环境的 `.env` 和整个 `scripts/deploy/`。
3. 移除另一环境的 cron 模板、重命名目标环境模板、清理 Python 缓存并给 `.sh` 补执行权限。
4. 上传后校验部署包，远端只替换受管路径，保留 `data/`、`logs/`、`models/`。
5. 执行 `docker compose config -q`，通过后才进入各模式自己的服务重启步骤。

### 模式 A：后端代码更新（依赖未变，最常见）

后端代码变了但 `pyproject.toml` / `uv.lock` 没变时，**只更新代码和公共配置**，不重打镜像：

```bash
# 大前台
./scripts/deploy_backend_code.sh bigfrontend

# Saas
./scripts/deploy_backend_code.sh saas

# 双服务器
./scripts/deploy_backend_code.sh both
```

脚本做的事：
1. 执行上述公共预检、配置打包、传输、覆盖安装和 Compose 校验
2. 额外打包并替换 `main.py` + `backend/`；开发和 CI 脚本不会进入部署包
3. 执行 `docker compose up -d backend mcp` 和 `docker compose restart backend mcp`，再检查 `/app/scripts/recompute_news_importance.py` 可读

### 模式 B：前端更新（构建机 build → 传镜像 → 服务器 load）

前端源码变更时，**只重建并重启前端容器**；公共配置文件仍会同步，但不会主动重启后端：

```bash
# 大前台
./scripts/deploy_frontend.sh bigfrontend

# Saas
./scripts/deploy_frontend.sh saas

# 双服务器
./scripts/deploy_frontend.sh both
```

脚本做的事：
1. 执行上述公共预检和配置包构建，再 `docker compose build --no-cache frontend`
2. `docker save → gzip → scp` 镜像和配置包到服务器
3. 服务器 `gunzip -c | docker load`，随后覆盖安装公共配置并执行 Compose 校验
4. `docker compose up -d --no-deps --force-recreate frontend`

> **注意**：前端镜像构建必须加 `--no-cache`。Docker 层缓存有时检测不到 `COPY . .` 的文件变化（尤其在 WSL / 跨文件系统场景），导致构建出的 JS bundle 仍是旧代码。
>
> 前端部署只重建 `frontend`。如果本次 `.env` 或 Compose 同时改变了 `backend/mcp` 的配置，磁盘文件会更新，但运行中的后端容器不会自动应用这些变更；需要另行执行后端部署或重建。

### 模式 C：后端镜像发布（依赖或运行环境变更）

`pyproject.toml`、`uv.lock`、`Dockerfile` 或系统运行依赖变更时，在**构建机**重建后端镜像，再发布到服务器。前端镜像和前端容器不会被操作：

```bash
# 大前台
./scripts/deploy-backend-image.sh bigfrontend

# Saas
./scripts/deploy-backend-image.sh saas

# 双服务器
./scripts/deploy-backend-image.sh both
```

脚本做的事：
1. 先执行目标和本地配置预检，再在构建机执行 `docker compose build backend`
2. 构建机执行 `docker save sentiment-backend:latest | gzip`，再通过 `scp` 上传镜像包和公共配置包
3. 服务器执行 `gunzip -c | docker load`，随后覆盖安装 `release/{target}.env`、`docker-compose.yml` 和 `scripts/deploy/` 并通过 Compose 校验
4. 执行 `docker compose up -d --no-deps --force-recreate backend` 并验证运维脚本挂载

服务器端不会执行 `docker build`、`docker pull` 或前端构建；只需能通过 SSH/SCP 接收文件，并已安装 Docker 和 Docker Compose。

> **代码挂载说明**：当前 compose 将服务器的 `main.py`、`backend/` 和 `scripts/` 挂载进容器。因此 Python 业务代码通常应使用模式 A 发布；模式 C 用于更新镜像中的依赖和运行环境。镜像中的同名代码会被这些挂载覆盖。仓库只有 `scripts/deploy/` 会进入服务器的 `scripts/`，开发与 CI 脚本不下发。


## 7. 首次部署

### 7.1 构建镜像

```bash
cd /path/to/sentiment
docker compose build --no-cache
```

### 7.2 导出并传输镜像

```bash
docker save sentiment-backend:latest | gzip > sentiment-backend.tar.gz
docker save sentiment-frontend:latest | gzip > sentiment-frontend.tar.gz
```

### 7.3 服务器加载镜像并启动

```bash
# 大前台
ssh admin@internal-host.example.invalid
cd /opt/sentiment
gunzip -c sentiment-backend.tar.gz | docker load
gunzip -c sentiment-frontend.tar.gz | docker load
docker compose up -d --force-recreate

# Saas（经跳板机）
ssh -o "ProxyCommand=ssh -p 2222 root@ssh-gateway.example.invalid -W %h:%p" root@internal-host.example.invalid
cd /data/sentiment
gunzip -c sentiment-backend.tar.gz | docker load
gunzip -c sentiment-frontend.tar.gz | docker load
docker compose up -d --force-recreate
```

### 7.4 验证

```bash
docker compose ps
docker compose logs -f backend
curl http://localhost:8000/health
```

## 8. 定时任务

后端代码或镜像部署时会调用`scripts/install_market_sync_cron.sh`，幂等维护
`SENTIMENT MARKET SYNC`区块，不覆盖服务器上已有的其他Cron任务。市场数据计划为：

```cron
CRON_TZ=Asia/Shanghai
# 中国国债、信用债、国债期货：工作日20:00，在国内市场官方文件发布后执行
0 20 * * 1-5 /bin/bash /opt/sentiment/scripts/market_sync.sh domestic
# 美债：周二至周六09:00，抓取前一个美国交易日已发布的数据
0 9 * * 2-6 /bin/bash /opt/sentiment/scripts/market_sync.sh us
```

Saas环境脚本路径自动替换为`/data/sentiment/scripts/market_sync.sh`。同步任务从中债、
中金所和美国财政部官方下载，按现有唯一键幂等写入。某个资产失败时，其余资产继续同步，
进程最终返回非零状态并将逐资产JSON结果写入`logs/sentiment-market-sync.log`。

人工补跑示例：

```bash
cd /opt/sentiment
/bin/bash scripts/market_sync.sh all
tail -n 100 logs/sentiment-market-sync.log
```

其他既有服务器 Cron 配置：

```cron
# 每天 09:00 — 生成预测报告（不生成 PDF，不推送飞书）
0 9 * * * /opt/sentiment/scripts/report_gen.sh

# 每天 23:00 — 分析补偿兜底
0 23 * * * /opt/sentiment/scripts/analysis_fallback.sh

# 每天 23:30 — 新闻重要性分窗口回算
30 23 * * * /opt/sentiment/scripts/recompute_importance.sh
```

SaaS 使用相同文件名，将 `/opt/sentiment` 替换为 `/data/sentiment`。脚本源文件在构建机
`scripts/deploy/` 目录，按服务器区分后缀（`_bigfrontend.sh` / `_saas.sh`），部署时
自动去掉后缀；共用的运维 Python 脚本也从该目录整体上传到服务器 `scripts/`。

## 9. 日常运维

### 查看日志

```bash
docker compose logs -f
docker compose logs --tail=100 backend
```

### 重启服务

```bash
docker compose restart                     # 快速重启
docker compose up -d --force-recreate      # 完全重建
```

### 停止服务

```bash
docker compose stop
docker compose down
```

### 进入容器

```bash
docker compose exec backend bash
```

### 清理磁盘

```bash
docker image prune -f     # 清理无标签镜像
docker system prune -f    # 全面清理
```


## 10. SaaS 静态目录部署

现有 SaaS 跳板机 Nginx 静态部署仍使用 `scripts/deploy_saas_frontend.sh`，与前文 Docker 前端部署为两个入口，按目标运行方式选择。该脚本构建 base `/ui/sentiment/`、上传静态文件并重启目标 Nginx；它会改变远端运行状态，执行前核验目标。

仅生成静态文件时，在 `frontend/` 运行：

```powershell
npx vite build --base=/ui/sentiment/
```

旧手动指南中的静态目录为 `/data/ksfc/app/nginx/html/ui/sentiment`，Nginx 根目录为 `/data/ksfc/midware/nginx`；使用前核验现网配置。不要把 Docker base `/` 的构建包覆盖到该路径。

## 11. 定时任务与脚本故障检查

先用 `crontab -l` 核对目标脚本和时间，结合系统 Cron 日志及 `logs/` 业务日志定位失败。仓库模板中的环境后缀会在部署时展开；容器内必须能读取服务器 `scripts/` 挂载，不能从宿主机文件存在推断容器可见。

```bash
docker compose ps
docker compose logs --tail 100 backend
docker compose exec -T backend test -r /app/scripts/recompute_news_importance.py
docker compose exec -T backend /app/.venv/bin/python -c "import scripts.recompute_news_importance; print('import ok')"
```

如宿主机文件缺失，在构建机使用现有部署入口重新同步 `scripts/deploy/`；如只有容器不可见，核对 Compose 挂载及容器配置。手工补跑分析、报告或重要性回算前，核对目标与参数，避免重复业务执行。

旧文档中的 `yield_update.sh` 只保留为既有人工维护工具；四资产统一市场同步的默认 Cron 以第 8 节为准。旧 T15 小样本分析模板已归档，失效参数不再作为定时配置示例。
