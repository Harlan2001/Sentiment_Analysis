# Sentiment Analysis（事件信号 / 舆情预测）

本项目包含 **FastAPI 后端** + **Vite 前端**，用于事件舆情分析与情绪预测。

维护文档从[文档首页](docs/README.md)进入；部署与定时任务统一见
[部署指南](DOCKER_DEPLOY.md)，历史验证材料见[归档索引](docs/仓库清理与测试库维护记录.md#归档与恢复说明)。

---

## 项目结构

```text
.
├── main.py                 # FastAPI 入口（main:app）
├── pyproject.toml          # Python 依赖（uv.lock 锁定）
├── start.ps1               # Windows 本地开发启动脚本
├── start.sh                # Linux / WSL 本地开发启动脚本
├── frontend/               # 前端（Vite）
│   ├── package.json
│   └── ...
└── README.md
```

---

## 运行环境要求

### 通用

- Git

### 后端

- Python 3.12
- [uv](https://docs.astral.sh/uv/)（包管理与虚拟环境）

### 前端

- Node.js 24+
- npm
- nvm

---

## 一、Windows 本地开发（开发模式）

> 适合功能开发与调试

### 1. 安装后端依赖（uv 自动创建虚拟环境）

```powershell
uv sync
```

### 2. 安装前端依赖

```powershell
cd frontend
npm install
cd ..
```

### 3. 启动

```powershell
.\start.ps1
```

启动后：

- 前端：[http://localhost:5173](http://localhost:5173)
- 后端：[http://127.0.0.1:8000](http://127.0.0.1:8000)


## 数据库配置

按 [.env.example](.env.example) 配置本地 `.env`，显式进程环境变量优先。
测试必须另外指定以 `_test` 结尾的 `MYSQL_TEST_DATABASE` 并核验实际目标，
不要把生产配置直接用于测试库重建。结构与迁移流程见 [sql/README.md](sql/README.md)。
