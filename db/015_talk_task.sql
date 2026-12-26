-- 0.2.1.3: AI 팀원에게 맡긴 작업을 팀 대화에 표시. 상태가 바뀌면 같은 글이 갱신됨 (bot='task')
ALTER TABLE talks ADD COLUMN IF NOT EXISTS task_id text REFERENCES tasks ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS talks_task ON talks(task_id) WHERE task_id IS NOT NULL;
CREATE OR REPLACE FUNCTION talks_task_changed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE talks SET rev=nextval('talks_rev'), updated_at=now() WHERE task_id=NEW.id AND state='ok';
  RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS talks_task_changed ON tasks;
CREATE TRIGGER talks_task_changed AFTER UPDATE OF status ON tasks FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status) EXECUTE FUNCTION talks_task_changed();
INSERT INTO schema_version(version) VALUES ('015') ON CONFLICT DO NOTHING;
