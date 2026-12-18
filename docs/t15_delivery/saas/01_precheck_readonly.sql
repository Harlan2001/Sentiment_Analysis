-- T15 京东云 SaaS 生产库部署前只读预检（严格只读，零写入）
-- 目标环境：京东云 SaaS MySQL 172.18.0.4:24336 / Sentiment_analysis（经 114.67.114.200:2222 SSH 隧道，账号 zl_dev）
-- 规范遵循：docs/服务器环境与数据库操作规范.md（始终显式限定 `Sentiment_analysis`.`table`，不依赖 USE）
-- 说明：T01 实测 SaaS 账号无 information_schema.INNODB_TRX 权限（errno 1227），故本脚本仅查基础元数据和库表计数。

START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY;

SELECT
  DATABASE() AS current_db,
  'Sentiment_analysis' AS expected_db,
  @@hostname AS server_host,
  @@port AS server_port,
  @@version AS mysql_version,
  @@server_uuid AS server_uuid,
  NOW() AS checked_at;

SELECT
  COUNT(*) AS base_table_count
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = 'Sentiment_analysis'
  AND TABLE_TYPE = 'BASE TABLE';

SELECT
  COUNT(*) AS total_column_count
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = 'Sentiment_analysis';

SELECT
  TABLE_NAME,
  ENGINE,
  TABLE_ROWS,
  ROUND(DATA_LENGTH / 1024, 1) AS data_kb,
  ROUND(INDEX_LENGTH / 1024, 1) AS index_kb,
  TABLE_COLLATION
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = 'Sentiment_analysis'
  AND TABLE_NAME IN ('users', 'llm_usage_log', 'task_runs', 'daily_news_summary_tasks')
ORDER BY TABLE_NAME;

SELECT
  TABLE_NAME,
  COLUMN_NAME,
  COLUMN_TYPE,
  IS_NULLABLE,
  COLUMN_DEFAULT,
  COLUMN_COMMENT
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = 'Sentiment_analysis'
  AND (
    (TABLE_NAME = 'users' AND COLUMN_NAME IN ('agreement_version', 'agreement_accepted_at'))
    OR (TABLE_NAME = 'llm_usage_log' AND COLUMN_NAME = 'audit_json')
  )
ORDER BY TABLE_NAME, ORDINAL_POSITION;

SELECT
  (SELECT COUNT(*) FROM `Sentiment_analysis`.`users`) AS users_exact_rows,
  (SELECT COUNT(*) FROM `Sentiment_analysis`.`llm_usage_log`) AS llm_usage_log_exact_rows;

-- 仅观测 task_runs 状态分布，不清理历史 running 记录
SELECT status, COUNT(*) AS cnt
FROM `Sentiment_analysis`.`task_runs`
GROUP BY status
ORDER BY status;

ROLLBACK;
