-- 0.0.2: VS Code 확장의 대화형 작업 기록, 성공·실패 노하우
-- 폴더 저장 공간: 등록하지 않은 폴더도 repos 1행으로 관리. 소유자 본인만 접근
ALTER TABLE repos ADD COLUMN IF NOT EXISTS folder_key text;      -- NULL: Git 등록 저장소
ALTER TABLE repos ADD COLUMN IF NOT EXISTS label text;
ALTER TABLE repos ADD COLUMN IF NOT EXISTS owner_id int REFERENCES users;
CREATE UNIQUE INDEX IF NOT EXISTS repos_folder ON repos(owner_id, folder_key) WHERE folder_key IS NOT NULL;

-- 대화형 작업 1건 = 지시 1개. 내용은 특정 모델 형식이 아닌 공통 JSON 으로 저장
CREATE TABLE IF NOT EXISTS sessions(
  id text PRIMARY KEY, user_id int NOT NULL REFERENCES users, repo_id int NOT NULL REFERENCES repos ON DELETE CASCADE,
  parent_id text REFERENCES sessions,             -- 같은 대화의 직전 지시
  instruction text NOT NULL, answer text, base_commit text, files text[] NOT NULL DEFAULT '{}',
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')),
  outcome text CHECK (outcome IN ('success','failure','unrated')),
  outcome_reason text, grade text CHECK (grade IN ('A','B','C')), retained real,
  model_version text, base_model text, memory_ids bigint[] NOT NULL DEFAULT '{}',
  created_at timestamptz DEFAULT now(), closed_at timestamptz);
CREATE INDEX IF NOT EXISTS sessions_repo ON sessions(repo_id, created_at);

CREATE TABLE IF NOT EXISTS session_events(
  session_id text NOT NULL REFERENCES sessions ON DELETE CASCADE, seq int NOT NULL,
  type text NOT NULL CHECK (type IN ('message','edit','decision','command','undo','feedback','error','answer')),
  data jsonb NOT NULL, created_at timestamptz DEFAULT now(), PRIMARY KEY(session_id, seq));

ALTER TABLE memories ADD COLUMN IF NOT EXISTS session_id text UNIQUE REFERENCES sessions ON DELETE CASCADE;
ALTER TABLE memories ADD COLUMN IF NOT EXISTS outcome text NOT NULL DEFAULT 'success' CHECK (outcome IN ('success','failure'));
ALTER TABLE memories ADD COLUMN IF NOT EXISTS lesson text;       -- 모델이 요약한 교훈. NULL: 요약 전
ALTER TABLE memories ADD COLUMN IF NOT EXISTS source_model text; -- 작업 당시 모델. 교체 후 비교용
ALTER TABLE memories ADD COLUMN IF NOT EXISTS used int NOT NULL DEFAULT 0;

INSERT INTO schema_version(version) VALUES ('002') ON CONFLICT DO NOTHING;
