\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path=boxoffice,pg_catalog;
-- Stable idempotency for operator cancellation/reinstatement.
ALTER TABLE show_status_events ADD COLUMN request_id uuid UNIQUE;
INSERT INTO schema_migrations VALUES (3,clock_timestamp());
COMMIT;
