-- Claude usage log: one row per model call. Monthly limits are computed from here.
CREATE TABLE claude_usage (
  id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  at           BIGINT NOT NULL,
  month        TEXT NOT NULL,                 -- 2026-12
  project_id   TEXT,
  user_id      UUID,
  user_name    TEXT NOT NULL,
  model        TEXT NOT NULL,
  input_tokens BIGINT NOT NULL DEFAULT 0,
  output_tokens BIGINT NOT NULL DEFAULT 0,
  cache_read   BIGINT NOT NULL DEFAULT 0,
  cache_write  BIGINT NOT NULL DEFAULT 0,
  cost_usd     NUMERIC(12,6) NOT NULL
);
CREATE INDEX ON claude_usage (month, user_id);

-- Photos attached to the chat. The file itself is on disk, named by the id here.
CREATE TABLE files (
  id         TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
  mime       TEXT NOT NULL,
  size       INTEGER NOT NULL,
  created_by UUID REFERENCES users ON DELETE SET NULL,
  at         BIGINT NOT NULL,
  message_id TEXT                              -- if empty, not yet attached to a message
);
CREATE INDEX ON files (project_id, message_id);
