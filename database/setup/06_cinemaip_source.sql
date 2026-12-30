-- Optional source-specific migration; existing boxoffice schema stays at version 6.
-- Run as database owner after 01_schema.sql and 02_roles.sql. Safe to replay.
BEGIN;
CREATE SCHEMA IF NOT EXISTS cinemaip;
REVOKE ALL ON SCHEMA cinemaip FROM PUBLIC, anon, authenticated;
CREATE TABLE IF NOT EXISTS cinemaip.movie_links (
    cpid bigint PRIMARY KEY CHECK(cpid>0),
    movie_id bigint NOT NULL UNIQUE REFERENCES boxoffice.movies(id),
    source_title text NOT NULL,
    source_release_date date NOT NULL,
    linked_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE IF NOT EXISTS cinemaip.daily_revisions (
    revision_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cpid bigint NOT NULL REFERENCES cinemaip.movie_links(cpid),
    business_date date NOT NULL,
    source_as_of date NOT NULL,
    observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    gross_paise bigint CHECK(gross_paise>=0),
    net_paise bigint CHECK(net_paise>=0),
    shows bigint CHECK(shows>=0),
    theatres bigint CHECK(theatres>=0),
    tickets_sold bigint CHECK(tickets_sold>=0),
    seats bigint CHECK(seats>=0),
    occupancy_pct numeric(5,2) CHECK(occupancy_pct BETWEEN 0 AND 100),
    net_coverage_pct numeric(5,2) CHECK(net_coverage_pct BETWEEN 0 AND 100),
    CHECK(business_date<=source_as_of),
    CHECK(tickets_sold IS NULL OR seats IS NULL OR tickets_sold<=seats)
);
CREATE INDEX IF NOT EXISTS cinemaip_latest_day ON cinemaip.daily_revisions(cpid,business_date DESC,revision_id DESC);
CREATE INDEX IF NOT EXISTS cinemaip_board_day ON cinemaip.daily_revisions(business_date DESC,cpid,revision_id DESC);
CREATE TABLE IF NOT EXISTS cinemaip.import_runs (
    run_key text PRIMARY KEY,
    source_as_of date NOT NULL,
    matched_movies integer NOT NULL CHECK(matched_movies>=0),
    added_revisions integer NOT NULL CHECK(added_revisions>=0),
    unlinked_movies integer NOT NULL CHECK(unlinked_movies>=0),
    received_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
REVOKE ALL ON ALL TABLES IN SCHEMA cinemaip FROM PUBLIC, anon, authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA cinemaip FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA cinemaip TO boxoffice_api, boxoffice_ingest;
GRANT SELECT ON ALL TABLES IN SCHEMA cinemaip TO boxoffice_api, boxoffice_ingest;
GRANT INSERT ON cinemaip.movie_links, cinemaip.daily_revisions, cinemaip.import_runs TO boxoffice_ingest;
GRANT USAGE ON SEQUENCE cinemaip.daily_revisions_revision_id_seq TO boxoffice_ingest;
COMMIT;
