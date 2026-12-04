#!/bin/bash
# 四资产官方市场数据同步；由 install_market_sync_cron.sh 写入用户 crontab。
set -u

WORKDIR="${WORKDIR:-/data/sentiment}"
LOG_FILE="${LOG_FILE:-/data/sentiment/logs/sentiment-market-sync.log}"
MODE="${1:-all}"

case "$MODE" in
  domestic)
    ASSETS="cn_gov_bond,credit_bond,cn_treasury_futures"
    ;;
  us)
    ASSETS="us_treasury"
    ;;
  all)
    ASSETS="cn_gov_bond,credit_bond,cn_treasury_futures,us_treasury"
    ;;
  *)
    echo "未知同步模式: $MODE（可选 domestic/us/all）" >&2
    exit 2
    ;;
esac

mkdir -p "$(dirname "$LOG_FILE")"
cd "$WORKDIR" || exit 1

echo "[$(date '+%Y-%m-%d %H:%M:%S')] market sync start mode=$MODE assets=$ASSETS" >> "$LOG_FILE"
if docker compose exec -T backend /app/.venv/bin/python -m backend.tools.market_sync \
  --assets "$ASSETS" >> "$LOG_FILE" 2>&1; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] market sync success mode=$MODE" >> "$LOG_FILE"
  exit 0
else
  exit_code=$?
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] market sync partial/failed mode=$MODE exit=$exit_code" >> "$LOG_FILE"
  exit "$exit_code"
fi
