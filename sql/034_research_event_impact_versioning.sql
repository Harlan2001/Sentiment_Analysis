-- 034：保留多资产影响的历史重跑版本，当前详情只读取 is_current=1。
ALTER TABLE `research_event_impact`
  ADD COLUMN `task_run_id` bigint(20) DEFAULT NULL AFTER `prompt_version`,
  ADD COLUMN `is_current` tinyint(1) NOT NULL DEFAULT 1 AFTER `data_cutoff_at`,
  DROP INDEX `uk_research_impact_version`,
  ADD UNIQUE KEY `uk_research_impact_version`
    (`event_id`,`asset_scope`,`instrument_id`,`target_metric`,`model_name`,`prompt_version`,`data_cutoff_at`),
  ADD KEY `idx_research_impact_current` (`event_id`,`asset_scope`,`is_current`,`generated_at`),
  ADD KEY `idx_research_impact_task_run` (`task_run_id`);
