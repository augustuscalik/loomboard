-- Up to what time the person has seen the project's chat (compared with projects.last_at).
ALTER TABLE members ADD read_at BIGINT NOT NULL DEFAULT 0;
UPDATE members m SET read_at = p.last_at FROM projects p WHERE p.id = m.project_id;
