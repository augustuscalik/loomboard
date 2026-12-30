ALTER TABLE projects ADD status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('plan','active','waiting','done'));
ALTER TABLE boards ADD sub TEXT NOT NULL DEFAULT '';   -- id of the sub-project, general if empty
ALTER TABLE records DROP CONSTRAINT records_kind_check;
ALTER TABLE records ADD CONSTRAINT records_kind_check
  CHECK (kind IN ('parts','tasks','decisions','notes','subs','firms','comments','links'));

-- Who did what, and when. No foreign key, so the row stays even if the person or project is deleted; the name is copied.
CREATE TABLE audit (
  id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  at         BIGINT NOT NULL,
  project_id TEXT,
  user_id    UUID,
  user_name  TEXT NOT NULL,
  action     TEXT NOT NULL,
  kind       TEXT NOT NULL DEFAULT '',
  item_id    TEXT NOT NULL DEFAULT '',
  title      TEXT NOT NULL DEFAULT '',
  detail     JSONB NOT NULL DEFAULT '{}'
);
CREATE INDEX ON audit (project_id, id DESC);
CREATE FUNCTION audit_sabit() RETURNS trigger LANGUAGE plpgsql AS
  $$ BEGIN RAISE EXCEPTION 'geçmiş kaydı değiştirilemez'; END $$;
CREATE TRIGGER audit_sabit BEFORE UPDATE OR DELETE ON audit FOR EACH ROW EXECUTE FUNCTION audit_sabit();

-- Put the companies written on parts into the suggestion list.
INSERT INTO records (project_id, kind, id, data)
SELECT DISTINCT ON (project_id, lower(btrim(data->>'where'))) project_id, 'firms', 'f' || md5(lower(btrim(data->>'where'))),
       jsonb_build_object('name', btrim(data->>'where'))
FROM records WHERE kind = 'parts' AND btrim(data->>'where') <> '';
