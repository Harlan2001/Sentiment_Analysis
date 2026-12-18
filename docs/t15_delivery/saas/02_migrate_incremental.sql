-- T15 京东云 SaaS 生产库最小增量迁移脚本（幂等可重入，不含任何 DROP TABLE / TRUNCATE / 数据回填）
-- 目标环境：京东云 SaaS MySQL 172.18.0.4:24336 / Sentiment_analysis (MySQL 8.0.46)
-- 规范遵循：docs/服务器环境与数据库操作规范.md（始终显式限定 `Sentiment_analysis`.`table`，不依赖 USE）
-- 执行前提：
--   1. 已在测试库 Sentiment_analysis_test 验证通过、知会相关开发，并获得用户对 T16 生产写入的二次明确批准；
--   2. 已通过 01_precheck_readonly.sql 实时核验目标库名 Sentiment_analysis、端口 24336 与实例 UUID（确认不同于大前台 UUID）；
--   3. 已完成逻辑备份并校验可恢复；
--   4. 禁止将含 DROP TABLE 的 sql/schema_full.sql 导入生产库。

-- 1) Sentiment_analysis.llm_usage_log.audit_json（可空 JSON 列，不回填历史记录）
SET @has_audit_json = (
  SELECT COUNT(*)
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = 'Sentiment_analysis'
    AND TABLE_NAME = 'llm_usage_log'
    AND COLUMN_NAME = 'audit_json'
);
SET @sql_add_audit_json = IF(
  @has_audit_json = 0,
  "ALTER TABLE `Sentiment_analysis`.`llm_usage_log` ADD COLUMN `audit_json` json DEFAULT NULL COMMENT '本地调用、供应商标识及版本化用量估算；非账单' AFTER `created_at`",
  'SELECT ''SKIP: Sentiment_analysis.llm_usage_log.audit_json already exists'' AS migration_note'
);
PREPARE stmt_add_audit_json FROM @sql_add_audit_json;
EXECUTE stmt_add_audit_json;
DEALLOCATE PREPARE stmt_add_audit_json;

-- 2) Sentiment_analysis.users.agreement_version（T01 已存在，保留幂等兜底）
SET @has_agreement_version = (
  SELECT COUNT(*)
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = 'Sentiment_analysis'
    AND TABLE_NAME = 'users'
    AND COLUMN_NAME = 'agreement_version'
);
SET @sql_add_agreement_version = IF(
  @has_agreement_version = 0,
  "ALTER TABLE `Sentiment_analysis`.`users` ADD COLUMN `agreement_version` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL COMMENT '最近签署的合规协议版本' AFTER `employee_no`",
  'SELECT ''SKIP: Sentiment_analysis.users.agreement_version already exists'' AS migration_note'
);
PREPARE stmt_add_agreement_version FROM @sql_add_agreement_version;
EXECUTE stmt_add_agreement_version;
DEALLOCATE PREPARE stmt_add_agreement_version;

-- 3) Sentiment_analysis.users.agreement_accepted_at（T01 已存在，保留幂等兜底）
SET @has_agreement_accepted_at = (
  SELECT COUNT(*)
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = 'Sentiment_analysis'
    AND TABLE_NAME = 'users'
    AND COLUMN_NAME = 'agreement_accepted_at'
);
SET @sql_add_agreement_accepted_at = IF(
  @has_agreement_accepted_at = 0,
  "ALTER TABLE `Sentiment_analysis`.`users` ADD COLUMN `agreement_accepted_at` datetime DEFAULT NULL COMMENT '最近签署合规协议时间' AFTER `agreement_version`",
  'SELECT ''SKIP: Sentiment_analysis.users.agreement_accepted_at already exists'' AS migration_note'
);
PREPARE stmt_add_agreement_accepted_at FROM @sql_add_agreement_accepted_at;
EXECUTE stmt_add_agreement_accepted_at;
DEALLOCATE PREPARE stmt_add_agreement_accepted_at;
