-- 0.0.3: 팀 단위 대형 프로젝트. 프로젝트·모듈·담당자, 승인 규칙, 노하우 정리, 효과 측정
CREATE TABLE IF NOT EXISTS projects(id serial PRIMARY KEY, name text UNIQUE NOT NULL, created_at timestamptz DEFAULT now());
ALTER TABLE repos ADD COLUMN IF NOT EXISTS project_id int REFERENCES projects ON DELETE SET NULL;

-- 모듈 = 저장소 안의 폴더 묶음. 큰 저장소를 팀별 담당 구역으로 분할
CREATE TABLE IF NOT EXISTS modules(
  id serial PRIMARY KEY, repo_id int NOT NULL REFERENCES repos ON DELETE CASCADE, name text NOT NULL,
  paths text[] NOT NULL,                       -- 앞부분 일치. 예: {src/main/java/com/corp/pay/}
  UNIQUE(repo_id, name));
CREATE TABLE IF NOT EXISTS module_owners(
  module_id int REFERENCES modules ON DELETE CASCADE, user_id int REFERENCES users ON DELETE CASCADE, PRIMARY KEY(module_id, user_id));

-- 규칙: 사람이 승인한 노하우. 해당 범위의 모든 작업에 항상 제공
CREATE TABLE IF NOT EXISTS rules(
  id serial PRIMARY KEY, scope text NOT NULL CHECK (scope IN ('repo','module','project','org')),
  repo_id int REFERENCES repos ON DELETE CASCADE, module_id int REFERENCES modules ON DELETE CASCADE,
  project_id int REFERENCES projects ON DELETE CASCADE,
  text text NOT NULL, status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','active','retired')),
  memory_id bigint REFERENCES memories ON DELETE SET NULL,      -- 근거 사례
  created_by text NOT NULL, approved_by text, created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now(),
  CHECK (CASE scope WHEN 'repo' THEN repo_id IS NOT NULL AND module_id IS NULL AND project_id IS NULL
                    WHEN 'module' THEN module_id IS NOT NULL AND repo_id IS NULL AND project_id IS NULL
                    WHEN 'project' THEN project_id IS NOT NULL AND repo_id IS NULL AND module_id IS NULL
                    ELSE repo_id IS NULL AND module_id IS NULL AND project_id IS NULL END));

ALTER TABLE memories ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'work' CHECK (kind IN ('work','incident','history'));
ALTER TABLE memories ADD COLUMN IF NOT EXISTS ref text;                      -- 결함 번호 또는 커밋
ALTER TABLE memories ADD COLUMN IF NOT EXISTS paths text[] NOT NULL DEFAULT '{}';
ALTER TABLE memories ADD COLUMN IF NOT EXISTS retired boolean NOT NULL DEFAULT false;   -- true: 참고 제외, 기록은 보존
ALTER TABLE memories ADD COLUMN IF NOT EXISTS merged_into bigint REFERENCES memories ON DELETE SET NULL;
ALTER TABLE memories ADD COLUMN IF NOT EXISTS flags text[] NOT NULL DEFAULT '{}';       -- conflict, stale, unused, weak, candidate
ALTER TABLE memories ADD COLUMN IF NOT EXISTS lesson_by text;                -- 사람이 고친 교훈의 작성자. 자동 요약이 덮어쓰지 않음
ALTER TABLE memories ADD COLUMN IF NOT EXISTS reviewed_by text;
ALTER TABLE memories ADD COLUMN IF NOT EXISTS reviewed_at timestamptz;
ALTER TABLE memories ADD COLUMN IF NOT EXISTS curated_at timestamptz;
ALTER TABLE memories ADD COLUMN IF NOT EXISTS last_used timestamptz;
CREATE UNIQUE INDEX IF NOT EXISTS memories_ref ON memories(repo_id, kind, ref) WHERE ref IS NOT NULL;
CREATE INDEX IF NOT EXISTS memories_paths ON memories USING gin(paths);
CREATE INDEX IF NOT EXISTS memories_repo ON memories(repo_id) WHERE NOT retired;

-- 0.0.2 에서 쌓인 사례의 대상 파일 보충
UPDATE memories SET paths = regexp_split_to_array(substring(content from E'(?:대상|변경) 파일: ([^\n]+)'), ', ')
  WHERE paths='{}' AND content ~ E'(대상|변경) 파일: [^\n]';

ALTER TABLE sessions ADD COLUMN IF NOT EXISTS withheld_ids bigint[] NOT NULL DEFAULT '{}';   -- 효과 측정: 찾았으나 제공하지 않은 사례
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS rule_ids int[] NOT NULL DEFAULT '{}';
CREATE INDEX IF NOT EXISTS sessions_memories ON sessions USING gin(memory_ids);

INSERT INTO schema_version(version) VALUES ('003') ON CONFLICT DO NOTHING;
