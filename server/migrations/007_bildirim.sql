-- The app's own settings (e.g. the notification signing key): generated on first start, no .env needed.
CREATE TABLE settings (
  key   TEXT PRIMARY KEY,
  value JSONB NOT NULL
);
-- Notification subscriptions: one row per browser. When the session ends the subscription is deleted too.
CREATE TABLE push_subs (
  endpoint TEXT PRIMARY KEY,
  user_id  UUID NOT NULL REFERENCES users ON DELETE CASCADE,
  session  BYTEA NOT NULL REFERENCES sessions ON DELETE CASCADE,
  p256dh   TEXT NOT NULL,
  auth     TEXT NOT NULL,
  at       BIGINT NOT NULL
);
CREATE INDEX ON push_subs (user_id);
