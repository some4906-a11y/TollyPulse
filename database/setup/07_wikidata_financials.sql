-- Separate open-data archive. Existing boxoffice schema version remains 6.
-- Run as the database owner. Replay safe; preserves every observed source revision.
BEGIN;
CREATE SCHEMA IF NOT EXISTS wikidata_finance;
REVOKE ALL ON SCHEMA wikidata_finance FROM PUBLIC, anon, authenticated;
CREATE TABLE IF NOT EXISTS wikidata_finance.snapshots (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  movie_id bigint NOT NULL REFERENCES boxoffice.movies(id),
  qid text NOT NULL CHECK (qid ~ '^Q[1-9][0-9]{0,14}$'),
  source_revision bigint NOT NULL CHECK(source_revision>0),
  observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  claims jsonb NOT NULL CHECK(jsonb_typeof(claims)='array' AND jsonb_array_length(claims)<=100),
  UNIQUE(qid,source_revision)
);
CREATE INDEX IF NOT EXISTS wikidata_finance_movie_idx
  ON wikidata_finance.snapshots(movie_id,qid,source_revision DESC,observed_at DESC);
REVOKE ALL ON ALL TABLES IN SCHEMA wikidata_finance FROM PUBLIC, anon, authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA wikidata_finance FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA wikidata_finance TO boxoffice_api,boxoffice_ingest;
GRANT SELECT ON wikidata_finance.snapshots TO boxoffice_api,boxoffice_ingest;
GRANT INSERT ON wikidata_finance.snapshots TO boxoffice_ingest;
GRANT USAGE ON SEQUENCE wikidata_finance.snapshots_id_seq TO boxoffice_ingest;
COMMIT;
