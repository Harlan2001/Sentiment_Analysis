-- 新闻债券分析 Prompt Chaining：前端展示三阶段中间结果。
-- checkpoint 最终结构对应 langgraph-checkpoint-mysql 3.0.0 的 22 个迁移（v0-v21）。
-- 直接建最终结构可避开旧版迁移中“MD5 生成列”的 MySQL 9.6 兼容问题；
-- 为兼容 MySQL 5.7，metadata 不使用 JSON 表达式默认值；主键中的 hash 必须 NOT NULL。
-- 写入 v0-v21 后，后续调用 setup() 不会重复执行历史迁移。

ALTER TABLE `analysis`
  ADD COLUMN `process_json` json DEFAULT NULL
  COMMENT '三阶段分析过程（版本化结构化输出、耗时与token元数据）'
  AFTER `reason`;

CREATE TABLE IF NOT EXISTS `checkpoint_migrations` (
  `v` int NOT NULL,
  PRIMARY KEY (`v`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `checkpoints` (
  `thread_id` varchar(150) NOT NULL,
  `checkpoint_ns` varchar(2000) NOT NULL DEFAULT '',
  `checkpoint_id` varchar(150) NOT NULL,
  `parent_checkpoint_id` varchar(150) DEFAULT NULL,
  `type` varchar(150) DEFAULT NULL,
  `checkpoint` json NOT NULL,
  `metadata` json NOT NULL,
  `checkpoint_ns_hash` binary(16) NOT NULL,
  PRIMARY KEY (`thread_id`,`checkpoint_ns_hash`,`checkpoint_id`),
  KEY `checkpoints_thread_id_idx` (`thread_id`),
  KEY `checkpoints_checkpoint_id_idx` (`checkpoint_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `checkpoint_blobs` (
  `thread_id` varchar(150) NOT NULL,
  `checkpoint_ns` varchar(2000) NOT NULL DEFAULT '',
  `channel` varchar(150) NOT NULL,
  `version` varchar(150) NOT NULL,
  `type` varchar(150) NOT NULL,
  `blob` longblob,
  `checkpoint_ns_hash` binary(16) NOT NULL,
  PRIMARY KEY (`thread_id`,`checkpoint_ns_hash`,`channel`,`version`),
  KEY `checkpoint_blobs_thread_id_idx` (`thread_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `checkpoint_writes` (
  `thread_id` varchar(150) NOT NULL,
  `checkpoint_ns` varchar(2000) NOT NULL DEFAULT '',
  `checkpoint_id` varchar(150) NOT NULL,
  `task_id` varchar(150) NOT NULL,
  `task_path` varchar(2000) NOT NULL DEFAULT '',
  `idx` int NOT NULL,
  `channel` varchar(150) NOT NULL,
  `type` varchar(150) DEFAULT NULL,
  `blob` longblob NOT NULL,
  `checkpoint_ns_hash` binary(16) NOT NULL,
  PRIMARY KEY (`thread_id`,`checkpoint_ns_hash`,`checkpoint_id`,`task_id`,`idx`),
  KEY `checkpoint_writes_thread_id_idx` (`thread_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO `checkpoint_migrations` (`v`) VALUES
  (0),(1),(2),(3),(4),(5),(6),(7),(8),(9),(10),(11),
  (12),(13),(14),(15),(16),(17),(18),(19),(20),(21);
