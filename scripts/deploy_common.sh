#!/bin/bash
# =============================================================================
# 构建机部署公共函数
# 仅由 deploy_backend_code.sh / deploy-backend-image.sh / deploy_frontend.sh
# source，不作为服务器部署包内容，也不直接执行。
# =============================================================================

set -Eeuo pipefail

# 确保非交互式脚本也能找到系统命令（WSL 兼容）
export PATH="/usr/bin:/usr/local/bin:/bin:/usr/sbin:/sbin:$PATH"

DEPLOY_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$DEPLOY_LIB_DIR")"
cd "$PROJECT_DIR"

# ======================== 服务器配置 ========================
declare -A HOST SERVER_USER SERVER_PATH IS_SAAS ENV_FILE

HOST[bigfrontend]="10.253.50.112"
SERVER_USER[bigfrontend]="admin"
SERVER_PATH[bigfrontend]="/opt/sentiment"
IS_SAAS[bigfrontend]="false"

HOST[saas]="172.18.0.23"
SERVER_USER[saas]="root"
SERVER_PATH[saas]="/data/sentiment"
IS_SAAS[saas]="true"

TARGETS=()
SSH_CMD=()
SCP_CMD=()
DEPLOY_TMPDIR=""
BUNDLE_DIR=""
BUNDLE_TAR=""
LOCAL_IMAGE_TAR=""

# ======================== 通用输出与清理 ========================
die() {
    echo "错误: $*" >&2
    exit 1
}

deploy_cleanup() {
    if [ -n "$DEPLOY_TMPDIR" ] && [ -d "$DEPLOY_TMPDIR" ]; then
        rm -rf -- "$DEPLOY_TMPDIR"
    fi
    if [ -n "$LOCAL_IMAGE_TAR" ] && [ -f "$LOCAL_IMAGE_TAR" ]; then
        rm -f -- "$LOCAL_IMAGE_TAR"
    fi
}
trap deploy_cleanup EXIT

require_command() {
    local cmd="$1"
    command -v "$cmd" >/dev/null 2>&1 || die "缺少命令: $cmd"
}

require_docker_compose() {
    require_command docker
    docker compose version >/dev/null 2>&1 \
        || die "Docker Compose v2 不可用，请检查构建机 Docker 环境"
}

# ======================== 目标与本地预检 ========================
parse_targets() {
    local target="${1:-bigfrontend}"

    case "$target" in
        both)
            TARGETS=(bigfrontend saas)
            ;;
        saas)
            TARGETS=(saas)
            ;;
        bigfrontend)
            TARGETS=(bigfrontend)
            ;;
        *)
            die "未知目标 '$target'，可选: bigfrontend | saas | both"
            ;;
    esac
}

# 在任何镜像构建或服务器变更之前，一次性检查全部目标。
preflight_common() {
    require_command ssh
    require_command scp
    require_command tar
    require_command gzip

    [ -f docker-compose.yml ] || die "缺少 docker-compose.yml"
    [ -d scripts/deploy ] || die "缺少 scripts/deploy/ 服务器脚本目录"

    local target env_path
    for target in "${TARGETS[@]}"; do
        env_path="release/${target}.env"

        # 兼容当前工作区里历史遗留的 release/Saas.env 大写命名。
        # 新构建机应统一使用 release/saas.env。
        if [ ! -f "$env_path" ] && [ "$target" = "saas" ] && [ -f release/Saas.env ]; then
            env_path="release/Saas.env"
            echo "  提示: 使用兼容文件名 release/Saas.env；建议统一重命名为 release/saas.env"
        fi

        [ -f "$env_path" ] || die "目标 $target 缺少环境配置: release/${target}.env"
        ENV_FILE["$target"]="$env_path"
    done
}

preflight_backend_code() {
    [ -f main.py ] || die "缺少 main.py"
    [ -d backend ] || die "缺少 backend/ 目录"
}

# ======================== SSH / SCP ========================
configure_connection() {
    local target="$1"
    local proxy_command

    if [ "${IS_SAAS[$target]}" = "true" ]; then
        proxy_command="ssh -p 2222 root@114.67.114.200 -W %h:%p"
        SSH_CMD=(ssh -o "ProxyCommand=$proxy_command")
        SCP_CMD=(scp -o "ProxyCommand=$proxy_command")
    else
        SSH_CMD=(ssh)
        SCP_CMD=(scp)
    fi
}

remote_shell() {
    local target="$1"
    shift

    configure_connection "$target"
    "${SSH_CMD[@]}" "${SERVER_USER[$target]}@${HOST[$target]}" "$@"
}

upload_files() {
    local target="$1"
    shift

    [ "$#" -gt 0 ] || die "upload_files 至少需要一个待传输文件"
    configure_connection "$target"
    "${SCP_CMD[@]}" "$@" \
        "${SERVER_USER[$target]}@${HOST[$target]}:${SERVER_PATH[$target]}/"
}

# ======================== 部署包构建 ========================
reset_temp_dir() {
    if [ -n "$DEPLOY_TMPDIR" ] && [ -d "$DEPLOY_TMPDIR" ]; then
        rm -rf -- "$DEPLOY_TMPDIR"
    fi
    DEPLOY_TMPDIR="$(mktemp -d "${TMPDIR:-/tmp}/sentiment-deploy.XXXXXX")"
    BUNDLE_DIR="$DEPLOY_TMPDIR/bundle"
    BUNDLE_TAR=""
    mkdir -p "$BUNDLE_DIR"
}

clean_python_cache() {
    local root="$1"
    find "$root" -type d -name '__pycache__' -prune -exec rm -rf -- {} + 2>/dev/null || true
    find "$root" -type f -name '*.pyc' -delete 2>/dev/null || true
}

normalize_script_permissions() {
    local root="$1"
    find "$root/scripts" -type f -name '*.sh' -exec chmod +x {} +
}

# 三个入口共同的配置前序：Compose + 目标环境变量 + 服务器运维脚本。
prepare_config_bundle() {
    local target="$1"
    local other_target="bigfrontend"
    local f basename newname

    reset_temp_dir

    cp docker-compose.yml "$BUNDLE_DIR/"
    cp "${ENV_FILE[$target]}" "$BUNDLE_DIR/.env"
    cp -R scripts/deploy "$BUNDLE_DIR/scripts"

    if [ "$target" = "bigfrontend" ]; then
        other_target="saas"
    fi

    rm -f "$BUNDLE_DIR/scripts/"*_"${other_target}.sh"
    for f in "$BUNDLE_DIR/scripts/"*_"${target}.sh"; do
        [ -e "$f" ] || continue
        basename="${f##*/}"
        newname="${basename%_${target}.sh}.sh"
        mv "$f" "$BUNDLE_DIR/scripts/$newname"
    done

    clean_python_cache "$BUNDLE_DIR"
    normalize_script_permissions "$BUNDLE_DIR"
}

# 仅后端代码部署需要 main.py 和 backend/。
add_backend_code_to_bundle() {
    [ -n "$BUNDLE_DIR" ] && [ -d "$BUNDLE_DIR" ] \
        || die "部署包尚未初始化，请先调用 prepare_config_bundle"

    cp -R main.py backend "$BUNDLE_DIR/"
    clean_python_cache "$BUNDLE_DIR"
}

create_bundle_tar() {
    local target="$1"

    [ -n "$BUNDLE_DIR" ] && [ -d "$BUNDLE_DIR" ] \
        || die "部署包尚未初始化，请先调用 prepare_config_bundle"

    BUNDLE_TAR="$DEPLOY_TMPDIR/sentiment-deploy-${target}.tar.gz"
    tar -czf "$BUNDLE_TAR" -C "$BUNDLE_DIR" .
}

# ======================== 远端安装与镜像加载 ========================
# mode=code：额外替换 main.py / backend；mode=config：只替换公共配置。
install_bundle() {
    local target="$1"
    local mode="$2"
    local tar_name

    case "$mode" in
        code|config) ;;
        *) die "install_bundle 模式必须是 code 或 config，实际为: $mode" ;;
    esac
    [ -n "$BUNDLE_TAR" ] || die "部署包尚未打包"
    tar_name="${BUNDLE_TAR##*/}"

    remote_shell "$target" bash -s -- \
        "${SERVER_PATH[$target]}" "$tar_name" "$mode" <<'REMOTE'
set -Eeuo pipefail

SERVER_PATH="$1"
TARBALL="$2"
MODE="$3"

cd -- "$SERVER_PATH"
test -f "$TARBALL"
tar -tzf "$TARBALL" >/dev/null

command -v docker >/dev/null 2>&1 || {
    echo "远端缺少 docker 命令" >&2
    exit 1
}
docker compose version >/dev/null 2>&1 || {
    echo "远端 Docker Compose v2 不可用" >&2
    exit 1
}

# 只删除受管路径；data/ logs/ models/ 等持久化目录不在此包内。
if [ "$MODE" = "code" ]; then
    rm -rf -- main.py backend
fi
rm -rf -- docker-compose.yml .env scripts
tar -xzf "$TARBALL"

test -f docker-compose.yml
test -f .env
test -d scripts
if [ "$MODE" = "code" ]; then
    test -f main.py
    test -d backend
fi

find scripts -type f -name '*.sh' -exec chmod +x {} +

# 在重启任何容器前发现 Compose / env_file 配置错误。
docker compose config -q

rm -f -- "$TARBALL"
echo "  ✓ 公共配置已安装并通过 Compose 校验"
REMOTE
}

install_market_sync_cron() {
    local target="$1"

    remote_shell "$target" bash -s -- "${SERVER_PATH[$target]}" <<'REMOTE'
set -Eeuo pipefail
cd -- "$1"
test -r scripts/install_market_sync_cron.sh
bash scripts/install_market_sync_cron.sh
REMOTE
}

load_docker_image() {
    local target="$1"
    local image_tar="$2"

    remote_shell "$target" bash -s -- \
        "${SERVER_PATH[$target]}" "$image_tar" <<'REMOTE'
set -Eeuo pipefail

SERVER_PATH="$1"
IMAGE_TAR="$2"

cd -- "$SERVER_PATH"
test -f "$IMAGE_TAR"
gunzip -c -- "$IMAGE_TAR" | docker load
rm -f -- "$IMAGE_TAR"
REMOTE
}

save_docker_image() {
    local image="$1"
    local output="$2"

    LOCAL_IMAGE_TAR="$output"
    docker save "${image}:latest" | gzip > "$output"
}
