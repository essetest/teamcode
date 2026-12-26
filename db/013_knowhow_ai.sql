-- 0.2.0: 노하우 AI. 노하우 추출·요약·답변을 맡는 모델. 지정하지 않으면 메인 AI 가 겸함
ALTER TABLE model_versions ADD COLUMN IF NOT EXISTS knowhow boolean NOT NULL DEFAULT false;
CREATE UNIQUE INDEX IF NOT EXISTS one_knowhow ON model_versions(knowhow) WHERE knowhow;
INSERT INTO schema_version(version) VALUES ('013') ON CONFLICT DO NOTHING;
