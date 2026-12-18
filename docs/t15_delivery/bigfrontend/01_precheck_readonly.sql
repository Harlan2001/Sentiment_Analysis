-- T15 大前台生产库部署前只读预检（严格只读，零写入）
-- 目标环境：大前台生产库 10.253.50.134:3306 / Sentiment_analysis
-- 预期 UUID：7f678dcf-c5dd-11ec-9b10-0242ac110002（如不匹配立即停止！）
-- 规范遵循：docs/服务器环境与数据库操作规范.md（显式限定 `Sentiment_analysis`.`table`，防止同机误连 `_test` 库）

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

-- 检查活动事务（避免长事务持有 MDL 阻塞 ALTER TABLE）
SELECT
  trx_id,
  trx_state,
  trx_started,
  trx_mysql_thread_id,
  trx_is_read_only
FROM information_schema.INNODB_TRX
ORDER BY trx_started ASC
LIMIT 20;

-- 检查 task_runs 历史运行态（仅观测，不清理）
SELECT status, COUNT(*) AS cnt
FROM `Sentiment_analysis`.`task_runs`
GROUP BY status
ORDER BY status;

ROLLBACK;
