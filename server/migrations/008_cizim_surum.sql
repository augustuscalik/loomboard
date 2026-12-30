-- Drawing versions: all items of a drawing at one moment. Saved by hand; taken automatically before Claude draws and before a restore.
CREATE TABLE board_snaps (
  project_id TEXT NOT NULL,
  board_id   TEXT NOT NULL,
  id         TEXT NOT NULL,
  at         BIGINT NOT NULL,
  by_id      UUID REFERENCES users ON DELETE SET NULL,
  by_name    TEXT NOT NULL,
  note       TEXT NOT NULL DEFAULT '',
  data       JSONB NOT NULL,
  PRIMARY KEY (project_id, board_id, id),
  FOREIGN KEY (project_id, board_id) REFERENCES boards ON DELETE CASCADE
);
