\set ON_ERROR_STOP on
BEGIN;
CREATE SCHEMA boxoffice;
SET LOCAL search_path = boxoffice, pg_catalog;
CREATE TABLE schema_migrations (
  version integer PRIMARY KEY, installed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE states (
  code text PRIMARY KEY CHECK (code ~ '^[A-Z]{2}$'),
  name text NOT NULL UNIQUE
);
CREATE TABLE territories (
  code text PRIMARY KEY CHECK (code IN ('NIZAM','CEDED','ANDHRA','ROI')),
  name text NOT NULL UNIQUE
);
CREATE TABLE languages (
  code text PRIMARY KEY CHECK (code ~ '^[a-z]{2,3}$'),
  name text NOT NULL UNIQUE
);
CREATE TABLE cities (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  state_code text NOT NULL REFERENCES states(code),
  name text NOT NULL CHECK (length(trim(name)) > 0),
  slug text NOT NULL CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  coverage_tier smallint GENERATED ALWAYS AS
    (CASE WHEN state_code IN ('AP','TG') THEN 1 ELSE 2 END) STORED,
  tracking_enabled boolean NOT NULL DEFAULT true,
  UNIQUE(state_code,slug),
  UNIQUE(id,state_code)
);
CREATE TABLE venues (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  city_id bigint NOT NULL,
  state_code text NOT NULL,
  territory_code text NOT NULL REFERENCES territories(code),
  name text NOT NULL CHECK (length(trim(name)) > 0),
  slug text NOT NULL CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  kind text NOT NULL CHECK (kind IN ('single_screen','multiplex','other')),
  active boolean NOT NULL DEFAULT true,
  FOREIGN KEY(city_id,state_code) REFERENCES cities(id,state_code),
  CHECK ((state_code='TG' AND territory_code='NIZAM') OR
         (state_code='AP' AND territory_code IN ('ANDHRA','CEDED')) OR
         (state_code NOT IN ('AP','TG') AND territory_code='ROI')),
  UNIQUE(city_id,slug),
  UNIQUE(id,city_id,state_code,territory_code)
);
CREATE TABLE screens (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  venue_id bigint NOT NULL REFERENCES venues(id),
  name text NOT NULL CHECK (length(trim(name)) > 0),
  nominal_capacity integer CHECK (nominal_capacity > 0),
  UNIQUE(venue_id,name),
  UNIQUE(id,venue_id)
);
CREATE TABLE movies (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  slug text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  title text NOT NULL CHECK (length(trim(title)) > 0),
  original_language_code text NOT NULL DEFAULT 'te' REFERENCES languages(code)
    CHECK (original_language_code='te'),
  india_release_date date NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE movie_versions (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  movie_id bigint NOT NULL REFERENCES movies(id),
  language_code text NOT NULL REFERENCES languages(code),
  title text NOT NULL CHECK (length(trim(title)) > 0),
  india_release_date date,
  UNIQUE(movie_id,language_code),
  UNIQUE(id,movie_id,language_code)
);
CREATE TABLE data_sources (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code text NOT NULL UNIQUE CHECK (code ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  name text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('authorized_platform','cinema_pos','manual','distributor')),
  authorization_reference text NOT NULL CHECK (length(trim(authorization_reference)) > 0),
  active boolean NOT NULL DEFAULT true
);
-- One canonical show across platforms, with exactly one authoritative snapshot source.
-- A reschedule cancels the old row and creates a new one; formats do not duplicate a show.
CREATE TABLE shows (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  version_id bigint NOT NULL,
  movie_id bigint NOT NULL,
  language_code text NOT NULL,
  screen_id bigint NOT NULL,
  venue_id bigint NOT NULL,
  city_id bigint NOT NULL,
  state_code text NOT NULL,
  territory_code text NOT NULL,
  primary_source_id bigint NOT NULL REFERENCES data_sources(id),
  starts_at timestamptz NOT NULL,
  business_date date GENERATED ALWAYS AS ((starts_at AT TIME ZONE 'Asia/Kolkata')::date) STORED,
  format text NOT NULL DEFAULT '2D' CHECK (length(trim(format)) > 0),
  show_kind text NOT NULL DEFAULT 'regular' CHECK (show_kind IN ('regular','premiere','benefit','preview')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY(version_id,movie_id,language_code) REFERENCES movie_versions(id,movie_id,language_code),
  FOREIGN KEY(screen_id,venue_id) REFERENCES screens(id,venue_id),
  FOREIGN KEY(venue_id,city_id,state_code,territory_code)
    REFERENCES venues(id,city_id,state_code,territory_code),
  UNIQUE(screen_id,starts_at),
  UNIQUE(id,primary_source_id)
);
CREATE TABLE external_show_ids (
  source_id bigint NOT NULL REFERENCES data_sources(id),
  external_id text NOT NULL CHECK (length(trim(external_id)) > 0),
  show_id bigint NOT NULL REFERENCES shows(id),
  PRIMARY KEY(source_id,external_id)
);
-- Append-only status history. Default status is scheduled. Reinstatement is explicit.
CREATE TABLE show_status_events (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  show_id bigint NOT NULL REFERENCES shows(id),
  status text NOT NULL CHECK (status IN ('scheduled','cancelled')),
  recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  reason text NOT NULL CHECK (length(trim(reason)) > 0),
  actor text NOT NULL CHECK (length(trim(actor)) > 0)
);
CREATE TABLE show_snapshots (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  show_id bigint NOT NULL,
  source_id bigint NOT NULL,
  external_snapshot_key text NOT NULL CHECK (length(trim(external_snapshot_key)) > 0),
  observed_at timestamptz NOT NULL,
  ingested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  inventory_seats integer NOT NULL CHECK (inventory_seats > 0),
  -- Prevent attaching new tier rows to a past committed observation.
  insert_txid bigint NOT NULL DEFAULT txid_current(),
  FOREIGN KEY(show_id,source_id) REFERENCES shows(id,primary_source_id),
  UNIQUE(show_id,source_id,external_snapshot_key),
  CHECK (observed_at <= ingested_at)
);
CREATE TABLE snapshot_tiers (
  snapshot_id bigint NOT NULL REFERENCES show_snapshots(id),
  tier_key text NOT NULL CHECK (length(trim(tier_key)) > 0),
  tier_name text NOT NULL CHECK (length(trim(tier_name)) > 0),
  total_seats integer NOT NULL CHECK (total_seats > 0),
  booked_seats integer NOT NULL CHECK (booked_seats >= 0),
  available_seats integer NOT NULL CHECK (available_seats >= 0),
  blocked_seats integer NOT NULL DEFAULT 0 CHECK (blocked_seats >= 0),
  unknown_seats integer GENERATED ALWAYS AS
    ((total_seats::bigint-booked_seats-available_seats-blocked_seats)::integer) STORED,
  -- INR paise. The quoted face price includes tax, excludes platform/convenience fees.
  quoted_price_paise bigint CHECK (quoted_price_paise >= 0),
  -- Source-confirmed applicable tax basis points; NULL = not known. No assumed tax rate.
  gst_bps integer CHECK (gst_bps BETWEEN 0 AND 10000),
  -- Source-reported cumulative realized ticket revenue, after refunds. Never mix fees.
  actual_gross_paise bigint CHECK (actual_gross_paise >= 0),
  actual_net_paise bigint CHECK (actual_net_paise >= 0),
  CHECK (booked_seats::bigint+available_seats+blocked_seats <= total_seats),
  CHECK (actual_net_paise IS NULL OR
         (actual_gross_paise IS NOT NULL AND actual_net_paise <= actual_gross_paise)),
  PRIMARY KEY(snapshot_id,tier_key)
);
-- Venue walk-up factors: latest recorded event covering the show date wins.
-- A NULL factor resets that date range to 1.0. Only estimated tiers of started
-- single-screen shows are affected, never advance sales or source actuals.
CREATE TABLE walkup_rules (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_id uuid NOT NULL UNIQUE,
  venue_id bigint NOT NULL REFERENCES venues(id),
  valid_from date NOT NULL,
  valid_to date NOT NULL,
  multiplier numeric(6,3) CHECK (multiplier BETWEEN 1 AND 10),
  reason text NOT NULL CHECK (length(trim(reason)) BETWEEN 5 AND 2000),
  actor text NOT NULL CHECK (length(trim(actor)) > 0),
  recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK (valid_from <= valid_to)
);
-- Both amounts supplied or both NULL (clear). Overrides never change seats.
CREATE TABLE show_overrides (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_id uuid NOT NULL UNIQUE,
  show_id bigint NOT NULL REFERENCES shows(id),
  gross_paise bigint CHECK (gross_paise >= 0),
  net_paise bigint CHECK (net_paise >= 0),
  reason text NOT NULL CHECK (length(trim(reason)) BETWEEN 5 AND 2000),
  actor text NOT NULL CHECK (length(trim(actor)) > 0),
  recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK ((gross_paise IS NULL AND net_paise IS NULL) OR
         (gross_paise IS NOT NULL AND net_paise IS NOT NULL AND net_paise <= gross_paise))
);
CREATE INDEX shows_date_movie_idx ON shows(business_date,movie_id);
CREATE INDEX shows_movie_date_idx ON shows(movie_id,business_date);
CREATE INDEX shows_venue_date_idx ON shows(venue_id,business_date);
CREATE INDEX shows_city_date_idx ON shows(city_id,business_date);
CREATE INDEX snapshots_latest_idx ON show_snapshots(show_id,observed_at DESC,id DESC) INCLUDE (ingested_at);
CREATE INDEX statuses_latest_idx ON show_status_events(show_id,recorded_at DESC,id DESC);
CREATE INDEX overrides_latest_idx ON show_overrides(show_id,recorded_at DESC,id DESC);
CREATE INDEX walkup_latest_idx ON walkup_rules(venue_id,recorded_at DESC,id DESC) INCLUDE(valid_from,valid_to,multiplier);
CREATE INDEX venues_city_idx ON venues(city_id);
CREATE INDEX versions_movie_idx ON movie_versions(movie_id);
CREATE INDEX external_show_canonical_idx ON external_show_ids(show_id);
-- Append-only facts and adjustments; corrections are new snapshots/status/rule events.
CREATE FUNCTION deny_fact_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Table % is append-only', TG_TABLE_NAME USING ERRCODE='55000';
END;
$$;
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['shows','show_status_events','show_snapshots','snapshot_tiers','walkup_rules','show_overrides']
  LOOP
    EXECUTE format('CREATE TRIGGER immutable_rows BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION deny_fact_mutation()', t);
  END LOOP;
END;
$$;
CREATE FUNCTION validate_show_source() RETURNS trigger
LANGUAGE plpgsql SET search_path = boxoffice, pg_catalog AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM data_sources WHERE id=NEW.primary_source_id AND active)
     OR NOT EXISTS (SELECT 1 FROM venues v JOIN cities c ON c.id=v.city_id
                    WHERE v.id=NEW.venue_id AND v.active AND c.tracking_enabled) THEN
    RAISE EXCEPTION 'Source or market/venue not enabled' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER active_show_source BEFORE INSERT ON shows FOR EACH ROW EXECUTE FUNCTION validate_show_source();
CREATE FUNCTION snapshot_parent_guard() RETURNS trigger LANGUAGE plpgsql
SET search_path = boxoffice, pg_catalog AS $$
BEGIN
  -- Server sets the ingest timestamp and transaction identifier, not the provider.
  NEW.ingested_at := clock_timestamp();
  NEW.insert_txid := txid_current();
  IF NOT EXISTS(SELECT 1 FROM data_sources WHERE id=NEW.source_id AND active) THEN
    RAISE EXCEPTION 'Source not enabled' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER snapshot_parent BEFORE INSERT ON show_snapshots FOR EACH ROW EXECUTE FUNCTION snapshot_parent_guard();
CREATE FUNCTION snapshot_tier_guard() RETURNS trigger LANGUAGE plpgsql
SET search_path = boxoffice, pg_catalog AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM show_snapshots WHERE id=NEW.snapshot_id AND insert_txid=txid_current()) THEN
    RAISE EXCEPTION 'Tiers must be added in the snapshot creation transaction' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER snapshot_tier_insert BEFORE INSERT ON snapshot_tiers FOR EACH ROW EXECUTE FUNCTION snapshot_tier_guard();
CREATE FUNCTION validate_snapshot_total() RETURNS trigger LANGUAGE plpgsql
SET search_path = boxoffice, pg_catalog AS $$
BEGIN
  IF (SELECT COALESCE(sum(total_seats),0) FROM snapshot_tiers WHERE snapshot_id=NEW.id)
      <> NEW.inventory_seats THEN
    RAISE EXCEPTION 'Incomplete snapshot %: tier inventory must equal snapshot inventory', NEW.id USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER snapshot_total_validation AFTER INSERT ON show_snapshots
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_snapshot_total();
CREATE FUNCTION adjustment_guard() RETURNS trigger LANGUAGE plpgsql
SET search_path = boxoffice, pg_catalog AS $$
BEGIN
  NEW.recorded_at := clock_timestamp();
  IF TG_TABLE_NAME='walkup_rules' THEN
    IF NOT EXISTS(SELECT 1 FROM venues WHERE id=NEW.venue_id AND kind='single_screen') THEN
      RAISE EXCEPTION 'Walk-up rule requires a single-screen venue' USING ERRCODE='23514';
    END IF;
  ELSIF NOT EXISTS(SELECT 1 FROM shows WHERE id=NEW.show_id AND starts_at <= NEW.recorded_at) THEN
    RAISE EXCEPTION 'Override requires a show that has started' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER walkup_guard BEFORE INSERT ON walkup_rules FOR EACH ROW EXECUTE FUNCTION adjustment_guard();
CREATE TRIGGER override_guard BEFORE INSERT ON show_overrides FOR EACH ROW EXECUTE FUNCTION adjustment_guard();
INSERT INTO schema_migrations VALUES (1,clock_timestamp());
COMMIT;
