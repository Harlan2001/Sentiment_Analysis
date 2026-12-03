-- 033：阶段二公共事件、证据与多资产影响分析
--
-- 新闻原文、旧 analysis 与 news_factor 保持不变。本迁移只新增 P2 领域表：
-- 同一公共事件可关联多份证据，每个资产/标的的影响结论独立保存。

CREATE TABLE `research_event_family` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `canonical_key` char(64) NOT NULL COMMENT '事件族稳定指纹',
  `title` varchar(512) NOT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_research_event_family_key` (`canonical_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='公共事件族';

CREATE TABLE `research_public_event` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `family_id` bigint(20) DEFAULT NULL,
  `parent_event_id` bigint(20) DEFAULT NULL COMMENT '明确后续进展所对应的父事件',
  `canonical_key` char(64) NOT NULL COMMENT '公共事件稳定指纹',
  `canonical_title` varchar(512) NOT NULL,
  `event_type` varchar(64) NOT NULL,
  `fact_state` varchar(48) NOT NULL COMMENT 'fact/opinion/prediction/market_expectation/confirmed_arrangement',
  `summary` text,
  `event_time` datetime(6) DEFAULT NULL,
  `event_time_precision` varchar(16) NOT NULL DEFAULT 'unknown',
  `published_at` datetime(6) DEFAULT NULL,
  `available_at` datetime(6) NOT NULL,
  `source_timezone` varchar(64) NOT NULL DEFAULT 'Asia/Shanghai',
  `dedup_version` varchar(32) NOT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_research_public_event_key` (`canonical_key`),
  KEY `idx_research_event_family` (`family_id`,`event_time`),
  KEY `idx_research_event_available` (`available_at`,`id`),
  CONSTRAINT `fk_research_event_family` FOREIGN KEY (`family_id`) REFERENCES `research_event_family` (`id`),
  CONSTRAINT `fk_research_event_parent` FOREIGN KEY (`parent_event_id`) REFERENCES `research_public_event` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='去重后的公共事件';

CREATE TABLE `research_evidence_item` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `evidence_type` varchar(32) NOT NULL COMMENT 'news/policy/report/manual',
  `source_table` varchar(64) NOT NULL,
  `source_id` varchar(128) NOT NULL,
  `source_version` varchar(64) NOT NULL,
  `source_name` varchar(128) DEFAULT NULL,
  `source_url` varchar(2048) DEFAULT NULL,
  `content_nature` varchar(48) NOT NULL,
  `title` varchar(512) NOT NULL,
  `excerpt` text NOT NULL,
  `published_at` datetime(6) DEFAULT NULL,
  `available_at` datetime(6) NOT NULL,
  `ingested_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `content_hash` char(64) NOT NULL,
  `authorization_scope` varchar(32) NOT NULL DEFAULT 'internal',
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_research_evidence_version` (`source_table`,`source_id`,`source_version`),
  KEY `idx_research_evidence_time` (`available_at`,`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='可追溯证据版本';

CREATE TABLE `research_event_evidence_link` (
  `event_id` bigint(20) NOT NULL,
  `evidence_id` bigint(20) NOT NULL,
  `relationship` varchar(32) NOT NULL DEFAULT 'supports',
  `quote_text` text,
  `location_json` json DEFAULT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`event_id`,`evidence_id`,`relationship`),
  KEY `idx_research_event_evidence_item` (`evidence_id`),
  CONSTRAINT `fk_research_link_event` FOREIGN KEY (`event_id`) REFERENCES `research_public_event` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_research_link_evidence` FOREIGN KEY (`evidence_id`) REFERENCES `research_evidence_item` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='事件与证据的多对多引用';

CREATE TABLE `research_event_impact` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `event_id` bigint(20) NOT NULL,
  `asset_scope` varchar(32) NOT NULL COMMENT 'cgb/credit/futures/ust',
  `instrument_id` varchar(64) NOT NULL DEFAULT 'ALL',
  `target_metric` varchar(64) NOT NULL,
  `target_direction` varchar(32) DEFAULT NULL COMMENT 'up/down/flat',
  `market_effect` varchar(32) DEFAULT NULL COMMENT 'bullish/bearish/neutral',
  `analysis_state` varchar(48) NOT NULL,
  `horizon` varchar(32) DEFAULT NULL,
  `strength` decimal(5,4) DEFAULT NULL,
  `confidence` decimal(5,4) DEFAULT NULL,
  `reason` text,
  `transmission_path_json` json DEFAULT NULL,
  `decomposition_json` json DEFAULT NULL,
  `invalidations_json` json DEFAULT NULL,
  `evidence_ids_json` json DEFAULT NULL,
  `model_name` varchar(64) NOT NULL,
  `provider_model` varchar(128) NOT NULL,
  `prompt_version` varchar(64) NOT NULL,
  `data_cutoff_at` datetime(6) NOT NULL,
  `generated_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_research_impact_version` (`event_id`,`asset_scope`,`instrument_id`,`target_metric`,`model_name`,`prompt_version`),
  KEY `idx_research_impact_event_asset` (`event_id`,`asset_scope`,`analysis_state`),
  KEY `idx_research_impact_asset_direction` (`asset_scope`,`market_effect`,`generated_at`),
  CONSTRAINT `fk_research_impact_event` FOREIGN KEY (`event_id`) REFERENCES `research_public_event` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='四资产独立事件影响';

CREATE TABLE `research_event_analysis_task` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `news_id` bigint(20) unsigned NOT NULL,
  `event_id` bigint(20) DEFAULT NULL,
  `owner_username` varchar(64) NOT NULL DEFAULT 'admin',
  `status` varchar(24) NOT NULL DEFAULT 'draft',
  `stage` varchar(48) DEFAULT NULL,
  `requested_model` varchar(128) DEFAULT NULL,
  `prompt_version` varchar(64) NOT NULL,
  `queued_at` datetime(6) DEFAULT NULL,
  `lease_token` char(36) DEFAULT NULL,
  `lease_expires_at` datetime(6) DEFAULT NULL,
  `active_run_id` bigint(20) DEFAULT NULL,
  `retry_count` int(11) NOT NULL DEFAULT 0,
  `error_message` varchar(1000) DEFAULT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  `completed_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_research_event_task_news` (`news_id`),
  KEY `idx_research_event_task_queue` (`status`,`queued_at`,`id`),
  KEY `idx_research_event_task_lease` (`lease_token`),
  KEY `idx_research_event_task_owner` (`owner_username`,`updated_at`,`id`),
  CONSTRAINT `fk_research_event_task_news` FOREIGN KEY (`news_id`) REFERENCES `news` (`id`),
  CONSTRAINT `fk_research_event_task_event` FOREIGN KEY (`event_id`) REFERENCES `research_public_event` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='公共事件分析任务';
