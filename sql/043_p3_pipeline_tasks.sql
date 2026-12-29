-- P3 uses the existing AI dispatcher. Apply to an explicitly selected test DB first.
CREATE TABLE IF NOT EXISTS `research_factor_analysis_task` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `task_key` varchar(96) COLLATE utf8mb4_unicode_ci NOT NULL,
  `news_id` bigint(20) unsigned NOT NULL,
  `event_id` bigint(20) NOT NULL,
  `p2_run_id` bigint(20) NOT NULL,
  `owner_username` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `context_sha256` char(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `requested_model` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `reviewer_model` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `provider_model` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `reviewer_provider_model` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `pipeline_version` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `prompt_sha256` char(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `status` varchar(24) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'draft',
  `stage` varchar(48) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `error_message` varchar(1000) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `queued_at` datetime(6) DEFAULT NULL,
  `lease_token` char(36) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `lease_expires_at` datetime(6) DEFAULT NULL,
  `active_run_id` bigint(20) DEFAULT NULL,
  `retry_count` int(11) NOT NULL DEFAULT '0',
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  `completed_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_factor_analysis_input` (`task_key`),
  KEY `idx_factor_analysis_queue` (`status`,`queued_at`,`id`),
  KEY `idx_factor_analysis_event` (`event_id`,`id`),
  KEY `idx_factor_analysis_owner` (`owner_username`,`updated_at`,`id`),
  CONSTRAINT `fk_factor_analysis_news` FOREIGN KEY (`news_id`) REFERENCES `news` (`id`),
  CONSTRAINT `fk_factor_analysis_event` FOREIGN KEY (`event_id`) REFERENCES `research_public_event` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P3因子分析领域任务';

ALTER TABLE `research_factor_event`
  DROP INDEX `uk_research_factor_event_dedup`,
  ADD UNIQUE KEY `uk_research_factor_event_dedup`
    (`event_id`,`factor_id`,`raw_label_hash`,`asset_scope`,`instrument_id`,
     `target_metric`,`horizon`,`model_name`,`prompt_version`,`impact_assessment_id`);
