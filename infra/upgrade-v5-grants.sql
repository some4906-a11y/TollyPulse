\set ON_ERROR_STOP on
BEGIN;
GRANT SELECT ON boxoffice.movie_profiles,boxoffice.commercial_reports TO boxoffice_api,boxoffice_ingest;
GRANT INSERT (movie_id,source_id,profile_key,source_url,text_language,text_license,description,synopsis,cast_names,directors,producers,production_companies,genres,runtime_minutes) ON boxoffice.movie_profiles TO boxoffice_ingest;
GRANT INSERT (movie_id,source_id,report_key,source_url,metric,scope,scope_code,currency_code,amount_minor,amount_high_minor,rights_type,distributor,verdict,published_on,quality,notes) ON boxoffice.commercial_reports TO boxoffice_ingest;
GRANT USAGE ON SEQUENCE boxoffice.movie_profiles_id_seq,boxoffice.commercial_reports_id_seq TO boxoffice_ingest;
COMMIT;
