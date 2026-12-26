-- 0.0.3: 연결 방식 2가지. 개발서버 안의 경로(/srv/git/a.git)와 개발자 PC의 주소(ssh://dev/srv/git/a.git)를 같은 저장소로 인식
ALTER TABLE repos ADD COLUMN IF NOT EXISTS git_aliases text[] NOT NULL DEFAULT '{}';
