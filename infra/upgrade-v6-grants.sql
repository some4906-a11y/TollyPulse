\set ON_ERROR_STOP on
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
