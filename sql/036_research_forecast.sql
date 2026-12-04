-- 036：P5 多资产预测工程域（开发/测试先行，生产需单独审核授权）

CREATE TABLE `research_forecast_dataset` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `dataset_version` varchar(96) NOT NULL,
  `target_key` varchar(255) NOT NULL,
  `qualification` varchar(32) NOT NULL,
  `builder_version` varchar(64) NOT NULL,
  `data_cutoff_at` datetime(6) DEFAULT NULL,
  `sample_count` int(11) NOT NULL DEFAULT 0,
  `excluded_count` int(11) NOT NULL DEFAULT 0,
  `config_json` json NOT NULL,
  `limitations_json` json NOT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_forecast_dataset_version` (`dataset_version`),
  KEY `idx_forecast_dataset_target` (`target_key`,`qualification`,`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P5版本化预测数据集';

CREATE TABLE `research_forecast_model` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `model_version` varchar(96) NOT NULL,
  `target_key` varchar(255) NOT NULL,
  `dataset_version` varchar(96) NOT NULL,
  `model_type` varchar(64) NOT NULL,
  `environment` varchar(32) NOT NULL,
  `status` varchar(32) NOT NULL,
  `config_json` json NOT NULL,
  `metrics_json` json NOT NULL,
  `trained_at` datetime(6) NOT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_forecast_model_version` (`model_version`),
  KEY `idx_forecast_model_target` (`target_key`,`environment`,`status`),
  CONSTRAINT `fk_forecast_model_dataset` FOREIGN KEY (`dataset_version`) REFERENCES `research_forecast_dataset` (`dataset_version`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P5模型版本；测试与正式隔离';

CREATE TABLE `research_forecast_run` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `forecast_version` varchar(96) NOT NULL,
  `target_key` varchar(255) NOT NULL,
  `asset_scope` varchar(32) NOT NULL,
  `instrument_id` varchar(64) NOT NULL,
  `target_metric` varchar(64) NOT NULL,
  `forecast_horizon` varchar(16) NOT NULL,
  `forecast_type` varchar(32) NOT NULL,
  `result_state` varchar(32) NOT NULL,
  `target_direction` varchar(16) DEFAULT NULL,
  `probability_json` json DEFAULT NULL,
  `expected_move` decimal(20,8) DEFAULT NULL,
  `prediction_interval_json` json DEFAULT NULL,
  `generated_at` datetime(6) NOT NULL,
  `data_cutoff_at` datetime(6) NOT NULL,
  `forecast_start_at` datetime(6) DEFAULT NULL,
  `forecast_end_at` datetime(6) DEFAULT NULL,
  `feature_snapshot_id` varchar(96) DEFAULT NULL,
  `dataset_version` varchar(96) DEFAULT NULL,
  `model_version` varchar(96) DEFAULT NULL,
  `prompt_version` varchar(64) DEFAULT NULL,
  `environment` varchar(32) NOT NULL,
  `provenance` varchar(32) NOT NULL,
  `evidence_json` json NOT NULL,
  `limitations_json` json NOT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_forecast_run_version` (`forecast_version`),
  KEY `idx_forecast_run_target_time` (`target_key`,`generated_at`),
  KEY `idx_forecast_run_asset_time` (`asset_scope`,`generated_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P5不可变预测或业务拒绝版本';

CREATE TABLE `research_forecast_evaluation` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `evaluation_version` varchar(96) NOT NULL,
  `target_key` varchar(255) NOT NULL,
  `model_version` varchar(96) NOT NULL,
  `dataset_version` varchar(96) NOT NULL,
  `environment` varchar(32) NOT NULL,
  `provenance` varchar(32) NOT NULL,
  `total_target_count` int(11) NOT NULL,
  `evaluated_count` int(11) NOT NULL,
  `refusal_count` int(11) NOT NULL,
  `metrics_json` json NOT NULL,
  `denominators_json` json NOT NULL,
  `limitations_json` json NOT NULL,
  `evaluated_at` datetime(6) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_forecast_evaluation_version` (`evaluation_version`),
  KEY `idx_forecast_evaluation_target` (`target_key`,`environment`,`evaluated_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='P5分类评价与独立分母';
