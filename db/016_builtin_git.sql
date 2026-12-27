-- 0.2.1.5: 사람 팀원의 내장 Git 계정 이름. 새 저장소의 접근 권한을 저장소 권한과 같게 유지하는 데 사용
ALTER TABLE users ADD COLUMN IF NOT EXISTS git_login text;
CREATE UNIQUE INDEX IF NOT EXISTS users_git_login ON users(lower(git_login));
INSERT INTO schema_version(version) VALUES ('016') ON CONFLICT DO NOTHING;
