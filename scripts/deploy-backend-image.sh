#!/bin/bash
# =============================================================================
# 后端镜像部署脚本（在构建机上执行）
# 构建后端镜像 → 导出 → 传输 → 服务器 load 并重启后端
# 同时传输 docker-compose + 环境变量 + 定时任务脚本
#
# 用法：
#   ./scripts/deploy-backend-image.sh bigfrontend  # 部署到大前台
#   ./scripts/deploy-backend-image.sh saas         # 部署到 Saas（京东云，需跳板机）
#   ./scripts/deploy-backend-image.sh both         # 同时部署两个服务器
# =============================================================================
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=scripts/deploy_common.sh
source "$SCRIPT_DIR/deploy_common.sh"

BE_TAR="sentiment-backend.tar.gz"

deploy_images_to() {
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

    # --- 传输后端镜像 + 配置文件 ---
    echo ""
    echo "  [2/5] 传输后端镜像和配置文件..."

    upload_files "$target" "$BE_TAR" "$BUNDLE_TAR"

    echo "  ✓ 传输完成 (后端: $(du -h "$BE_TAR" | cut -f1))"

    # --- 加载镜像 ---
    echo ""
    echo "  [3/5] 加载后端镜像..."

    load_docker_image "$target" "$BE_TAR"

    echo "  ✓ 镜像加载完成"

    # --- 解包配置文件 ---
    echo ""
    echo "  [4/5] 解包并校验配置文件..."

    install_bundle "$target" config
    # 只维护本项目的受控 Cron 区块，保留用户原有其他定时任务。
    install_market_sync_cron "$target"

    echo "  ✓ 配置文件解包完成"

    # --- 重启服务 ---
    echo ""
    echo "  [5/5] 重启服务..."

    remote_shell "$target" bash -s -- "${SERVER_PATH[$target]}" <<'REMOTE'
set -Eeuo pipefail
cd -- "$1"

docker compose up -d --no-deps --force-recreate backend
docker compose exec -T backend test -r /app/scripts/recompute_news_importance.py
echo ""
echo "  容器状态:"
docker compose ps
REMOTE

    echo "  ✓ $target 部署完成"
}

# ======================== 主流程 ========================
TARGET="${1:-bigfrontend}"

echo "========================================"
echo "  后端镜像部署"
echo "  $(date '+%Y-%m-%d %H:%M:%S')"
echo "========================================"

# 先校验全部目标和本地配置，再执行耗时构建。
parse_targets "$TARGET"
preflight_common
require_docker_compose

# 1. 构建后端镜像（用 --build-arg 破坏源码层缓存）
echo ""
echo "=== [构建] 构建后端镜像 ==="
docker compose build --build-arg CACHEBUST="$(date +%s)" --progress=plain backend

# 2. 导出镜像
echo ""
echo "=== [导出] 导出镜像 ==="
save_docker_image sentiment-backend "$BE_TAR"

echo "  后端镜像: $(du -h "$BE_TAR" | cut -f1)"

# 3. 部署到目标服务器
echo ""
echo "=== [部署] 传输并部署 ==="

for target in "${TARGETS[@]}"; do
    deploy_images_to "$target"
done

echo ""
echo "========================================"
echo "  后端镜像部署完成"
echo "========================================"
