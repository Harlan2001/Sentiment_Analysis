-- P7 策略能力、情报包、业务版本与技术执行尝试。
-- 仅允许开发/测试数据库执行；生产迁移需单独审核和授权。

CREATE TABLE IF NOT EXISTS `research_strategy_requirements` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `owner_username` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `name` varchar(255) COLLATE utf8mb4_unicode_ci NOT NULL,
  `instrument_code` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `asset_scope` varchar(48) COLLATE utf8mb4_unicode_ci NOT NULL,
  `status` enum('draft','confirmed','retired') COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'draft',
  `current_business_version` int NOT NULL DEFAULT 0,
  `requirement_json` json NOT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  KEY `idx_research_strategy_requirement_owner` (`owner_username`,`updated_at`,`id`),
  KEY `idx_research_strategy_requirement_instrument` (`instrument_code`,`status`,`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P7 structured strategy requirements';

CREATE TABLE IF NOT EXISTS `research_strategy_intelligence_packages` (
  `id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `owner_username` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `requirement_id` bigint unsigned NOT NULL,
  `package_version` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `data_cutoff` datetime(6) NOT NULL,
  `package_json` json NOT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_research_strategy_intelligence_version` (`requirement_id`,`package_version`),
  KEY `idx_research_strategy_intelligence_owner` (`owner_username`,`created_at`,`id`),
  CONSTRAINT `fk_research_strategy_intelligence_requirement` FOREIGN KEY (`requirement_id`) REFERENCES `research_strategy_requirements` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P7 time-qualified strategy intelligence packages';

CREATE TABLE IF NOT EXISTS `research_strategy_versions` (
  `id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `owner_username` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `requirement_id` bigint unsigned NOT NULL,
  `business_version` int NOT NULL,
  `content_hash` char(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `intelligence_package_version` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `code` longtext COLLATE utf8mb4_unicode_ci NOT NULL,
  `code_review_state` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `artifact_json` json NOT NULL,
  `lifecycle_state` enum('draft','confirmed','retired') COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'draft',
  `confirmed_at` datetime(6) DEFAULT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_research_strategy_business_version` (`requirement_id`,`business_version`),
  UNIQUE KEY `uq_research_strategy_content_hash` (`requirement_id`,`content_hash`),
  KEY `idx_research_strategy_version_owner` (`owner_username`,`created_at`,`id`),
  CONSTRAINT `fk_research_strategy_version_requirement` FOREIGN KEY (`requirement_id`) REFERENCES `research_strategy_requirements` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P7 immutable business strategy versions';

CREATE TABLE IF NOT EXISTS `research_strategy_execution_attempts` (
  `id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `owner_username` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `strategy_version_id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `attempt_no` int NOT NULL,
  `execution_class` enum('diagnostic','experimental','formal') COLLATE utf8mb4_unicode_ci NOT NULL,
  `idempotency_key` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `sandbox_profile` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `network_policy` enum('deny_all','dream_only') COLLATE utf8mb4_unicode_ci NOT NULL,
  `timeout_seconds` int NOT NULL,
  `memory_limit_mb` int NOT NULL,
  `status` enum('queued','running','succeeded','failed','timed_out','rejected') COLLATE utf8mb4_unicode_ci NOT NULL,
  `failure_reason` varchar(1000) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `finished_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_research_strategy_attempt_no` (`strategy_version_id`,`attempt_no`),
  UNIQUE KEY `uq_research_strategy_attempt_idempotency` (`owner_username`,`idempotency_key`),
  KEY `idx_research_strategy_attempt_owner` (`owner_username`,`created_at`,`id`),
  CONSTRAINT `fk_research_strategy_attempt_version` FOREIGN KEY (`strategy_version_id`) REFERENCES `research_strategy_versions` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P7 technical execution attempts separated from business versions';

CREATE TABLE IF NOT EXISTS `research_formal_backtest_results` (
  `id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `owner_username` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `attempt_id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `evidence_json` json NOT NULL,
  `assessment_json` json NOT NULL,
  `formal_result` tinyint(1) NOT NULL DEFAULT 0,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_research_formal_backtest_attempt` (`attempt_id`),
  KEY `idx_research_formal_backtest_owner` (`owner_username`,`created_at`,`id`),
  CONSTRAINT `fk_research_formal_backtest_attempt` FOREIGN KEY (`attempt_id`) REFERENCES `research_strategy_execution_attempts` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P7 evidence and independent quality/performance assessment';
