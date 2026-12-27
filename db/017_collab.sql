-- 0.3.0: 협업방. 목표 하나를 여러 AI 가 나눠 만들고 프로그램이 합쳐 시험
-- 각 단계의 실행은 기존 tasks 를 그대로 사용(실행 순서 관리, 재시작 후 재시도, 단계 기록, 검증 결과 공유)
CREATE TABLE IF NOT EXISTS collabs(
  id text PRIMARY KEY, user_id int NOT NULL REFERENCES users, repo_id int NOT NULL REFERENCES repos ON DELETE CASCADE,
  goal text NOT NULL, lead int NOT NULL DEFAULT 0,                              -- 진행 AI. 0: 서버 AI
  members int[] NOT NULL,                                                       -- 담당 AI 의 users.id. 0: 서버 AI
  status text NOT NULL DEFAULT 'planning' CHECK (status IN ('planning','plan','contract','working','merging','notes','review','approved','stopped')),
  paused boolean NOT NULL DEFAULT false, ask jsonb,                             -- ask: 사람의 결정이 필요한 이유
  base_commit text, plan jsonb, contract_diff text NOT NULL DEFAULT '', contract_no int NOT NULL DEFAULT 0,
  cross_diff text NOT NULL DEFAULT '', result_task text, notes jsonb NOT NULL DEFAULT '[]',
  max_parts int NOT NULL, max_tokens bigint NOT NULL, max_minutes int NOT NULL,
  used_seconds int NOT NULL DEFAULT 0, busy_since timestamptz,                  -- 사람을 기다린 시간은 제외
  lost int NOT NULL DEFAULT 0, reason text, created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz);
CREATE INDEX IF NOT EXISTS collabs_repo ON collabs(repo_id, created_at DESC);

CREATE TABLE IF NOT EXISTS collab_parts(
  id bigserial PRIMARY KEY, collab_id text NOT NULL REFERENCES collabs ON DELETE CASCADE, no int NOT NULL,
  title text NOT NULL, goal text NOT NULL, scope text[] NOT NULL, member int NOT NULL DEFAULT 0,
  status text NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting','working','done','blocked')),
  diff text NOT NULL DEFAULT '', contract_no int NOT NULL DEFAULT 0, tries int NOT NULL DEFAULT 0, returns int NOT NULL DEFAULT 0, lost int NOT NULL DEFAULT 0,
  asks int NOT NULL DEFAULT 0, feedback text, summary text, UNIQUE (collab_id, no));

CREATE TABLE IF NOT EXISTS collab_msgs(
  id bigserial PRIMARY KEY, collab_id text NOT NULL REFERENCES collabs ON DELETE CASCADE,
  user_id int, -- 쓴 사람 또는 AI. 0: 서버 AI, NULL: 프로그램 안내
  part int, to_part int,                                                        -- 관련된 부분. to_part 0: 진행 AI 에게
  kind text NOT NULL CHECK (kind IN ('say','question','answer','request','decision','done','problem','info')),
  text text NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS collab_msgs_room ON collab_msgs(collab_id, id);

ALTER TABLE tasks ADD COLUMN IF NOT EXISTS collab_id text REFERENCES collabs ON DELETE CASCADE;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS collab_step text;                    -- plan, contract, part, merge, notes
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS collab_part int;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS not_before timestamptz;              -- AI 연결 실패 후 다시 시작할 시각
CREATE INDEX IF NOT EXISTS tasks_collab ON tasks(collab_id) WHERE collab_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS external_calls_ref ON external_calls(ref) WHERE ref IS NOT NULL;

INSERT INTO schema_version(version) VALUES ('017') ON CONFLICT DO NOTHING;
