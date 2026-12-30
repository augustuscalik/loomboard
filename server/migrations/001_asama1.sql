-- Times are the same as in v1: epoch milliseconds (BIGINT).
CREATE TABLE users (
  id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  email      TEXT NOT NULL UNIQUE CHECK (email = lower(email)),
  name       TEXT NOT NULL,
  google_sub TEXT UNIQUE,
  is_admin   BOOLEAN NOT NULL DEFAULT false,
  active     BOOLEAN NOT NULL DEFAULT true,   -- allow list: only active users can sign in
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE sessions (
  token_hash BYTEA PRIMARY KEY,
  user_id    UUID NOT NULL REFERENCES users ON DELETE CASCADE,
  expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX ON sessions (user_id);
CREATE TABLE projects (
  id        TEXT PRIMARY KEY,
  name      TEXT NOT NULL,
  descr     TEXT NOT NULL DEFAULT '',
  rules     TEXT NOT NULL DEFAULT '',
  archived  BOOLEAN NOT NULL DEFAULT false,
  last_text TEXT NOT NULL DEFAULT '',
  last_at   BIGINT NOT NULL DEFAULT 0,
  at        BIGINT NOT NULL DEFAULT 0,
  version   INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE members (
  project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
  user_id    UUID NOT NULL REFERENCES users ON DELETE CASCADE,
  role       TEXT NOT NULL CHECK (role IN ('owner','member')),
  PRIMARY KEY (project_id, user_id)
);
CREATE INDEX ON members (user_id);
CREATE TABLE messages (
  project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
  id         TEXT NOT NULL,
  seq        BIGINT GENERATED ALWAYS AS IDENTITY,
  author_id  UUID REFERENCES users ON DELETE SET NULL,
  role       TEXT NOT NULL CHECK (role IN ('user','claude')),
  text       TEXT NOT NULL,
  extra      JSONB NOT NULL DEFAULT '{}',       -- acts, src, img carried over from v1
  at         BIGINT NOT NULL,
  PRIMARY KEY (project_id, id)
);
CREATE INDEX ON messages (project_id, at DESC, seq DESC);
-- Data for stage 2: the import already fills it.
CREATE TABLE records (
  project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
  kind       TEXT NOT NULL CHECK (kind IN ('parts','tasks','decisions','notes')),
  id         TEXT NOT NULL,
  data       JSONB NOT NULL,
  at         BIGINT NOT NULL DEFAULT 0,
  version    INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (project_id, kind, id)
);
CREATE TABLE boards (
  project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
  id         TEXT NOT NULL,
  name       TEXT NOT NULL,
  at         BIGINT NOT NULL DEFAULT 0,
  version    INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (project_id, id)
);
-- A drawing is stored item by item, not as one piece; each item has its own version.
CREATE TABLE board_elements (
  project_id TEXT NOT NULL,
  board_id   TEXT NOT NULL,
  kind       TEXT NOT NULL CHECK (kind IN ('item','wire')),
  id         TEXT NOT NULL,
  ord        INTEGER NOT NULL DEFAULT 0,
  data       JSONB NOT NULL,
  version    INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (project_id, board_id, kind, id),
  FOREIGN KEY (project_id, board_id) REFERENCES boards ON DELETE CASCADE
);
