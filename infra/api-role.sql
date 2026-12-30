\set ON_ERROR_STOP on
BEGIN;
CREATE ROLE boxoffice_api LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
REVOKE ALL ON SCHEMA boxoffice FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA boxoffice FROM PUBLIC;
GRANT USAGE ON SCHEMA boxoffice TO boxoffice_api;
GRANT SELECT ON ALL TABLES IN SCHEMA boxoffice TO boxoffice_api;
GRANT EXECUTE ON FUNCTION boxoffice.show_facts(date,date,timestamptz,bigint,boolean) TO boxoffice_api;
-- The API has precisely two write paths; catalog and ingestion use separate credentials.
GRANT INSERT (request_id,venue_id,valid_from,valid_to,multiplier,reason,actor)
  ON boxoffice.walkup_rules TO boxoffice_api;
GRANT INSERT (request_id,show_id,gross_paise,net_paise,reason,actor)
  ON boxoffice.show_overrides TO boxoffice_api;
GRANT USAGE ON SEQUENCE boxoffice.walkup_rules_id_seq,boxoffice.show_overrides_id_seq TO boxoffice_api;
COMMIT;
