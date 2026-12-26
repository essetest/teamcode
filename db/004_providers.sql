-- 0.0.3: 로컬 모델 + 외부 AI 서비스. 모델 버전마다 제공자 지정, 프로젝트마다 허용 제공자 지정
ALTER TABLE model_versions ADD COLUMN IF NOT EXISTS provider text NOT NULL DEFAULT 'local';   -- 설정 파일 providers 의 이름
ALTER TABLE model_versions ADD COLUMN IF NOT EXISTS offered boolean NOT NULL DEFAULT false;   -- true: 사용자가 직접 선택 가능
ALTER TABLE projects ADD COLUMN IF NOT EXISTS allow_external text[] NOT NULL DEFAULT '{}';    -- 코드 전송을 허용한 외부 제공자
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS provider text NOT NULL DEFAULT 'local';

-- 외부 전송 기록. new_messages: 직전 요청 이후 새로 보낸 내용(가림 처리 후)
CREATE TABLE IF NOT EXISTS external_calls(
  id bigserial PRIMARY KEY, user_id int REFERENCES users, repo_id int REFERENCES repos ON DELETE SET NULL,
  provider text NOT NULL, model text NOT NULL, purpose text NOT NULL, ref text,       -- ref: 작업 번호
  chars_sent int NOT NULL, message_count int NOT NULL, new_messages jsonb NOT NULL, response text,
  tokens_in int, tokens_out int, cost_usd numeric(12,6), status text NOT NULL, seconds real, created_at timestamptz DEFAULT now());
CREATE INDEX IF NOT EXISTS external_calls_user ON external_calls(user_id, created_at);

INSERT INTO schema_version(version) VALUES ('004') ON CONFLICT DO NOTHING;
