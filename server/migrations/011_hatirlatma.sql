-- Due date reminder: the notification goes out once for the same task and date.
CREATE TABLE reminders (
  project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
  task_id    TEXT NOT NULL,
  due        TEXT NOT NULL,
  at         BIGINT NOT NULL,
  PRIMARY KEY (project_id, task_id, due)
);
