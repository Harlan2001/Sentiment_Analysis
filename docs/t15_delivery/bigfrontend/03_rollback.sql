-- T15 大前台生产库增量迁移回滚脚本（仅回滚本轮新增的 Sentiment_analysis.llm_usage_log.audit_json）
-- 规范遵循：docs/服务器环境与数据库操作规范.md（始终显式限定 `Sentiment_analysis`.`table`）
-- 注意：
--   1. users.agreement_version / agreement_accepted_at 在本轮迁移前已存在，严禁回滚删除；
--   2. 代码回退到旧版本时，可空列 audit_json 即使保留也不会影响旧版读写；仅在需要严格还原表结构时执行本脚本。

SET @has_audit_json = (
  SELECT COUNT(*)
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = 'Sentiment_analysis'
    AND TABLE_NAME = 'llm_usage_log'
    AND COLUMN_NAME = 'audit_json'
);
SET @sql_drop_audit_json = IF(
  @has_audit_json = 1,
  "ALTER TABLE `Sentiment_analysis`.`llm_usage_log` DROP COLUMN `audit_json`",
  'SELECT ''SKIP: Sentiment_analysis.llm_usage_log.audit_json already absent'' AS rollback_note'
);
PREPARE stmt_drop_audit_json FROM @sql_drop_audit_json;
EXECUTE stmt_drop_audit_json;
DEALLOCATE PREPARE stmt_drop_audit_json;
