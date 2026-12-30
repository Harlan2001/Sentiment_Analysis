# 客户可选定时同步配置模板（默认不安装、不启用）

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../../README.md)。


> **重要边界**：本项目交付定位为投研平台功能、接口契约与数据适配能力，**默认不安装任何 Cron / 定时采集 / 历史全量回填任务**。仅当客户部署明确要求周期性同步客户自有数据源或运行受控小批次分析时，才按需参考以下可选配置。

## 1. 可选前置条件

- 已在部署环境中配置客户授权接口：`CUSTOMER_MARKET_CONFIG_FILE` 及对应凭据环境变量（`CUSTOMER_MARKET_TOKEN` 等），并通过管理员 `POST /sapi/research/market-data/connection-test` 校验；
- 如启用 LLM 批处理，必须已显式审批 `P8_EXTERNAL_LLM_APPROVED=true`，并在脚本中固定传入：
  - `--since 2026-09-14`（或客户指定的滚动窗口起点，禁止全量回填历史）
  - `--max-items`（单批上限）
  - `--max-cost`（费用上限）
  - `--max-failure-rate`（失败率熔断阈值）
  - 先以 `--dry-run` 验证后再正式调度。

## 2. 可选 systemd timer / cron 示例（默认禁用）

```cron
# 示例（默认全部注释禁用，不作为上线验收门槛）：
# 仅在客户明确启用后，按工作日晚间执行受控增量批处理（带样本与费用硬上限）
# 30 20 * * 1-5 cd /opt/sentiment && uv run python scripts/run_p2_sample_batch.py --since 2026-09-14 --max-items 20 --max-cost 5.0 --max-failure-rate 0.2 >> /var/log/sentiment/p2_batch.log 2>&1
```

## 3. 停用与熔断

- 随时可将 `P8_EXTERNAL_LLM_APPROVED=false` 或将对应功能开关 `P8_FEATURE_*_ENABLED=false` 实现无代码变更秒级熔断。
