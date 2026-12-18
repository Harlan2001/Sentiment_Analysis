#!/bin/bash
# Sentiment 分析补偿预览（SAAS）：T04 仅 dry-run，未授权生产执行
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

# 执行兜底补偿任务
# model_missing：仅预览缺少当前配置模型的新闻；硬边界为 2026-09-14。
# T04 不安装/启动此脚本的定时任务，也不启用生产回填。
docker compose exec -T backend /app/.venv/bin/python -m backend.analysis.analyzer_runner \
  --dry-run \
  --mode model_missing \
  --start-time '2026-09-14 00:00:00' \
  --batch-size 20 \
  --limit 1000 \
  >> "$LOG_FILE" 2>&1

exit_code=$?

if [ $exit_code -eq 0 ]; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Analysis fallback dry-run completed (no writes or LLM requests)." >> "$LOG_FILE"
else
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Analysis fallback compensation failed with exit code $exit_code." >> "$LOG_FILE"
  exit 1
fi
