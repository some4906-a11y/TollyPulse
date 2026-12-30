\set ON_ERROR_STOP on
BEGIN;
GRANT INSERT (request_id,show_id,status,reason,actor) ON boxoffice.show_status_events TO boxoffice_api;
GRANT USAGE ON SEQUENCE boxoffice.show_status_events_id_seq TO boxoffice_api;
COMMIT;
