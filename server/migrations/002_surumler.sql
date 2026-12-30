-- Versions come from a shared counter: a record that is deleted and recreated never gets an old version number again.
CREATE SEQUENCE rev START 1000;
ALTER TABLE records ALTER version TYPE BIGINT, ALTER version SET DEFAULT nextval('rev');
ALTER TABLE boards ALTER version TYPE BIGINT, ALTER version SET DEFAULT nextval('rev');
ALTER TABLE board_elements ALTER version TYPE BIGINT, ALTER version SET DEFAULT nextval('rev');
