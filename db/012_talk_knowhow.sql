-- 0.1.8: 노하우와 대화, 대화의 중요한 내용을 노하우로 자동 정리
ALTER TABLE talks ADD COLUMN IF NOT EXISTS bot text;                        -- knowhow: 노하우에 물은 글과 그 답(본인만 조회), note: 자동 정리 안내
ALTER TABLE talks ADD COLUMN IF NOT EXISTS cases jsonb NOT NULL DEFAULT '[]';   -- 근거로 보여 준 노하우 [{id, title, outcome, ...}]
CREATE TABLE IF NOT EXISTS talk_notes(                                      -- 전체 대화방에서 어디까지 정리했는지
  repo_id int PRIMARY KEY REFERENCES repos ON DELETE CASCADE, last_id bigint NOT NULL,
  busy_until timestamptz);                                                  -- 자동 정리와 직접 정리가 겹치지 않도록 표시
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS noted_at timestamptz;         -- AI 대화에서 노하우를 정리한 시각. 평가하지 않은 대화만 대상
DO $$ BEGIN                                                                 -- 이전 판에서 끝난 대화는 정리하지 않음
  IF NOT EXISTS (SELECT 1 FROM schema_version WHERE version='012') THEN
    UPDATE sessions SET noted_at=now() WHERE noted_at IS NULL;
    INSERT INTO talk_notes(repo_id, last_id) SELECT repo_id, max(id) FROM talks WHERE to_id IS NULL GROUP BY repo_id ON CONFLICT DO NOTHING;
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS sessions_unnoted ON sessions(closed_at) WHERE noted_at IS NULL;
INSERT INTO schema_version(version) VALUES ('012') ON CONFLICT DO NOTHING;
