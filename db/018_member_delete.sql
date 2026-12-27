-- 0.3.0.5: 팀원 삭제. 작업·대화·노하우가 이 표를 참조하므로 행은 남기고 목록·권한·접속에서 제외
ALTER TABLE users ADD COLUMN IF NOT EXISTS deleted_at timestamptz;
-- 이전 판으로 되돌려도 삭제한 계정을 다시 켤 수 없도록 DB 에서 차단
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_deleted;
ALTER TABLE users ADD CONSTRAINT users_deleted CHECK (deleted_at IS NULL OR NOT active);

INSERT INTO schema_version(version) VALUES ('018') ON CONFLICT DO NOTHING;
