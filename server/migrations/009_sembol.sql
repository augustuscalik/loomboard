-- Shared symbol library: box and connector templates saved by the users. Visible in all projects.
CREATE TABLE symbols (
  id      TEXT PRIMARY KEY,
  name    TEXT NOT NULL,
  data    JSONB NOT NULL,
  by_id   UUID REFERENCES users ON DELETE SET NULL,
  by_name TEXT NOT NULL,
  at      BIGINT NOT NULL
);
