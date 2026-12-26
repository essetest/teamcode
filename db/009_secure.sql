-- Secure Coding 조언 기록. 저장소별 반복 약점 안내와 효과 확인용. 사람 이름은 저장하지 않음
CREATE TABLE IF NOT EXISTS secure_findings(
  id bigserial PRIMARY KEY, repo_id int NOT NULL REFERENCES repos ON DELETE CASCADE,
  source text NOT NULL CHECK (source IN ('ai','editor')), ref text NOT NULL DEFAULT '',     -- ref: AI 의 대화·작업 번호. 편집기는 빈 값
  path text NOT NULL, rule text NOT NULL, level text NOT NULL, fp text NOT NULL,
  found_at timestamptz NOT NULL DEFAULT now(), fixed_at timestamptz,
  UNIQUE(repo_id, source, ref, path, rule, fp));
CREATE INDEX IF NOT EXISTS secure_findings_repo ON secure_findings(repo_id, found_at);
INSERT INTO schema_version(version) VALUES ('009') ON CONFLICT DO NOTHING;
