-- 038：P6 多资产关注、版本化监测规则及站内研究提醒（开发/测试先行）

ALTER TABLE `workbench_watchlist_items`
  MODIFY COLUMN `object_type` enum('news','event','factor','asset','instrument','macro_signal') NOT NULL;

ALTER TABLE `workbench_watchlist_items`
  ADD COLUMN `asset_type` varchar(32) DEFAULT NULL AFTER `object_id`;

ALTER TABLE `workbench_watchlist_items`
  ADD COLUMN `instrument_id` varchar(191) DEFAULT NULL AFTER `asset_type`;

ALTER TABLE `workbench_watchlist_items`
  ADD COLUMN `object_version` varchar(96) DEFAULT NULL AFTER `instrument_id`;

ALTER TABLE `workbench_watchlist_items`
  ADD COLUMN `reference_type` varchar(64) DEFAULT NULL AFTER `object_version`;

ALTER TABLE `workbench_watchlist_items`
  ADD COLUMN `reference_id` varchar(191) DEFAULT NULL AFTER `reference_type`;

CREATE TABLE IF NOT EXISTS `workbench_monitoring_rules` (
  `id` char(36) NOT NULL,
  `owner_username` varchar(191) NOT NULL,
  `watchlist_item_id` char(36) NOT NULL,
  `current_version` int(10) unsigned NOT NULL DEFAULT 1,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  `deleted_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_monitoring_rules_owner` (`owner_username`,`deleted_at`,`updated_at`),
  KEY `idx_monitoring_rules_watchlist` (`watchlist_item_id`),
  CONSTRAINT `fk_monitoring_rule_watchlist` FOREIGN KEY (`watchlist_item_id`) REFERENCES `workbench_watchlist_items` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P6账号级监测规则稳定身份';

CREATE TABLE IF NOT EXISTS `workbench_monitoring_rule_versions` (
  `id` char(36) NOT NULL,
  `rule_id` char(36) NOT NULL,
  `version` int(10) unsigned NOT NULL,
  `asset_type` varchar(32) DEFAULT NULL,
  `instrument_id` varchar(191) DEFAULT NULL,
  `metric_key` varchar(96) NOT NULL,
  `condition_type` enum('threshold','change','event') NOT NULL,
  `operator` enum('gt','gte','lt','lte','eq') DEFAULT NULL,
  `threshold_value` decimal(24,8) DEFAULT NULL,
  `threshold_unit` varchar(32) DEFAULT NULL,
  `data_source` varchar(191) NOT NULL,
  `source_frequency_seconds` int(10) unsigned NOT NULL,
  `check_frequency_seconds` int(10) unsigned NOT NULL,
  `maximum_data_age_seconds` int(10) unsigned NOT NULL,
  `user_timezone` varchar(64) NOT NULL,
  `cooldown_seconds` int(10) unsigned NOT NULL DEFAULT 0,
  `enabled` tinyint(1) NOT NULL DEFAULT 1,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_monitoring_rule_version` (`rule_id`,`version`),
  CONSTRAINT `fk_monitoring_version_rule` FOREIGN KEY (`rule_id`) REFERENCES `workbench_monitoring_rules` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P6不可变监测规则版本';

CREATE TABLE IF NOT EXISTS `workbench_monitoring_evaluations` (
  `id` char(36) NOT NULL,
  `owner_username` varchar(191) NOT NULL,
  `rule_id` char(36) NOT NULL,
  `rule_version` int(10) unsigned NOT NULL,
  `dedupe_key` char(64) NOT NULL,
  `eligible` tinyint(1) NOT NULL,
  `matched` tinyint(1) NOT NULL,
  `disposition` varchar(32) NOT NULL,
  `observed_value` decimal(24,8) DEFAULT NULL,
  `comparison_value` decimal(24,8) DEFAULT NULL,
  `data_at` datetime(6) NOT NULL,
  `acquired_at` datetime(6) NOT NULL,
  `evaluated_at` datetime(6) NOT NULL,
  `source_record_id` varchar(191) DEFAULT NULL,
  `reason` varchar(500) DEFAULT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  KEY `idx_monitoring_eval_rule_time` (`rule_id`,`evaluated_at`),
  KEY `idx_monitoring_eval_owner_time` (`owner_username`,`evaluated_at`),
  CONSTRAINT `fk_monitoring_evaluation_rule` FOREIGN KEY (`rule_id`) REFERENCES `workbench_monitoring_rules` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P6监测评价事实含抑制审计';

CREATE TABLE IF NOT EXISTS `workbench_research_alerts` (
  `id` char(36) NOT NULL,
  `owner_username` varchar(191) NOT NULL,
  `rule_id` char(36) NOT NULL,
  `rule_version` int(10) unsigned NOT NULL,
  `evaluation_id` char(36) NOT NULL,
  `dedupe_key` char(64) NOT NULL,
  `observed_value` decimal(24,8) DEFAULT NULL,
  `comparison_value` decimal(24,8) DEFAULT NULL,
  `data_source` varchar(191) NOT NULL,
  `data_at` datetime(6) NOT NULL,
  `acquired_at` datetime(6) NOT NULL,
  `evaluated_at` datetime(6) NOT NULL,
  `triggered_at` datetime(6) NOT NULL,
  `source_record_id` varchar(191) DEFAULT NULL,
  `status` enum('unread','read') NOT NULL DEFAULT 'unread',
  `read_at` datetime(6) DEFAULT NULL,
  `detail_url` varchar(500) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_research_alert_dedupe` (`owner_username`,`rule_id`,`dedupe_key`),
  KEY `idx_research_alert_owner_status` (`owner_username`,`status`,`triggered_at`),
  CONSTRAINT `fk_research_alert_rule` FOREIGN KEY (`rule_id`) REFERENCES `workbench_monitoring_rules` (`id`),
  CONSTRAINT `fk_research_alert_evaluation` FOREIGN KEY (`evaluation_id`) REFERENCES `workbench_monitoring_evaluations` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P6站内研究提醒；不触发下游金融任务';
