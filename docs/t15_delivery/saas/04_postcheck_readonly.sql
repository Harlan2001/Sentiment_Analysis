-- T15 京东云 SaaS 生产库迁移后只读验收脚本（严格只读）
-- 规范遵循：docs/服务器环境与数据库操作规范.md（始终显式限定 `Sentiment_analysis`.`table`）

START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY;

SELECT
  DATABASE() AS current_db,
  'Sentiment_analysis' AS expected_db,
  @@version AS mysql_version,
  @@server_uuid AS server_uuid,
  NOW() AS verified_at;

-- 预期：94 张基础表、1,178 列（较迁移前 +1 列 llm_usage_log.audit_json）
SELECT
  (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'Sentiment_analysis' AND TABLE_TYPE = 'BASE TABLE') AS base_table_count,
  (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = 'Sentiment_analysis') AS total_column_count;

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
    (TABLE_NAME = 'llm_usage_log' AND COLUMN_NAME = 'audit_json')
    OR (TABLE_NAME = 'users' AND COLUMN_NAME IN ('agreement_version', 'agreement_accepted_at'))
  )
ORDER BY TABLE_NAME, ORDINAL_POSITION;

-- 核对历史数据零丢失且未伪造/回填 audit_json
SELECT
  COUNT(*) AS llm_usage_log_total,
  SUM(CASE WHEN audit_json IS NOT NULL THEN 1 ELSE 0 END) AS llm_usage_log_with_audit
FROM `Sentiment_analysis`.`llm_usage_log`;

SELECT COUNT(*) AS users_total FROM `Sentiment_analysis`.`users`;

ROLLBACK;
