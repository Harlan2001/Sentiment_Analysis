#./scripts/deploy_saas_frontend.sh saas

#!/usr/bin/env bash
set -euo pipefail

# ========== 可按需修改的默认配置 ==========
SSH_HOST="${SSH_HOST:-114.67.114.200}"
SSH_PORT="${SSH_PORT:-2222}"
SSH_USER="${SSH_USER:-root}"

# 服务器上的前端静态资源目录
REMOTE_DIR="${REMOTE_DIR:-/data/ksfc/app/nginx/html/ui/sentiment}"

# 服务器上 Nginx 安装目录和配置文件
NGINX_DIR="${NGINX_DIR:-/data/ksfc/midware/nginx}"
NGINX_CONF="${NGINX_CONF:-/data/ksfc/midware/nginx/nginx.conf}"

# 前端构建参数
BASE_PATH="${BASE_PATH:-/ui/sentiment/}"

# 本地前端目录：默认是脚本所在目录的上一级/frontend
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${PROJECT_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
FRONTEND_DIR="${FRONTEND_DIR:-${PROJECT_ROOT}/frontend}"
DIST_DIR="${DIST_DIR:-${FRONTEND_DIR}/dist}"
# ==========================================

SSH_TARGET="${SSH_USER}@${SSH_HOST}"
SSH_OPTS=(-p "${SSH_PORT}" -o StrictHostKeyChecking=accept-new)

log() {
  echo -e "\033[1;32m[INFO]\033[0m $*"
}

error() {
  echo -e "\033[1;31m[ERROR]\033[0m $*" >&2
  exit 1
}

# 1. 检查目录和命令
[[ -d "${FRONTEND_DIR}" ]] || error "前端目录不存在: ${FRONTEND_DIR}"
command -v npx >/dev/null 2>&1 || error "未找到 npx，请先安装 Node.js"
command -v rsync >/dev/null 2>&1 || error "未找到 rsync，请先安装"
command -v ssh >/dev/null 2>&1 || error "未找到 ssh"

# 2. 构建前端
log "进入前端目录: ${FRONTEND_DIR}"
cd "${FRONTEND_DIR}"

log "开始构建前端，base=${BASE_PATH}"
npx vite build --base="${BASE_PATH}"

[[ -d "${DIST_DIR}" ]] || error "构建产物目录不存在: ${DIST_DIR}"

# 3. 创建远程目录并上传
log "创建远程目录: ${REMOTE_DIR}"
ssh "${SSH_OPTS[@]}" "${SSH_TARGET}" "mkdir -p '${REMOTE_DIR}'"

log "上传构建产物到 ${SSH_TARGET}:${REMOTE_DIR}"
# --delete 会删除远程目录中本地已不存在的旧文件；如不想删除，去掉该参数
rsync -avz --delete -e "ssh -p ${SSH_PORT} -o StrictHostKeyChecking=accept-new" \
  "${DIST_DIR}/" "${SSH_TARGET}:${REMOTE_DIR}/"

# 4. 重启服务器 Nginx
log "重启服务器 Nginx"
ssh "${SSH_OPTS[@]}" "${SSH_TARGET}" bash -s <<EOF
set -euo pipefail

echo "[INFO] 停止旧 Nginx 进程"
pkill -9 nginx || true

sleep 1

echo "[INFO] 启动 Nginx"
cd '${NGINX_DIR}'
./usr/sbin/nginx -c '${NGINX_CONF}'

echo "[INFO] Nginx 启动完成"
EOF

log "部署完成"
log "访问地址: http://${SSH_HOST}/ui/sentiment/"
