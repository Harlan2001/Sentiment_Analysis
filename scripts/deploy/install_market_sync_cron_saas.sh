#!/bin/bash
# 幂等维护本项目的市场数据 Cron 区块，不覆盖用户已有的其他任务。
set -e

command -v crontab >/dev/null 2>&1 || {
  echo "未找到 crontab，请先在服务器安装并启动 cron 服务" >&2
  exit 1
}

BEGIN_MARKER="# BEGIN SENTIMENT MARKET SYNC"
END_MARKER="# END SENTIMENT MARKET SYNC"
SCRIPT="/data/sentiment/scripts/market_sync.sh"
CURRENT="$(crontab -l 2>/dev/null || true)"
FILTERED="$(printf '%s\n' "$CURRENT" \
  | sed "\|$BEGIN_MARKER|,\|$END_MARKER|d" \
  | sed '\|/data/sentiment/\(scripts/\)\?yield_update\.sh|d')"

{
  printf '%s\n' "$FILTERED"
  echo "$BEGIN_MARKER"
  echo "CRON_TZ=Asia/Shanghai"
  echo "0 20 * * 1-5 /bin/bash $SCRIPT domestic"
  echo "0 9 * * 2-6 /bin/bash $SCRIPT us"
  echo "$END_MARKER"
} | awk 'NF || previous_nf { print } { previous_nf = NF }' | crontab -

echo "市场数据定时任务已配置：国内资产工作日20:00，美债周二至周六09:00（Asia/Shanghai）"
