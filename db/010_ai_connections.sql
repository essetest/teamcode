-- 0.1.6: 화면·VS Code·명령줄에서 등록하는 AI 연결. 메인 AI 와 AI 팀원은 model_versions 로 이 연결의 모델을 지정
CREATE TABLE IF NOT EXISTS ai_connections(
  name text PRIMARY KEY CHECK (name <> 'local'),   -- model_versions.provider, projects.allow_external 에서 사용하는 이름
  preset text,                                     -- 설정 파일 providers 의 이름. 주소와 형식은 설정 파일 값 사용. NULL: 직접 입력한 OpenAI 호환 주소
  base_url text, external boolean NOT NULL DEFAULT true,
  secret bytea, key_hint text,                     -- 암호화한 API 키와 끝 4자리. 암호화 키는 secrets.env 의 TEAMCODE_SECRET_KEY
  allow_default boolean NOT NULL DEFAULT false,    -- true: 프로젝트 미지정 저장소와 개인 폴더도 전송 허용
  created_by text NOT NULL, created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now(),
  CHECK (preset IS NOT NULL OR base_url IS NOT NULL));
INSERT INTO schema_version(version) VALUES ('010') ON CONFLICT DO NOTHING;
