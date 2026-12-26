-- 0.1.0: AI 팀원. 사람과 같은 users 표에 등록하므로 저장소 권한·기록·감사가 그대로 적용
ALTER TABLE users ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'human';
ALTER TABLE users ADD COLUMN IF NOT EXISTS runner text;                      -- server: 이 서버가 실행, vscode: VS Code 근무, mcp: 외부 AI 프로그램
ALTER TABLE users ADD COLUMN IF NOT EXISTS model text;                       -- server·vscode: model_versions 의 이름(NULL: 서버 기본 모델), mcp: 기록에 남길 모델 이름
ALTER TABLE users ADD COLUMN IF NOT EXISTS provider text NOT NULL DEFAULT 'local';   -- mcp: 내용이 전달되는 서비스. local: 사내에서 실행하는 모델
ALTER TABLE users ADD COLUMN IF NOT EXISTS about text NOT NULL DEFAULT '';   -- 맡은 역할. 작업마다 AI 에게 전달
ALTER TABLE users ADD COLUMN IF NOT EXISTS sponsor_id int REFERENCES users;  -- 책임자(사람)
ALTER TABLE users ADD COLUMN IF NOT EXISTS seen_at timestamptz;
-- AI 는 검토·관리 권한을 가질 수 없고 책임자가 반드시 필요. 프로그램 오류가 있어도 DB 에서 차단
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_kind;
ALTER TABLE users ADD CONSTRAINT users_kind CHECK (
  kind='human' AND runner IS NULL
  OR kind='ai' AND role='user' AND runner IN ('server','vscode','mcp') AND sponsor_id IS NOT NULL AND sponsor_id <> id);

ALTER TABLE tasks ADD COLUMN IF NOT EXISTS assignee_id int REFERENCES users;                 -- NULL: 서버 기본 AI
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS lease_until timestamptz;                          -- 팀원이 작업 중인 기한. 지나면 다시 대기
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS submitted boolean NOT NULL DEFAULT false;         -- true: 팀원이 변경분 제출, 검증 대기
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS rounds int NOT NULL DEFAULT 0;                    -- 제출 횟수
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS lost int NOT NULL DEFAULT 0;                      -- 기한 초과 횟수
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS feedback text;                                    -- 검증 실패 내용. 다음 수정에 전달
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS draft jsonb NOT NULL DEFAULT '{}';                -- 외부 AI 가 고치는 중인 파일 {경로: 내용 또는 null(삭제)}
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS memory_ids bigint[] NOT NULL DEFAULT '{}';        -- 제공한 노하우
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS rule_ids int[] NOT NULL DEFAULT '{}';
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS learn boolean NOT NULL DEFAULT true;              -- false: 서버 장애 등 개발 노하우가 아닌 실패
CREATE INDEX IF NOT EXISTS tasks_assignee ON tasks(assignee_id, status);

ALTER TABLE sessions ADD COLUMN IF NOT EXISTS task_id text REFERENCES tasks ON DELETE SET NULL;   -- AI 팀원이 맡은 작업. 판정은 작업의 검증·검토로 결정
CREATE INDEX IF NOT EXISTS sessions_task ON sessions(task_id) WHERE task_id IS NOT NULL;

ALTER TABLE memories ADD COLUMN IF NOT EXISTS author text;                                   -- 이 노하우를 만든 작업의 수행자
ALTER TABLE memories ADD COLUMN IF NOT EXISTS author_kind text NOT NULL DEFAULT 'human' CHECK (author_kind IN ('human','ai'));
UPDATE memories m SET author=u.name FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.id=m.session_id AND m.author IS NULL;
UPDATE memories m SET author=CASE WHEN t.source='manual' THEN u.name ELSE '서버 AI' END, author_kind=CASE WHEN t.source='manual' THEN 'human' ELSE 'ai' END
  FROM tasks t JOIN users u ON u.id=t.user_id WHERE t.id=m.task_id AND m.author IS NULL;

INSERT INTO schema_version(version) VALUES ('008') ON CONFLICT DO NOTHING;
