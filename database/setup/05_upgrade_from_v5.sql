BEGIN;
SET LOCAL search_path=boxoffice,pg_catalog;
-- A provider's stable film ID is associated with one canonical movie, never
-- automatically matched by a similar title. Cross-provider maps use the canonical slug.
CREATE TABLE external_movie_ids (
 source_id bigint NOT NULL REFERENCES data_sources(id),
 external_id text NOT NULL CHECK(length(trim(external_id)) BETWEEN 1 AND 200),
 movie_id bigint NOT NULL REFERENCES movies(id),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(source_id,external_id)
);
CREATE TABLE movie_discoveries (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 movie_id bigint NOT NULL REFERENCES movies(id),
 source_id bigint NOT NULL REFERENCES data_sources(id),
 discovery_key text NOT NULL CHECK(length(trim(discovery_key)) BETWEEN 1 AND 200),
 source_url text NOT NULL CHECK(source_url ~ '^https://[^[:space:]]+$'),
 reported_title text NOT NULL CHECK(length(trim(reported_title)) BETWEEN 1 AND 200),
 reported_release_year integer CHECK(reported_release_year BETWEEN 1900 AND 2200),
 release_hint_date date,
 confirmed_india_release_date date,
 ingested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(source_id,discovery_key),
 CHECK (reported_release_year IS NULL OR confirmed_india_release_date IS NULL OR extract(year FROM confirmed_india_release_date)=reported_release_year)
);
CREATE INDEX movie_discoveries_movie_idx ON movie_discoveries(movie_id,ingested_at DESC,id DESC);
CREATE INDEX external_movies_canonical_idx ON external_movie_ids(movie_id);
CREATE TRIGGER immutable_rows BEFORE UPDATE OR DELETE ON external_movie_ids FOR EACH ROW EXECUTE FUNCTION deny_fact_mutation();
CREATE TRIGGER immutable_rows BEFORE UPDATE OR DELETE ON movie_discoveries FOR EACH ROW EXECUTE FUNCTION deny_fact_mutation();
CREATE TRIGGER discovery_ingest_guard BEFORE INSERT ON movie_discoveries FOR EACH ROW EXECUTE FUNCTION reported_collection_guard();

-- Existing confirmed release dates are immutable on ordinary ingest paths.
-- A year-only open record may receive its first verified date before show insertion.
CREATE FUNCTION release_date_guard() RETURNS trigger LANGUAGE plpgsql
SET search_path=boxoffice,pg_catalog AS $$
BEGIN
 IF NEW.india_release_date IS DISTINCT FROM OLD.india_release_date AND
    (OLD.india_release_date IS NOT NULL OR NEW.india_release_date IS NULL OR EXISTS(SELECT 1 FROM shows WHERE movie_id=OLD.id)) THEN
   RAISE EXCEPTION 'Confirmed release date cannot be changed by ordinary imports' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER guard_movie_release BEFORE UPDATE OF india_release_date ON movies FOR EACH ROW EXECUTE FUNCTION release_date_guard();

ALTER TABLE commercial_reports ADD COLUMN is_final boolean NOT NULL DEFAULT false,
 ADD COLUMN run_ended_on date,
 ADD CHECK (
   (NOT is_final AND run_ended_on IS NULL) OR
   (is_final AND metric='verdict' AND verdict IN ('disaster','flop','below_average','average','above_average','break_even','semi_hit','hit','super_hit','blockbuster','all_time_blockbuster')
    AND scope IN ('worldwide','india') AND quality IN ('producer_reported','distributor_reported','trade_estimate')
    AND run_ended_on IS NOT NULL AND published_on IS NOT NULL AND run_ended_on<=published_on)
 );
CREATE INDEX movie_final_verdict_idx ON commercial_reports(movie_id,ingested_at DESC,id DESC) WHERE is_final;
-- Lifecycle is derived at the same knowledge cutoff as reports. No historical records
-- are deleted or moved. A later screening can reopen the active run automatically.
CREATE FUNCTION movie_lifecycle(p_movie_id bigint,p_at timestamptz)
RETURNS TABLE(tracking_status text,first_show_date date,last_show_date date,archived_on date,final_verdict text,verdict_source_url text,release_hint_date date)
LANGUAGE sql STABLE SET search_path=boxoffice,pg_catalog AS $$
 WITH d AS (
   SELECT (p_at AT TIME ZONE 'Asia/Kolkata')::date AS today,
          m.india_release_date FROM movies m WHERE m.id=p_movie_id
 ), sh AS (
   SELECT min(s.business_date) AS first_date,max(s.business_date) AS last_date,COALESCE(bool_or(s.starts_at>p_at),false) AS future_show
   FROM shows s WHERE s.movie_id=p_movie_id AND s.created_at<=p_at
     AND COALESCE((SELECT e.status FROM show_status_events e WHERE e.show_id=s.id AND e.recorded_at<=p_at
         ORDER BY e.recorded_at DESC,e.id DESC LIMIT 1),'scheduled')<>'cancelled'
 ), verdict AS (
   SELECT c.run_ended_on,c.verdict,c.source_url FROM commercial_reports c
   WHERE c.movie_id=p_movie_id AND c.is_final AND c.ingested_at<=p_at
   ORDER BY c.published_on DESC NULLS LAST,c.ingested_at DESC,c.id DESC LIMIT 1
 ), hint AS (
   SELECT v.release_hint_date FROM movie_discoveries v WHERE v.movie_id=p_movie_id AND v.ingested_at<=p_at AND v.release_hint_date IS NOT NULL
   ORDER BY v.ingested_at DESC,v.id DESC LIMIT 1
 )
 SELECT
 CASE WHEN v.run_ended_on<=d.today AND (sh.last_date IS NULL OR sh.last_date<=v.run_ended_on) AND NOT sh.future_show THEN 'archived'
      WHEN d.india_release_date>d.today THEN 'upcoming'
      WHEN sh.last_date>=d.today-7 THEN 'tracking'
      WHEN sh.last_date IS NOT NULL THEN 'awaiting_verdict'
      WHEN d.india_release_date IS NULL AND h.release_hint_date>d.today THEN 'announced'
      ELSE 'catalogued' END,
 sh.first_date,sh.last_date,
 CASE WHEN v.run_ended_on<=d.today AND (sh.last_date IS NULL OR sh.last_date<=v.run_ended_on) AND NOT sh.future_show THEN v.run_ended_on END,
 CASE WHEN v.run_ended_on<=d.today AND (sh.last_date IS NULL OR sh.last_date<=v.run_ended_on) AND NOT sh.future_show THEN v.verdict END,
 CASE WHEN v.run_ended_on<=d.today AND (sh.last_date IS NULL OR sh.last_date<=v.run_ended_on) AND NOT sh.future_show THEN v.source_url END,
 h.release_hint_date
 FROM d CROSS JOIN sh LEFT JOIN verdict v ON true LEFT JOIN hint h ON true;
$$;
INSERT INTO schema_migrations VALUES(6,clock_timestamp());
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
