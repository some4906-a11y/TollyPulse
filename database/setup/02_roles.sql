-- Replace the two REPLACE_WITH values locally with two independent random hex passwords.
-- Never commit or share the password-filled query. This intentionally fails with default values.
BEGIN;
DO $roles$
DECLARE
  api_password text := 'REPLACE_WITH_API_PASSWORD';
  ingest_password text := 'REPLACE_WITH_INGEST_PASSWORD';
BEGIN
  IF length(api_password) < 32 OR length(ingest_password) < 32 OR api_password LIKE 'REPLACE_WITH%' OR ingest_password LIKE 'REPLACE_WITH%' OR api_password=ingest_password THEN
    RAISE EXCEPTION 'Set two independent randomly generated passwords, at least 32 characters';
  END IF;
  EXECUTE format('CREATE ROLE boxoffice_api LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', api_password);
  EXECUTE format('CREATE ROLE boxoffice_ingest LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', ingest_password);
END;
$roles$;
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
GRANT INSERT (request_id,show_id,status,reason,actor) ON boxoffice.show_status_events TO boxoffice_api;
GRANT USAGE ON SEQUENCE boxoffice.show_status_events_id_seq TO boxoffice_api;
GRANT USAGE ON SCHEMA boxoffice TO boxoffice_ingest;
GRANT SELECT ON ALL TABLES IN SCHEMA boxoffice TO boxoffice_ingest;
GRANT INSERT (state_code,name,slug) ON boxoffice.cities TO boxoffice_ingest;
GRANT INSERT (city_id,state_code,territory_code,name,slug,kind) ON boxoffice.venues TO boxoffice_ingest;
GRANT INSERT (venue_id,name,nominal_capacity) ON boxoffice.screens TO boxoffice_ingest;
GRANT INSERT (slug,title,india_release_date) ON boxoffice.movies TO boxoffice_ingest;
GRANT INSERT (movie_id,language_code,title,india_release_date) ON boxoffice.movie_versions TO boxoffice_ingest;
GRANT INSERT (code,name,kind,authorization_reference) ON boxoffice.data_sources TO boxoffice_ingest;
GRANT INSERT (version_id,movie_id,language_code,screen_id,venue_id,city_id,state_code,territory_code,primary_source_id,starts_at,format,show_kind) ON boxoffice.shows TO boxoffice_ingest;
GRANT INSERT (source_id,external_id,show_id) ON boxoffice.external_show_ids TO boxoffice_ingest;
GRANT INSERT (show_id,source_id,external_snapshot_key,observed_at,inventory_seats) ON boxoffice.show_snapshots TO boxoffice_ingest;
GRANT INSERT (snapshot_id,tier_key,tier_name,total_seats,booked_seats,available_seats,blocked_seats,quoted_price_paise,gst_bps,actual_gross_paise,actual_net_paise) ON boxoffice.snapshot_tiers TO boxoffice_ingest;
GRANT USAGE ON SEQUENCE boxoffice.cities_id_seq,boxoffice.venues_id_seq,boxoffice.screens_id_seq,boxoffice.movies_id_seq,boxoffice.movie_versions_id_seq,boxoffice.data_sources_id_seq,boxoffice.shows_id_seq,boxoffice.show_snapshots_id_seq TO boxoffice_ingest;
COMMIT;
BEGIN;
GRANT SELECT ON boxoffice.reported_collections TO boxoffice_api,boxoffice_ingest;
GRANT INSERT (observation_kind,evidence_url) ON boxoffice.show_snapshots TO boxoffice_ingest;
GRANT INSERT (release_year,catalog_source_url) ON boxoffice.movies TO boxoffice_ingest;
GRANT INSERT (movie_id,source_id,report_key,source_url,scope,scope_code,language_code,metric,currency_code,amount_minor,period_kind,period_start,period_end,published_on,quality,notes) ON boxoffice.reported_collections TO boxoffice_ingest;
GRANT USAGE ON SEQUENCE boxoffice.reported_collections_id_seq TO boxoffice_ingest;
REVOKE ALL ON FUNCTION boxoffice.reported_collection_guard() FROM PUBLIC;
COMMIT;
BEGIN;
GRANT SELECT ON boxoffice.movie_profiles,boxoffice.commercial_reports TO boxoffice_api,boxoffice_ingest;
GRANT INSERT (movie_id,source_id,profile_key,source_url,text_language,text_license,description,synopsis,cast_names,directors,producers,production_companies,genres,runtime_minutes) ON boxoffice.movie_profiles TO boxoffice_ingest;
GRANT INSERT (movie_id,source_id,report_key,source_url,metric,scope,scope_code,currency_code,amount_minor,amount_high_minor,rights_type,distributor,verdict,published_on,quality,notes) ON boxoffice.commercial_reports TO boxoffice_ingest;
GRANT USAGE ON SEQUENCE boxoffice.movie_profiles_id_seq,boxoffice.commercial_reports_id_seq TO boxoffice_ingest;
COMMIT;
BEGIN;
GRANT SELECT ON boxoffice.external_movie_ids,boxoffice.movie_discoveries TO boxoffice_api,boxoffice_ingest;
GRANT INSERT (source_id,external_id,movie_id) ON boxoffice.external_movie_ids TO boxoffice_ingest;
GRANT INSERT (movie_id,source_id,discovery_key,source_url,reported_title,reported_release_year,release_hint_date,confirmed_india_release_date) ON boxoffice.movie_discoveries TO boxoffice_ingest;
GRANT USAGE ON SEQUENCE boxoffice.movie_discoveries_id_seq TO boxoffice_ingest;
GRANT UPDATE (india_release_date) ON boxoffice.movies TO boxoffice_ingest;
GRANT INSERT (is_final,run_ended_on) ON boxoffice.commercial_reports TO boxoffice_ingest;
REVOKE ALL ON FUNCTION boxoffice.movie_lifecycle(bigint,timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION boxoffice.movie_lifecycle(bigint,timestamptz) TO boxoffice_api;
REVOKE ALL ON FUNCTION boxoffice.release_date_guard() FROM PUBLIC;
COMMIT;
