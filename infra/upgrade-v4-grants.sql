\set ON_ERROR_STOP on
BEGIN;
GRANT SELECT ON boxoffice.reported_collections TO boxoffice_api,boxoffice_ingest;
GRANT INSERT (observation_kind,evidence_url) ON boxoffice.show_snapshots TO boxoffice_ingest;
GRANT INSERT (release_year,catalog_source_url) ON boxoffice.movies TO boxoffice_ingest;
GRANT INSERT (movie_id,source_id,report_key,source_url,scope,scope_code,language_code,metric,currency_code,amount_minor,period_kind,period_start,period_end,published_on,quality,notes) ON boxoffice.reported_collections TO boxoffice_ingest;
GRANT USAGE ON SEQUENCE boxoffice.reported_collections_id_seq TO boxoffice_ingest;
REVOKE ALL ON FUNCTION boxoffice.reported_collection_guard() FROM PUBLIC;
COMMIT;
