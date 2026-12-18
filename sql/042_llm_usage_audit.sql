-- Apply with the guarded test migration tool; never infer or backfill historical IDs.
ALTER TABLE llm_usage_log ADD COLUMN audit_json JSON NULL COMMENT '本地调用、供应商标识及版本化用量估算；非账单';
