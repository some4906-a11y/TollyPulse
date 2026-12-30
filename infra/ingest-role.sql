\set ON_ERROR_STOP on
BEGIN;
CREATE ROLE boxoffice_ingest LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'ingest_password';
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
