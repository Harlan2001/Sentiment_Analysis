#!/bin/bash
# =============================================================================
# 后端代码快速部署脚本（在构建机上执行）
# 传输后端代码 + docker-compose + 环境变量 + 定时任务脚本，然后重启容器
#
# 用法：
#   ./scripts/deploy_backend_code.sh bigfrontend   # 部署到大前台
#   ./scripts/deploy_backend_code.sh saas          # 部署到 Saas（京东云，需跳板机）
#   ./scripts/deploy_backend_code.sh both          # 同时部署两个服务器
# =============================================================================
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=scripts/deploy_common.sh
source "$SCRIPT_DIR/deploy_common.sh"

deploy_to() {
    local target="$1"

    echo ""
    echo "──────────────────────────────────────"
    echo "  目标: $target → ${SERVER_USER[$target]}@${HOST[$target]}"
    echo "──────────────────────────────────────"

    # --- 构建部署包 ---
    echo ""
    echo "  [1/4] 构建部署包..."

    prepare_config_bundle "$target"
    add_backend_code_to_bundle
    create_bundle_tar "$target"

    echo "  ✓ 部署包构建完成"

    # --- 传输 ---
    echo ""
    echo "  [2/4] 传输部署包..."

    upload_files "$target" "$BUNDLE_TAR"

    echo "  ✓ 传输完成"

    # --- 解包并安装公共配置 ---
    echo ""
    echo "  [3/4] 解包部署文件..."

    install_bundle "$target" code
    # 只维护本项目的受控 Cron 区块，保留用户原有其他定时任务。
    install_market_sync_cron "$target"

    echo "  ✓ 解包完成"

    # --- 重启后端 ---
    echo ""
    echo "  [4/4] 重启后端..."

    remote_shell "$target" bash -s -- "${SERVER_PATH[$target]}" <<'REMOTE'
set -Eeuo pipefail
cd -- "$1"

echo "  重启容器..."
# up 只在 compose 配置/镜像变化时重建容器；代码走 bind mount（./backend → /app/backend），
# 宿主机文件内容变化不触发重建，uvicorn 会一直跑内存里的旧代码（新路由 404）。
# 因此 up 之后必须再 restart，强制进程重新加载挂载进去的新代码。
docker compose up -d backend mcp
docker compose restart backend mcp
# 防止部署包漏文件或挂载未生效时，定时任务到夜间才暴露 ModuleNotFoundError。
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
echo "  Sentiment 后端代码部署"
echo "  $(date '+%Y-%m-%d %H:%M:%S')"
echo "========================================"

parse_targets "$TARGET"
preflight_common
preflight_backend_code

for target in "${TARGETS[@]}"; do
    deploy_to "$target"
done

echo ""
echo "========================================"
echo "  全部部署完成"
echo "========================================"
