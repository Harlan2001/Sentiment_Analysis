-- 041_user_agreement_columns.sql
-- 为 users 表增量补充轻量化合规协议签署字段（MySQL 5.7 / 8.0 幂等兼容）。
-- 执行前请先显式 USE 目标库。

SET @db_name = DATABASE();

SET @has_agreement_version = (
  SELECT COUNT(*)
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = @db_name
    AND TABLE_NAME = 'users'
    AND COLUMN_NAME = 'agreement_version'
);

SET @sql_add_version = IF(
  @has_agreement_version = 0,
  "ALTER TABLE `users` ADD COLUMN `agreement_version` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL COMMENT '最近签署的合规协议版本' AFTER `employee_no`",
  'SELECT 1'
);
PREPARE stmt_add_version FROM @sql_add_version;
EXECUTE stmt_add_version;
DEALLOCATE PREPARE stmt_add_version;

SET @has_agreement_accepted_at = (
  SELECT COUNT(*)
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = @db_name
    AND TABLE_NAME = 'users'
    AND COLUMN_NAME = 'agreement_accepted_at'
);

SET @sql_add_accepted_at = IF(
  @has_agreement_accepted_at = 0,
  "ALTER TABLE `users` ADD COLUMN `agreement_accepted_at` datetime DEFAULT NULL COMMENT '最近签署合规协议时间' AFTER `agreement_version`",
  'SELECT 1'
);
PREPARE stmt_add_accepted_at FROM @sql_add_accepted_at;
EXECUTE stmt_add_accepted_at;
DEALLOCATE PREPARE stmt_add_accepted_at;
