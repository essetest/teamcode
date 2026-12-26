-- 0.2.1.2: 웹에서 등록하는 저장소와 Git 접속 정보. 접속 정보 1개를 같은 Git 서버의 여러 저장소가 함께 사용
CREATE TABLE IF NOT EXISTS git_accounts(
  id serial PRIMARY KEY, name text UNIQUE NOT NULL,
  service text NOT NULL DEFAULT 'other',           -- 화면 안내용: github, gitlab, …
  origin text NOT NULL,                            -- 이 서버에만 접속 정보 전달. 예: https://github.com, ssh://git.example.com:22
  auth text NOT NULL CHECK (auth IN ('none','password','ssh')),
  username text NOT NULL DEFAULT '',
  secret bytea,                                    -- 암호화한 {password, private_key, proxy}. 암호화 키는 secrets.env 의 TEAMCODE_SECRET_KEY
  key_hint text, public_key text,                  -- 토큰 끝 4자리, SSH 공개키
  known_hosts text NOT NULL DEFAULT '',            -- 관리자가 확인한 SSH 서버 키. 다르면 접속 중단
  ca_cert text NOT NULL DEFAULT '', proxy text NOT NULL DEFAULT '',     -- 사내 인증서, 화면 표시용 프록시 주소(비밀번호 제외)
  created_by text NOT NULL, created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now());
ALTER TABLE repos ADD COLUMN IF NOT EXISTS git_account_id int REFERENCES git_accounts;      -- NULL: 인증 없음 또는 config/git-credentials
ALTER TABLE repos ADD COLUMN IF NOT EXISTS archived boolean NOT NULL DEFAULT false;         -- true: 등록 해제. 노하우와 기록은 유지
ALTER TABLE repos ADD COLUMN IF NOT EXISTS sync text NOT NULL DEFAULT 'ready' CHECK (sync IN ('queued','running','ready','failed'));
ALTER TABLE repos ADD COLUMN IF NOT EXISTS sync_info jsonb NOT NULL DEFAULT '{}';           -- {step, error, deps, deps_error}
ALTER TABLE repos ADD COLUMN IF NOT EXISTS sync_at timestamptz;                             -- 마지막으로 갱신에 성공한 시각
INSERT INTO schema_version(version) VALUES ('014') ON CONFLICT DO NOTHING;
