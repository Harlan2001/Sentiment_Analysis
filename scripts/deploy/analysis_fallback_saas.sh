#!/bin/bash
# Sentiment 分析补偿（SAAS）
# 建议执行时间：每天 23:00
# 部署后用法：./analysis_fallback.sh
# 或在 crontab 中：0 23 * * * /data/sentiment/scripts/analysis_fallback.sh

set -e

# 配置工作目录
# 允许通过环境变量覆盖，便于测试/灰度验证
WORKDIR="${WORKDIR:-/data/sentiment}"
LOG_FILE="${LOG_FILE:-/data/sentiment/logs/sentiment-fallback.log}"

# 如果 LOG_FILE 目录不存在，创建它；日志文件本身会在首次写入时自动创建
mkdir -p "$(dirname "$LOG_FILE")"

cd "$WORKDIR" || exit 1

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting analysis fallback compensation task..." >> "$LOG_FILE"

# 同一北京时间日期的重复调用复用同一批次。
key="analysis-fallback-$(TZ=Asia/Shanghai date +%F)"
exit_code=0
docker compose exec -T backend /app/.venv/bin/python -m backend.analysis.analyzer_runner \
  --execute \
  --idempotency-key "$key" \
  --mode model_missing \
  --batch-size 20 \
  >> "$LOG_FILE" 2>&1 || exit_code=$?

if [ "$exit_code" -eq 0 ]; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Analysis fallback submitted." >> "$LOG_FILE"
else
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Analysis fallback failed with exit code $exit_code." >> "$LOG_FILE"
  exit "$exit_code"
fi
