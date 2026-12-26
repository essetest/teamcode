-- 0.0.4: 수정 직전 과거 실패 제공 기록
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS edit_memory_ids bigint[] NOT NULL DEFAULT '{}';   -- 수정안 작성 시 제공한 사례. memory_ids 에도 포함
INSERT INTO schema_version(version) VALUES ('007') ON CONFLICT DO NOTHING;
