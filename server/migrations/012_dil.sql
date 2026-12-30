-- The person's language: text sent to them, such as notifications, is written in it. If empty, the installation default.
ALTER TABLE users ADD COLUMN lang text NOT NULL DEFAULT '';
