-- 0.1.7: 팀 대화. 등록 저장소마다 전체 대화방 1개와 구성원 사이의 1:1 대화. 사람과 AI 팀원이 같은 표 사용
CREATE SEQUENCE IF NOT EXISTS talks_rev;
CREATE TABLE IF NOT EXISTS talks(
  id bigserial PRIMARY KEY, rev bigint NOT NULL DEFAULT nextval('talks_rev'),   -- 내용이 바뀔 때마다 증가. 새 소식 조회 기준
  repo_id int NOT NULL REFERENCES repos ON DELETE CASCADE,
  user_id int REFERENCES users ON DELETE CASCADE,       -- 보낸 구성원. NULL: 서버 AI(메인 AI)
  to_id int REFERENCES users ON DELETE CASCADE,         -- 1:1 상대. NULL: 전체 대화방
  text text NOT NULL, refs jsonb NOT NULL DEFAULT '[]', -- refs: 함께 보낸 코드 [{path, start, end, code}]
  mentions int[] NOT NULL DEFAULT '{}', reply_to bigint REFERENCES talks ON DELETE SET NULL,
  via_ai boolean NOT NULL DEFAULT false,                -- 사람이 승인해 AI 가 대신 보낸 글
  state text NOT NULL DEFAULT 'ok' CHECK (state IN ('ok','writing','failed','deleted')),
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS talks_repo ON talks(repo_id, rev);
CREATE INDEX IF NOT EXISTS talks_reply ON talks(reply_to) WHERE reply_to IS NOT NULL;
CREATE TABLE IF NOT EXISTS talk_reads(                  -- 구성원별로 어디까지 읽었는지. 다른 사람에게는 보여 주지 않음
  user_id int REFERENCES users ON DELETE CASCADE, repo_id int REFERENCES repos ON DELETE CASCADE,
  peer_id int NOT NULL DEFAULT 0,                       -- 0: 전체 대화방, 그 외: 1:1 상대
  last_id bigint NOT NULL, PRIMARY KEY(user_id, repo_id, peer_id));
INSERT INTO schema_version(version) VALUES ('011') ON CONFLICT DO NOTHING;
