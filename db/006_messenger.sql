-- 0.0.3: 메신저 연동. 1:1 대화만 연결. 연결 코드는 해시로 보관
CREATE TABLE IF NOT EXISTS messenger_codes(code_hash text PRIMARY KEY, user_id int NOT NULL REFERENCES users ON DELETE CASCADE, expires_at timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS messenger_links(
  id serial PRIMARY KEY, platform text NOT NULL, sender text NOT NULL, chat text NOT NULL,   -- sender: 메신저 사용자 번호, chat: 답장할 대화방
  user_id int NOT NULL REFERENCES users ON DELETE CASCADE, notify boolean NOT NULL DEFAULT true,
  created_at timestamptz DEFAULT now(), UNIQUE(platform, sender));
CREATE TABLE IF NOT EXISTS messenger_sent(link_id int REFERENCES messenger_links ON DELETE CASCADE, key text, sent_at timestamptz DEFAULT now(), PRIMARY KEY(link_id, key));
