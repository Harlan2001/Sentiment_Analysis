#!/bin/bash
# =============================================================================
# 前端镜像部署脚本（在构建机上执行）
# 构建前端镜像 → 导出 → 传输 → 服务器 load 并重启
# 同时同步 docker-compose + 环境变量 + 定时任务脚本
#
# 用法：
#   ./scripts/deploy_frontend.sh bigfrontend   # 部署到大前台
#   ./scripts/deploy_frontend.sh saas          # 部署到 Saas（京东云，需跳板机）
#   ./scripts/deploy_frontend.sh both          # 同时部署两个服务器
# =============================================================================
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=scripts/deploy_common.sh
source "$SCRIPT_DIR/deploy_common.sh"

IMAGE_NAME="sentiment-frontend"
IMAGE_TAR="${IMAGE_NAME}.tar.gz"

deploy_to() {
    local target="$1"

    echo ""
    echo "──────────────────────────────────────"
    echo "  目标: $target → ${SERVER_USER[$target]}@${HOST[$target]}"
    echo "──────────────────────────────────────"

    # --- 构建配置文件包 ---
    echo ""
    echo "  [1/5] 构建配置文件包..."

    prepare_config_bundle "$target"
    create_bundle_tar "$target"

    echo "  ✓ 配置文件包构建完成"

    # --- 传输镜像和公共配置 ---
    echo ""
    echo "  [2/5] 传输镜像和配置文件..."

    upload_files "$target" "$IMAGE_TAR" "$BUNDLE_TAR"

    echo "  ✓ 传输完成"

    # --- 加载镜像 ---
    echo ""
    echo "  [3/5] 加载前端镜像..."

    load_docker_image "$target" "$IMAGE_TAR"

    echo "  ✓ 镜像加载完成"

    # --- 解包配置文件 ---
    echo ""
    echo "  [4/5] 解包并校验配置文件..."

    install_bundle "$target" config

    echo "  ✓ 配置文件解包完成"

    # --- 重启前端 ---
    echo ""
    echo "  [5/5] 重启前端..."

    remote_shell "$target" bash -s -- "${SERVER_PATH[$target]}" <<'REMOTE'
set -Eeuo pipefail
cd -- "$1"

echo "  重启前端容器..."
# --no-deps：前端发布不主动启动/重建 backend；新镜像通过 --force-recreate 确保生效。
docker compose up -d --no-deps --force-recreate frontend
echo ""
echo "  容器状态:"
docker compose ps
REMOTE

    echo "  注意: 本次只重建 frontend；若 .env 或 Compose 改变了 backend/mcp 配置，"
    echo "        需另行执行后端部署或重建，运行中的后端容器才会应用这些变更。"
    echo "  ✓ $target 前端部署完成"
}

# ======================== 主流程 ========================
TARGET="${1:-bigfrontend}"

echo "========================================"
echo "  Sentiment 前端镜像部署"
echo "  $(date '+%Y-%m-%d %H:%M:%S')"
echo "========================================"

# 先校验全部目标和本地配置，再执行耗时构建。
parse_targets "$TARGET"
preflight_common
require_docker_compose

# ======================== 构建前端镜像 ========================
echo ""
echo "  [构建] 编译前端镜像（--no-cache）..."
docker compose build --no-cache frontend
echo "  ✓ 镜像构建完成"

# ======================== 导出镜像 ========================
echo ""
echo "  [导出] 导出镜像..."
save_docker_image "$IMAGE_NAME" "$IMAGE_TAR"
echo "  ✓ 镜像导出完成: $IMAGE_TAR ($(du -h "$IMAGE_TAR" | cut -f1))"

for target in "${TARGETS[@]}"; do
    deploy_to "$target"
done

echo ""
echo "========================================"
echo "  全部部署完成"
echo "========================================"
