-- 업무 지원: 전산시스템 유지보수와 일반업무를 AI 팀에 맡기고, 사람이 실행한 결과를 노하우로 저장
-- 업무 공간 = 소스가 없는 저장 공간. repos 1행(folder_key='desk', 소유자 없음)이므로 권한·노하우·규칙·외부 전송 허용이 저장소와 같은 방식으로 적용
-- folder_key 가 있는 행은 Git 작업(색인, 야간 수집, 새 작업) 대상이 아님. 이전 판으로 되돌려도 저장소로 취급되지 않음
CREATE UNIQUE INDEX IF NOT EXISTS repos_desk ON repos(label) WHERE folder_key='desk';

CREATE TABLE IF NOT EXISTS desk_docs(                                          -- 업무 공간의 매뉴얼·지침. 검색용 조각은 chunks 에 저장
  id bigserial PRIMARY KEY, repo_id int NOT NULL REFERENCES repos ON DELETE CASCADE, name text NOT NULL, text text NOT NULL,
  added_by text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(repo_id, name));

CREATE TABLE IF NOT EXISTS jobs(
  id text PRIMARY KEY, user_id int NOT NULL REFERENCES users, repo_id int NOT NULL REFERENCES repos ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('incident','routine','change','document','other')),
  title text NOT NULL, request text NOT NULL, files jsonb NOT NULL DEFAULT '[]',   -- files: 첨부한 글 [{name, text}]
  worker int NOT NULL DEFAULT 0, checkers int[] NOT NULL DEFAULT '{}',          -- users.id. 0: 서버 AI
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','review','closed','stopped')),
  stage text, round int NOT NULL DEFAULT 1, answer jsonb, error text,           -- round: 답을 받은 횟수. 결과를 알려 주고 다시 부탁하면 증가
  models text[] NOT NULL DEFAULT '{}',                                          -- 참여한 모델. 외부 모델이 참여한 답은 학습 데이터에서 제외
  memory_ids bigint[] NOT NULL DEFAULT '{}', rule_ids int[] NOT NULL DEFAULT '{}', skill_ids int[] NOT NULL DEFAULT '{}',
  outcome text CHECK (outcome IN ('solved','unsolved')), cause text, fix text, closed_by int REFERENCES users,
  lost int NOT NULL DEFAULT 0, not_before timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz);
CREATE INDEX IF NOT EXISTS jobs_repo ON jobs(repo_id, created_at DESC);
CREATE INDEX IF NOT EXISTS jobs_queue ON jobs(created_at) WHERE status='queued';

CREATE TABLE IF NOT EXISTS job_msgs(
  id bigserial PRIMARY KEY, job_id text NOT NULL REFERENCES jobs ON DELETE CASCADE,
  user_id int,                                                                  -- 쓴 사람 또는 AI. 0: 서버 AI, NULL: 프로그램 안내
  round int NOT NULL, kind text NOT NULL CHECK (kind IN ('check','answer','report','problem','info')),
  text text NOT NULL, data jsonb NOT NULL DEFAULT '{}', created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS job_msgs_job ON job_msgs(job_id, id);

INSERT INTO schema_version(version) VALUES ('019') ON CONFLICT DO NOTHING;
