-- 2026-12-09 双生产库结构对齐脚本（MySQL 5.7/8.0 兼容）。
--
-- 本文件只定义经审阅后可执行的增量迁移；合并或测试不会自动执行它。
-- 生产环境执行前必须备份、显式选择目标库，并取得单独授权。

DELIMITER $$

DROP PROCEDURE IF EXISTS `apply_040_prod_schema_parity`$$
CREATE PROCEDURE `apply_040_prod_schema_parity`()
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'ai_strategy_messages'
      AND COLUMN_NAME = 'validation_json'
  ) THEN
    ALTER TABLE `ai_strategy_messages`
      ADD COLUMN `validation_json` JSON DEFAULT NULL COMMENT '我方验收门结论';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'research_report'
      AND COLUMN_NAME = 'asset_class'
  ) THEN
    ALTER TABLE `research_report`
      ADD COLUMN `asset_class` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'research_report'
      AND COLUMN_NAME = 'target_products'
  ) THEN
    ALTER TABLE `research_report`
      ADD COLUMN `target_products` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'research_report'
      AND COLUMN_NAME = 'analyst_name'
  ) THEN
    ALTER TABLE `research_report`
      ADD COLUMN `analyst_name` varchar(128) COLLATE utf8mb4_unicode_ci DEFAULT NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'research_report'
      AND COLUMN_NAME = 'wechat_article_id'
  ) THEN
    ALTER TABLE `research_report`
      ADD COLUMN `wechat_article_id` bigint(20) DEFAULT NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'research_report'
      AND COLUMN_NAME = 'report_factor_ids'
  ) THEN
    ALTER TABLE `research_report`
      ADD COLUMN `report_factor_ids` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'research_report'
      AND INDEX_NAME = 'idx_asset_class'
  ) THEN
    ALTER TABLE `research_report`
      ADD INDEX `idx_asset_class` (`asset_class`);
  END IF;
END$$

CALL `apply_040_prod_schema_parity`()$$
DROP PROCEDURE `apply_040_prod_schema_parity`$$

DELIMITER ;

-- 先脱离旧 ENUM 再映射角色，避免枚举序号重排影响现有数据。
ALTER TABLE `workbench_project_members`
    MODIFY COLUMN `role` varchar(16) NOT NULL;
UPDATE `workbench_project_members`
    SET `role` = 'manager' WHERE `role` = 'owner';
UPDATE `workbench_project_members`
    SET `role` = 'editor' WHERE `role` = 'viewer';
ALTER TABLE `workbench_project_members`
    MODIFY COLUMN `role` enum('manager', 'editor') NOT NULL;

-- 统一数据库及历史表排序规则。CONVERT TO 会重建表，应在低峰期执行。
ALTER DATABASE CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
ALTER TABLE `dashboard_metric_cache`
    CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
ALTER TABLE `dashboard_snapshot`
    CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
ALTER TABLE `user_behavior_profile`
    CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
ALTER TABLE `user_page_view`
    CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
ALTER TABLE `user_session`
    CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
