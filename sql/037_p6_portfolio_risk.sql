-- P6: multi-asset research positions, versioned risk results, and scenarios.
-- Additive companion tables preserve the legacy RMB bond allocation/CSV contract.
-- This migration is intended for development/test databases only.

CREATE TABLE IF NOT EXISTS `research_portfolio_profiles` (
  `portfolio_id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `portfolio_mode` enum('target_allocation','simulated_position') COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'target_allocation',
  `base_currency` char(3) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'CNY',
  `hypothetical_capital` decimal(20,2) DEFAULT NULL,
  `input_source` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'manual',
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`portfolio_id`),
  CONSTRAINT `fk_research_portfolio_profile_portfolio`
    FOREIGN KEY (`portfolio_id`) REFERENCES `research_portfolios` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='P6 portfolio mode and currency companion; legacy rows remain target allocations';

CREATE TABLE IF NOT EXISTS `research_positions` (
  `id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `portfolio_id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `asset_scope` varchar(48) COLLATE utf8mb4_unicode_ci NOT NULL,
  `instrument_id` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `position_direction` enum('long','short','neutral_or_not_applicable') COLLATE utf8mb4_unicode_ci NOT NULL,
  `original_currency` char(3) COLLATE utf8mb4_unicode_ci NOT NULL,
  `target_weight` decimal(12,8) DEFAULT NULL,
  `quantity` decimal(28,8) DEFAULT NULL,
  `face_value` decimal(24,4) DEFAULT NULL,
  `market_value` decimal(24,4) DEFAULT NULL,
  `cost_basis` decimal(24,4) DEFAULT NULL,
  `contract_count` int DEFAULT NULL,
  `notional_exposure` decimal(24,4) DEFAULT NULL,
  `margin_amount` decimal(24,4) DEFAULT NULL,
  `data_as_of` datetime(6) DEFAULT NULL,
  `input_source` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL,
  `input_parameter_json` json DEFAULT NULL,
  `data_quality` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'insufficient',
  `version` int NOT NULL DEFAULT 1,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_research_position_instrument` (`portfolio_id`,`instrument_id`),
  KEY `idx_research_position_portfolio_asset` (`portfolio_id`,`asset_scope`,`id`),
  CONSTRAINT `fk_research_position_portfolio`
    FOREIGN KEY (`portfolio_id`) REFERENCES `research_portfolios` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='P6 typed target allocations and simulated positions; never real accounts';

CREATE TABLE IF NOT EXISTS `research_portfolio_versions` (
  `portfolio_id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `portfolio_version` int NOT NULL,
  `snapshot_json` json NOT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`portfolio_id`,`portfolio_version`),
  CONSTRAINT `fk_research_portfolio_version_portfolio`
    FOREIGN KEY (`portfolio_id`) REFERENCES `research_portfolios` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Immutable pre-change snapshots; current version remains in live tables';

CREATE TABLE IF NOT EXISTS `research_risk_runs` (
  `id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `portfolio_id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `portfolio_version` int NOT NULL,
  `valuation_as_of` datetime(6) NOT NULL,
  `parameter_snapshot_id` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `calculation_version` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `status` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_research_risk_run_idempotency` (`portfolio_id`,`portfolio_version`,`valuation_as_of`,`parameter_snapshot_id`,`calculation_version`),
  CONSTRAINT `fk_research_risk_run_portfolio`
    FOREIGN KEY (`portfolio_id`) REFERENCES `research_portfolios` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Immutable versioned P6 risk calculation runs';

CREATE TABLE IF NOT EXISTS `research_risk_results` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `run_id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `position_id` char(36) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `asset_scope` varchar(48) COLLATE utf8mb4_unicode_ci NOT NULL,
  `instrument_id` varchar(128) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `risk_type` varchar(48) COLLATE utf8mb4_unicode_ci NOT NULL,
  `risk_factor` varchar(80) COLLATE utf8mb4_unicode_ci NOT NULL,
  `risk_direction` varchar(80) COLLATE utf8mb4_unicode_ci NOT NULL,
  `value` decimal(28,10) DEFAULT NULL,
  `unit` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL,
  `original_currency` char(3) COLLATE utf8mb4_unicode_ci NOT NULL,
  `market` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL,
  `data_as_of` datetime(6) DEFAULT NULL,
  `parameter_source` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `parameter_version` varchar(128) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `calculation_method` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `result_state` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL,
  `data_quality` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL,
  `coverage_numerator` decimal(28,10) DEFAULT NULL,
  `coverage_denominator` decimal(28,10) DEFAULT NULL,
  `coverage_basis` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `covered_instrument_count` int NOT NULL DEFAULT 0,
  `missing_reason` varchar(500) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `assumptions_json` json DEFAULT NULL,
  `limitations_json` json DEFAULT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  KEY `idx_research_risk_result_run` (`run_id`,`risk_factor`,`id`),
  CONSTRAINT `fk_research_risk_result_run`
    FOREIGN KEY (`run_id`) REFERENCES `research_risk_runs` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='P6 risk values and explicit missing/coverage states; missing is never zero';

CREATE TABLE IF NOT EXISTS `research_scenario_definitions` (
  `id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `owner_username` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `scenario_type` enum('predefined','user_defined','historical','ai_candidate') COLLATE utf8mb4_unicode_ci NOT NULL,
  `name` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `version` int NOT NULL,
  `shock_set_json` json NOT NULL,
  `parameter_source` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL,
  `validation_state` enum('confirmed','rule_validated','candidate') COLLATE utf8mb4_unicode_ci NOT NULL,
  `effective_from` date NOT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`,`version`),
  KEY `idx_research_scenario_owner` (`owner_username`,`created_at`,`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Versioned rule, custom, historical-gated, or non-executable AI candidate scenarios';

CREATE TABLE IF NOT EXISTS `research_scenario_runs` (
  `id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `portfolio_id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `portfolio_version` int NOT NULL,
  `valuation_as_of` datetime(6) NOT NULL,
  `scenario_definition_id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `scenario_version` int NOT NULL,
  `risk_parameter_snapshot_id` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `calculation_version` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `status` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_research_scenario_run_idempotency` (`portfolio_id`,`portfolio_version`,`valuation_as_of`,`scenario_definition_id`,`scenario_version`,`risk_parameter_snapshot_id`,`calculation_version`),
  CONSTRAINT `fk_research_scenario_run_portfolio`
    FOREIGN KEY (`portfolio_id`) REFERENCES `research_portfolios` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Immutable versioned P6 scenario runs';

CREATE TABLE IF NOT EXISTS `research_scenario_results` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `run_id` char(36) COLLATE utf8mb4_unicode_ci NOT NULL,
  `position_id` char(36) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `asset_scope` varchar(48) COLLATE utf8mb4_unicode_ci NOT NULL,
  `risk_factor` varchar(80) COLLATE utf8mb4_unicode_ci NOT NULL,
  `shock_value` decimal(20,8) NOT NULL,
  `shock_unit` varchar(24) COLLATE utf8mb4_unicode_ci NOT NULL,
  `calculation_method` varchar(128) COLLATE utf8mb4_unicode_ci NOT NULL,
  `estimated_pnl` decimal(28,10) DEFAULT NULL,
  `currency` char(3) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `result_state` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL,
  `coverage_numerator` decimal(28,10) DEFAULT NULL,
  `coverage_denominator` decimal(28,10) DEFAULT NULL,
  `coverage_basis` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `assumptions_json` json DEFAULT NULL,
  `limitations_json` json DEFAULT NULL,
  `missing_reason` varchar(500) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`id`),
  KEY `idx_research_scenario_result_run` (`run_id`,`risk_factor`,`id`),
  CONSTRAINT `fk_research_scenario_result_run`
    FOREIGN KEY (`run_id`) REFERENCES `research_scenario_runs` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='P6 deterministic scenario results; AI candidates cannot write estimated PnL';
