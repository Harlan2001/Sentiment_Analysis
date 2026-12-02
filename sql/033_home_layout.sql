-- Active: 1772610007313@@10.253.50.134@3306@Sentiment_analysis
-- 手工执行的结构迁移；文件名刻意不匹配本地启动的 *_workbench_*.sql 自动迁移 glob。
CREATE TABLE IF NOT EXISTS `workbench_home_layouts` (
  `owner_username` varchar(191) NOT NULL,
  `config_json` json NOT NULL,
  `revision` bigint unsigned NOT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`owner_username`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
