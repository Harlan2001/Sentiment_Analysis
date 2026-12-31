# 可选新闻分析补偿任务

新闻入库后由爬虫触发分析。需要定时补偿时，按[部署与定时任务指南](../部署与定时任务指南.md)部署对应环境的脚本，并在该环境启用一条 cron 规则。

```cron
# 大前台
# 0 23 * * * /opt/sentiment/scripts/analysis_fallback.sh
# SaaS
# 0 23 * * * /data/sentiment/scripts/analysis_fallback.sh
```

脚本会实际提交任务，后续模型调用可能产生费用。停用对应 cron 可停止后续定时提交，已经入队的任务和爬虫触发的分析不受影响。
