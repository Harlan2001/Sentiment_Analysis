#!/usr/bin/env bash
# Sentiment 项目一键启动脚本（WSL / Linux，uv 虚拟环境）
# 对应 start.ps1 的 bash 版本：
# - 优先使用 tmux 开两个独立窗口（backend / frontend），无 tmux 时退化为后台进程 + 日志文件
# - 启动前预检：Linux 虚拟环境 / 前端依赖 / 后端端口占用，缺一即提示并退出
# - 虚拟环境：WSL 共享 Windows 盘时用 .venv-wsl（与 Windows 的 .venv 并存）；原生 Linux 检出用 .venv
# - 后端就绪后做一次 /health 探测，输出可访问地址（本机 + 局域网）

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -x "$PROJECT_ROOT/.venv-wsl/bin/python" ]; then
    VENV_PY="$PROJECT_ROOT/.venv-wsl/bin/python"
elif [ -x "$PROJECT_ROOT/.venv/bin/python" ]; then
    VENV_PY="$PROJECT_ROOT/.venv/bin/python"
else
    VENV_PY=""
fi
BACKEND_PORT=8000      # 与 CLAUDE.md / Vite 代理 / 提示信息保持一致
BACKEND_URL="http://127.0.0.1:$BACKEND_PORT"
FRONTEND_PORT=5173
TMUX_SESSION="sentiment"
LOG_DIR="$PROJECT_ROOT/logs"

# ---------- 输出辅助 ----------
if [ -t 1 ]; then
    C_CYAN=$'\033[36m'; C_GREEN=$'\033[32m'; C_YELLOW=$'\033[33m'
    C_RED=$'\033[31m'; C_GRAY=$'\033[90m'; C_RESET=$'\033[0m'
else
    C_CYAN=""; C_GREEN=""; C_YELLOW=""; C_RED=""; C_GRAY=""; C_RESET=""
fi

info()  { printf '%s%s%s\n' "$C_CYAN"   "$*" "$C_RESET"; }
ok()    { printf '%s[OK]%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
warn()  { printf '%s[!]%s %s\n' "$C_YELLOW" "$C_RESET" "$*"; }
error() { printf '%s[X]%s %s\n' "$C_RED" "$C_RESET" "$*"; }
hint()  { printf '    %s%s%s\n' "$C_YELLOW" "$*" "$C_RESET"; }

info "========== Sentiment Project (uv / WSL) =========="

# ---------- 预检 1：后端虚拟环境（必须是 Linux 版） ----------
if [ -z "$VENV_PY" ]; then
    if [ -e "$PROJECT_ROOT/.venv/Scripts/python.exe" ]; then
        error "检测到 Windows 版虚拟环境 (.venv/Scripts)，WSL 内无法直接使用。"
        hint "请在 WSL 中创建独立的 Linux 虚拟环境（与 Windows 版并存，互不影响）:"
        hint "  UV_PROJECT_ENVIRONMENT=.venv-wsl uv sync"
    else
        error "未找到 Linux 虚拟环境 (.venv-wsl/bin/python 或 .venv/bin/python)"
        hint "请先执行:  uv sync"
    fi
    if ! command -v uv >/dev/null 2>&1; then
        hint "未检测到 uv，可先安装:  curl -LsSf https://astral.sh/uv/install.sh | sh"
    fi
    exit 1
fi

# ---------- 预检 2：前端依赖 / npm ----------
if [ ! -d "$PROJECT_ROOT/frontend/node_modules" ]; then
    error "未找到前端依赖: $PROJECT_ROOT/frontend/node_modules"
    hint "请先执行:  cd frontend && npm install"
    exit 1
fi
if ! command -v npm >/dev/null 2>&1; then
    error "未检测到 npm，请先在 WSL 中安装 Node.js。"
    exit 1
fi

# ---------- 预检 3：后端端口占用 ----------
port_in_use() {
    if command -v ss >/dev/null 2>&1; then
        ss -ltn 2>/dev/null | awk '{print $4}' | grep -Eq "[:.]${BACKEND_PORT}\$"
    elif command -v netstat >/dev/null 2>&1; then
        netstat -ltn 2>/dev/null | awk '{print $4}' | grep -Eq "[:.]${BACKEND_PORT}\$"
    else
        return 2  # 无可用工具，跳过检查
    fi
}

port_status=0
port_in_use || port_status=$?
if [ "$port_status" = 0 ]; then
    error "端口 $BACKEND_PORT 已被其他进程占用，请先释放后重试。"
    hint "查看占用:  ss -ltnp | grep :$BACKEND_PORT"
    exit 1
elif [ "$port_status" = 2 ]; then
    warn "未找到 ss/netstat，跳过端口占用检查。"
fi

# ---------- 启动后端 / 前端 ----------
START_MODE=""
if command -v tmux >/dev/null 2>&1; then
    START_MODE="tmux"
    if tmux has-session -t "$TMUX_SESSION" 2>/dev/null; then
        error "tmux 会话 '$TMUX_SESSION' 已存在，服务可能已经在运行。"
        hint "附加会话:  tmux attach -t $TMUX_SESSION"
        hint "重建会话:  tmux kill-session -t $TMUX_SESSION && bash start.sh"
        exit 1
    fi

    info "正在启动后端 (FastAPI) / 前端 (Vite)，使用 tmux 独立窗口..."
    tmux new-session -d -s "$TMUX_SESSION" -n backend -c "$PROJECT_ROOT"
    # 命令退出后窗口保留，方便查看崩溃日志
    tmux set-option -t "$TMUX_SESSION" remain-on-exit on >/dev/null
    tmux send-keys -t "${TMUX_SESSION}:backend" \
        "$VENV_PY -m uvicorn main:app --host 0.0.0.0 --port $BACKEND_PORT --reload --timeout-keep-alive 10" C-m

    tmux new-window -t "$TMUX_SESSION" -n frontend -c "$PROJECT_ROOT/frontend"
    tmux send-keys -t "${TMUX_SESSION}:frontend" "npm run dev" C-m
else
    START_MODE="background"
    warn "未检测到 tmux，以后台进程方式启动（日志写入 logs/，推荐安装 tmux 获得独立窗口体验）。"
    mkdir -p "$LOG_DIR"

    info "正在启动后端 (FastAPI)..."
    nohup "$VENV_PY" -m uvicorn main:app --host 0.0.0.0 --port "$BACKEND_PORT" --reload --timeout-keep-alive 10 \
        > "$LOG_DIR/backend.dev.log" 2>&1 &
    BACKEND_PID=$!

    info "正在启动前端 (Vite)..."
    ( cd "$PROJECT_ROOT/frontend" && exec npm run dev ) \
        > "$LOG_DIR/frontend.dev.log" 2>&1 &
    FRONTEND_PID=$!
fi

# ---------- 等待后端就绪 ----------
printf '%s等待后端就绪 ...%s\n' "$C_GRAY" "$C_RESET"
ready=false
for _ in $(seq 1 60); do
    sleep 1
    if curl -fsS --max-time 2 "$BACKEND_URL/health" 2>/dev/null \
        | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"'; then
        ready=true
        break
    fi
done

# ---------- 输出访问地址 ----------
lan_ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
if [ -z "${lan_ip:-}" ]; then
    lan_ip="$(ip -4 route get 1.1.1.1 2>/dev/null \
        | awk '{for (i=1; i<=NF; i++) if ($i=="src") {print $(i+1); exit}}')"
fi

echo
info "========== 启动完成 =========="
if [ "$ready" = true ]; then
    ok "后端已就绪"
else
    warn "后端未在 60 秒内就绪，请查看后端日志（可能是数据库/LLM 未就绪）。"
fi
echo "  前端地址       : http://localhost:$FRONTEND_PORT"
echo "  后端地址(本机) : $BACKEND_URL"
if [ -n "${lan_ip:-}" ]; then
    echo "  后端地址(局域网): http://$lan_ip:$BACKEND_PORT"
else
    echo "  后端地址(局域网): 未获取到局域网 IP（内网访问不可用）"
fi

if [ "$START_MODE" = "tmux" ]; then
    echo
    info "tmux 会话: $TMUX_SESSION（窗口: 0=backend, 1=frontend）"
    echo "  附加会话:  tmux attach -t $TMUX_SESSION"
    echo "  分离会话:  进入后按 Ctrl-b 再按 d"
    echo "  停止全部:  tmux kill-session -t $TMUX_SESSION"
    if [ -t 0 ]; then
        info "进入 tmux 会话..."
        exec tmux attach -t "$TMUX_SESSION"
    else
        hint "当前非交互终端，未自动进入会话，可手动执行上面的 attach 命令。"
    fi
else
    echo
    info "后台进程 PID: backend=$BACKEND_PID frontend=$FRONTEND_PID"
    echo "  后端日志:  tail -f $LOG_DIR/backend.dev.log"
    echo "  前端日志:  tail -f $LOG_DIR/frontend.dev.log"
    echo "  停止服务:  kill $BACKEND_PID $FRONTEND_PID"
fi
info "========================================"
