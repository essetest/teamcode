-- 경험 DB 스키마 0.0.1. 적용: teamcode-admin init-db (여러 번 실행해도 안전)
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS schema_version(version text PRIMARY KEY, applied_at timestamptz DEFAULT now());

CREATE TABLE IF NOT EXISTS users(
  id serial PRIMARY KEY, name text UNIQUE NOT NULL,
  role text NOT NULL CHECK (role IN ('user','reviewer','admin','auditor')),
  key_hash text UNIQUE NOT NULL, active boolean NOT NULL DEFAULT true,
  created_at timestamptz DEFAULT now());

CREATE TABLE IF NOT EXISTS repos(
  id serial PRIMARY KEY, name text UNIQUE NOT NULL, git_url text NOT NULL,
  branch text NOT NULL DEFAULT 'main', jdk int NOT NULL DEFAULT 21,
  train_allowed boolean NOT NULL DEFAULT false, indexed_commit text,
  created_at timestamptz DEFAULT now());

CREATE TABLE IF NOT EXISTS repo_members(
  repo_id int REFERENCES repos ON DELETE CASCADE, user_id int REFERENCES users ON DELETE CASCADE,
  PRIMARY KEY(repo_id, user_id));

CREATE TABLE IF NOT EXISTS model_versions(
  id serial PRIMARY KEY, name text UNIQUE NOT NULL, base_model text NOT NULL,
  lora_path text,                              -- llama-server 에 적재한 GGUF. id 는 실행 시 파일명으로 조회
  dataset_hash text, params jsonb, eval_note jsonb, approved_by text,
  status text NOT NULL DEFAULT 'registered' CHECK (status IN ('registered','canary','active','retired')),
  activated_at timestamptz, created_at timestamptz DEFAULT now());
CREATE UNIQUE INDEX IF NOT EXISTS one_active ON model_versions(status) WHERE status='active';
CREATE UNIQUE INDEX IF NOT EXISTS one_canary ON model_versions(status) WHERE status='canary';

CREATE TABLE IF NOT EXISTS tasks(
  id text PRIMARY KEY, user_id int NOT NULL REFERENCES users, repo_id int NOT NULL REFERENCES repos,
  kind text NOT NULL CHECK (kind IN ('fix','feature','testgen')),
  source text NOT NULL DEFAULT 'agent' CHECK (source IN ('agent','manual','eval')),
  instruction text NOT NULL, target text, base_commit text,
  status text NOT NULL DEFAULT 'queued'           -- open: 대화형 작업, 변경분 제출 전
    CHECK (status IN ('open','queued','running','verifying','review','approved','rejected','failed')),
  grade text CHECK (grade IN ('A','B','C')), summary text, error text,
  model_version text, skill_ids int[] NOT NULL DEFAULT '{}',
  final_commit text, final_at timestamptz, retained real,
  created_at timestamptz DEFAULT now(), started_at timestamptz, finished_at timestamptz);
CREATE INDEX IF NOT EXISTS tasks_queue ON tasks(status, created_at);

CREATE TABLE IF NOT EXISTS steps(
  id bigserial PRIMARY KEY, task_id text NOT NULL REFERENCES tasks ON DELETE CASCADE,
  seq int NOT NULL, message jsonb NOT NULL, tool text, duration_ms int, created_at timestamptz DEFAULT now());
CREATE INDEX IF NOT EXISTS steps_task ON steps(task_id, seq);

CREATE TABLE IF NOT EXISTS patches(
  task_id text PRIMARY KEY REFERENCES tasks ON DELETE CASCADE,
  ai_diff text NOT NULL, final_diff text, created_at timestamptz DEFAULT now());

CREATE TABLE IF NOT EXISTS verifications(
  id bigserial PRIMARY KEY, task_id text NOT NULL REFERENCES tasks ON DELETE CASCADE,
  passed boolean NOT NULL, checks jsonb NOT NULL, created_at timestamptz DEFAULT now());

CREATE TABLE IF NOT EXISTS reviews(
  id bigserial PRIMARY KEY, task_id text NOT NULL REFERENCES tasks ON DELETE CASCADE,
  user_id int NOT NULL REFERENCES users, decision text NOT NULL CHECK (decision IN ('approve','reject')),
  reason text, created_at timestamptz DEFAULT now());

CREATE TABLE IF NOT EXISTS chunks(             -- 코드·문서 검색 단위
  id bigserial PRIMARY KEY, repo_id int NOT NULL REFERENCES repos ON DELETE CASCADE,
  path text NOT NULL, symbol text, kind text NOT NULL, line_start int, line_end int, commit text,
  content text NOT NULL, calls text[] NOT NULL DEFAULT '{}', tsv tsvector NOT NULL, embedding vector(1024));
CREATE INDEX IF NOT EXISTS chunks_path ON chunks(repo_id, path);
CREATE INDEX IF NOT EXISTS chunks_tsv ON chunks USING gin(tsv);
CREATE INDEX IF NOT EXISTS chunks_calls ON chunks USING gin(calls);
CREATE INDEX IF NOT EXISTS chunks_vec ON chunks USING hnsw(embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS memories(           -- 과거 작업·장애 조치 사례
  id bigserial PRIMARY KEY, repo_id int NOT NULL REFERENCES repos ON DELETE CASCADE,
  task_id text UNIQUE REFERENCES tasks ON DELETE CASCADE, title text NOT NULL, content text NOT NULL,
  tsv tsvector NOT NULL, embedding vector(1024), created_at timestamptz DEFAULT now());
CREATE INDEX IF NOT EXISTS memories_tsv ON memories USING gin(tsv);

CREATE TABLE IF NOT EXISTS skills(
  id serial PRIMARY KEY, name text UNIQUE NOT NULL, kind text NOT NULL, content text NOT NULL,
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','active','retired')),
  source_tasks text[] NOT NULL DEFAULT '{}', embedding vector(1024),
  used int NOT NULL DEFAULT 0, passed int NOT NULL DEFAULT 0, last_used timestamptz,
  approved_by text, created_at timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS skill_repos(        -- 스킬 근거 저장소. 전체 권한 보유자만 사용
  skill_id int REFERENCES skills ON DELETE CASCADE, repo_id int REFERENCES repos ON DELETE CASCADE,
  PRIMARY KEY(skill_id, repo_id));

CREATE TABLE IF NOT EXISTS chat_logs(
  id bigserial PRIMARY KEY, user_id int REFERENCES users, model text, request jsonb, response text,
  status int, first_token_ms int, total_ms int, created_at timestamptz DEFAULT now());

CREATE TABLE IF NOT EXISTS eval_runs(
  id serial PRIMARY KEY, name text UNIQUE NOT NULL, config jsonb NOT NULL, created_at timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS eval_results(
  run_id int NOT NULL REFERENCES eval_runs ON DELETE CASCADE, eval_task text NOT NULL, suite text NOT NULL,
  trial int NOT NULL, passed boolean NOT NULL, seconds real, detail text,
  PRIMARY KEY(run_id, eval_task, trial));

CREATE TABLE IF NOT EXISTS audit_logs(
  id bigserial PRIMARY KEY, at timestamptz DEFAULT now(), actor text NOT NULL, action text NOT NULL,
  target text, detail jsonb);
CREATE OR REPLACE FUNCTION audit_readonly() RETURNS trigger LANGUAGE plpgsql AS
$$ BEGIN RAISE EXCEPTION 'audit_logs: 수정·삭제 금지'; END $$;
DROP TRIGGER IF EXISTS audit_no_change ON audit_logs;
CREATE TRIGGER audit_no_change BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_logs
  FOR EACH STATEMENT EXECUTE FUNCTION audit_readonly();

INSERT INTO model_versions(name, base_model, status, activated_at)
  VALUES ('base', 'base', 'active', now()) ON CONFLICT DO NOTHING;
INSERT INTO schema_version(version) VALUES ('001') ON CONFLICT DO NOTHING;
