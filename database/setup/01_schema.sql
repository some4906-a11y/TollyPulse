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
BEGIN;
SET LOCAL search_path=boxoffice,pg_catalog;
-- Canonical per-show fact at a reproducible knowledge cutoff. Scope dates BEFORE any
-- lateral lookup. All monetary calculations use decimal arithmetic (INR paise).
CREATE FUNCTION show_facts(
  p_from date, p_to date, p_as_of timestamptz,
  p_movie_id bigint DEFAULT NULL, p_advance_only boolean DEFAULT false
) RETURNS TABLE (
  show_id bigint, movie_id bigint, movie_slug text, movie_title text,
  business_date date, day_number integer, starts_at timestamptz,
  show_kind text, format text,
  language_code text, city_id bigint, city_name text, state_code text,
  territory_code text, venue_id bigint, venue_name text,
  snapshot_id bigint, observed_at timestamptz,
  total_seats bigint, booked_seats bigint, available_seats bigint,
  blocked_seats bigint, unknown_seats bigint,
  raw_gross_paise numeric, raw_net_paise numeric,
  gross_paise numeric, net_paise numeric,
  gross_method text, net_method text, walkup_applied boolean, override_applied boolean
) LANGUAGE sql STABLE SET search_path=boxoffice,pg_catalog AS $$
  WITH scope AS (
    SELECT s.*, m.slug AS movie_slug, m.title AS movie_title, m.india_release_date,
           v.kind AS venue_kind, v.name AS venue_name, c.name AS city_name
    FROM shows s
    JOIN movies m ON m.id=s.movie_id
    JOIN venues v ON v.id=s.venue_id
    JOIN cities c ON c.id=s.city_id
    LEFT JOIN LATERAL (
      SELECT se.status FROM show_status_events se
      WHERE se.show_id=s.id AND se.recorded_at<=p_as_of
      ORDER BY se.recorded_at DESC,se.id DESC LIMIT 1
    ) st ON true
    WHERE s.business_date BETWEEN p_from AND p_to AND s.created_at<=p_as_of
      AND (p_movie_id IS NULL OR s.movie_id=p_movie_id)
      AND (NOT p_advance_only OR s.starts_at>p_as_of)
      AND COALESCE(st.status,'scheduled')<>'cancelled'
  ), selected AS (
    SELECT sc.*, sn.id AS snapshot_id, sn.observed_at,
           COALESCE(w.multiplier,1::numeric) AS factor,
           (ov.gross_paise IS NOT NULL) AS overridden,
           ov.gross_paise AS override_gross, ov.net_paise AS override_net
    FROM scope sc
    LEFT JOIN LATERAL (
      SELECT ss.id,ss.observed_at FROM show_snapshots ss
      WHERE ss.show_id=sc.id AND ss.observed_at<=p_as_of AND ss.ingested_at<=p_as_of
      ORDER BY ss.observed_at DESC,ss.id DESC LIMIT 1
    ) sn ON true
    LEFT JOIN LATERAL (
      SELECT wr.multiplier FROM walkup_rules wr
      WHERE wr.venue_id=sc.venue_id AND wr.recorded_at<=p_as_of
        AND sc.business_date BETWEEN wr.valid_from AND wr.valid_to
        AND sc.venue_kind='single_screen' AND sc.starts_at<=p_as_of AND NOT p_advance_only
      ORDER BY wr.recorded_at DESC,wr.id DESC LIMIT 1
    ) w ON true
    LEFT JOIN LATERAL (
      SELECT so.gross_paise,so.net_paise FROM show_overrides so
      WHERE so.show_id=sc.id AND so.recorded_at<=p_as_of
        AND sc.starts_at<=p_as_of AND NOT p_advance_only
      ORDER BY so.recorded_at DESC,so.id DESC LIMIT 1
    ) ov ON true
  ), tier_values AS (
    SELECT s.id AS show_id, t.total_seats,t.booked_seats,t.available_seats,t.blocked_seats,t.unknown_seats,
      CASE WHEN t.actual_gross_paise IS NOT NULL THEN t.actual_gross_paise::numeric
           WHEN t.booked_seats=0 THEN 0::numeric
           ELSE t.booked_seats::numeric*t.quoted_price_paise END AS raw_gross,
      CASE WHEN t.actual_gross_paise IS NOT NULL THEN t.actual_gross_paise::numeric
           WHEN t.booked_seats=0 THEN 0::numeric
           ELSE LEAST(t.total_seats-t.blocked_seats,
                       round(t.booked_seats*s.factor))*t.quoted_price_paise END AS adjusted_gross,
      t.actual_gross_paise IS NOT NULL AS actual_gross,
      t.actual_net_paise IS NOT NULL AS actual_net,
      t.actual_net_paise, t.gst_bps,
      (t.actual_gross_paise IS NULL AND t.quoted_price_paise>0 AND
        LEAST(t.total_seats-t.blocked_seats,round(t.booked_seats*s.factor))>t.booked_seats) AS walked
    FROM selected s JOIN snapshot_tiers t ON t.snapshot_id=s.snapshot_id
  ), net_values AS (
    SELECT t.*,
      CASE WHEN t.actual_net THEN t.actual_net_paise::numeric
           WHEN t.raw_gross=0 THEN 0::numeric
           ELSE round(t.raw_gross*10000/(10000+t.gst_bps)) END AS raw_net,
      CASE WHEN t.actual_net THEN t.actual_net_paise::numeric
           WHEN t.adjusted_gross=0 THEN 0::numeric
           ELSE round(t.adjusted_gross*10000/(10000+t.gst_bps)) END AS adjusted_net
    FROM tier_values t
  ), rolled AS (
    SELECT n.show_id,
      sum(n.total_seats) AS total_seats,sum(n.booked_seats) AS booked_seats,
      sum(n.available_seats) AS available_seats,sum(n.blocked_seats) AS blocked_seats,
      sum(n.unknown_seats) AS unknown_seats,
      CASE WHEN count(n.raw_gross)=count(*) THEN sum(n.raw_gross) END AS raw_gross,
      CASE WHEN count(n.raw_net)=count(*) THEN sum(n.raw_net) END AS raw_net,
      CASE WHEN count(n.adjusted_gross)=count(*) THEN sum(n.adjusted_gross) END AS adjusted_gross,
      CASE WHEN count(n.adjusted_net)=count(*) THEN sum(n.adjusted_net) END AS adjusted_net,
      bool_and(n.actual_gross) AS all_gross_actual,
      bool_and(n.actual_net) AS all_net_actual,
      COALESCE(bool_or(n.walked),false) AS walked
    FROM net_values n GROUP BY n.show_id
  )
  SELECT s.id,s.movie_id,s.movie_slug,s.movie_title,s.business_date,
    (s.business_date-s.india_release_date)+1,s.starts_at,s.show_kind,s.format,
    s.language_code,s.city_id,s.city_name,s.state_code,s.territory_code,s.venue_id,s.venue_name,
    s.snapshot_id,s.observed_at,r.total_seats,r.booked_seats,r.available_seats,r.blocked_seats,r.unknown_seats,
    r.raw_gross,r.raw_net,
    CASE WHEN s.overridden THEN s.override_gross::numeric ELSE r.adjusted_gross END,
    CASE WHEN s.overridden THEN s.override_net::numeric ELSE r.adjusted_net END,
    CASE WHEN s.overridden THEN 'manual_override' WHEN r.adjusted_gross IS NULL THEN 'missing'
         WHEN r.all_gross_actual THEN 'source_reported' WHEN r.walked THEN 'walkup_estimate' ELSE 'price_estimate' END,
    CASE WHEN s.overridden THEN 'manual_override' WHEN r.adjusted_net IS NULL THEN 'missing'
         WHEN r.all_net_actual THEN 'source_reported' WHEN r.walked THEN 'walkup_estimate' ELSE 'tax_estimate' END,
    (COALESCE(r.walked,false) AND NOT s.overridden),s.overridden
  FROM selected s LEFT JOIN rolled r ON r.show_id=s.id;
$$;
INSERT INTO schema_migrations VALUES (2,clock_timestamp());
COMMIT;
BEGIN;
SET LOCAL search_path=boxoffice,pg_catalog;
-- Stable idempotency for operator cancellation/reinstatement.
ALTER TABLE show_status_events ADD COLUMN request_id uuid UNIQUE;
INSERT INTO schema_migrations VALUES (3,clock_timestamp());
COMMIT;
BEGIN;
SET LOCAL search_path=boxoffice,pg_catalog;
ALTER TABLE show_snapshots ADD COLUMN observation_kind text NOT NULL DEFAULT 'confirmed_sales'
  CHECK (observation_kind IN ('confirmed_sales','availability_only')),
  ADD COLUMN evidence_url text CHECK (evidence_url ~ '^https://[^[:space:]]+$');
ALTER TABLE data_sources DROP CONSTRAINT data_sources_kind_check;
ALTER TABLE data_sources ADD CHECK (kind IN ('authorized_platform','cinema_pos','manual','distributor','public_report','open_catalog'));
ALTER TABLE movies ALTER COLUMN india_release_date DROP NOT NULL,
  ADD COLUMN release_year integer CHECK (release_year BETWEEN 1900 AND 2200),
  ADD COLUMN catalog_source_url text CHECK (catalog_source_url ~ '^https://[^[:space:]]+$'),
  ADD CHECK (india_release_date IS NULL OR release_year IS NULL OR extract(year FROM india_release_date)=release_year);
CREATE INDEX movie_archive_year_idx ON movies ((COALESCE(release_year,extract(year FROM india_release_date)::integer)) DESC,id DESC);

-- Paid bookings are unknown for an availability-only observation. Its stored zero
-- is an internal inventory bookkeeping sentinel, not a known zero-sale count.
CREATE OR REPLACE FUNCTION validate_snapshot_total() RETURNS trigger LANGUAGE plpgsql
SET search_path=boxoffice,pg_catalog AS $$
BEGIN
  IF (SELECT COALESCE(sum(total_seats),0) FROM snapshot_tiers WHERE snapshot_id=NEW.id) <> NEW.inventory_seats THEN
    RAISE EXCEPTION 'Incomplete snapshot inventory' USING ERRCODE='23514';
  END IF;
  IF NEW.observation_kind='availability_only' AND EXISTS (
      SELECT 1 FROM snapshot_tiers WHERE snapshot_id=NEW.id
        AND (booked_seats<>0 OR actual_gross_paise IS NOT NULL OR actual_net_paise IS NOT NULL)) THEN
    RAISE EXCEPTION 'Availability observations cannot assert paid bookings or revenue' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END;
$$;

-- Historical assertions are append-only and deliberately not part of show_facts.
-- A worldwide claim can overlap with India, overseas and every territorial row.
CREATE TABLE reported_collections (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  movie_id bigint NOT NULL REFERENCES movies(id),
  source_id bigint NOT NULL REFERENCES data_sources(id),
  report_key text NOT NULL CHECK (length(trim(report_key)) BETWEEN 1 AND 200),
  source_url text NOT NULL CHECK (source_url ~ '^https://[^[:space:]]+$'),
  scope text NOT NULL CHECK (scope IN ('worldwide','india','overseas','country','state','territory')),
  scope_code text NOT NULL DEFAULT '',
  language_code text REFERENCES languages(code),
  metric text NOT NULL CHECK (metric IN ('gross','net','distributor_share')),
  -- Keep source currency and exact integer minor units; no implicit FX conversion.
  currency_code text NOT NULL CHECK (currency_code IN ('INR','USD','EUR','GBP','AUD','CAD','NZD','AED','SGD','MYR','SAR','QAR','JPY','KWD','BHD','OMR')),
  amount_minor bigint NOT NULL CHECK (amount_minor>=0),
  period_kind text NOT NULL CHECK (period_kind IN ('daily','period','cumulative','lifetime','unspecified')),
  period_start date,
  period_end date,
  published_on date,
  quality text NOT NULL CHECK (quality IN ('producer_reported','distributor_reported','cinema_reported','trade_estimate','published_unverified')),
  notes text CHECK (length(notes)<=2000),
  ingested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(source_id,report_key),
  CHECK (
    (scope IN ('worldwide','india','overseas') AND scope_code='') OR
    (scope='country' AND scope_code ~ '^[A-Z]{2}$') OR
    (scope='state' AND scope_code ~ '^[A-Z]{2}$') OR
    (scope='territory' AND scope_code IN ('NIZAM','CEDED','ANDHRA','UTTARANDHRA','EAST_GODAVARI','WEST_GODAVARI','KRISHNA','GUNTUR','NELLORE','AP_TG','ROI','OVERSEAS'))
  ),
  CHECK (period_start IS NULL OR (period_end IS NOT NULL AND period_start<=period_end)),
  CHECK (CASE period_kind
    WHEN 'daily' THEN period_start IS NOT NULL AND period_end IS NOT NULL AND period_start=period_end
    WHEN 'period' THEN period_start IS NOT NULL AND period_end IS NOT NULL
    WHEN 'cumulative' THEN period_end IS NOT NULL
    ELSE period_start IS NULL AND period_end IS NULL END),
  CHECK (published_on IS NULL OR period_end IS NULL OR period_end<=published_on),
  CHECK (published_on IS NULL OR published_on<=(ingested_at AT TIME ZONE 'Asia/Kolkata')::date)
);
CREATE INDEX reported_collection_movie_idx ON reported_collections(movie_id,scope,period_kind,ingested_at DESC,id DESC);
CREATE INDEX reported_collection_recent_idx ON reported_collections(ingested_at DESC,id DESC);
CREATE TRIGGER immutable_rows BEFORE UPDATE OR DELETE ON reported_collections FOR EACH ROW EXECUTE FUNCTION deny_fact_mutation();
CREATE FUNCTION reported_collection_guard() RETURNS trigger LANGUAGE plpgsql
SET search_path=boxoffice,pg_catalog AS $$
BEGIN
  NEW.ingested_at := clock_timestamp();
  IF NOT EXISTS(SELECT 1 FROM data_sources WHERE id=NEW.source_id AND active) THEN
    RAISE EXCEPTION 'Source not enabled' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER reported_collection_insert BEFORE INSERT ON reported_collections FOR EACH ROW EXECUTE FUNCTION reported_collection_guard();

CREATE OR REPLACE FUNCTION show_facts(
  p_from date, p_to date, p_as_of timestamptz,
  p_movie_id bigint DEFAULT NULL, p_advance_only boolean DEFAULT false
) RETURNS TABLE (
  show_id bigint, movie_id bigint, movie_slug text, movie_title text,
  business_date date, day_number integer, starts_at timestamptz,
  show_kind text, format text,
  language_code text, city_id bigint, city_name text, state_code text,
  territory_code text, venue_id bigint, venue_name text,
  snapshot_id bigint, observed_at timestamptz,
  total_seats bigint, booked_seats bigint, available_seats bigint,
  blocked_seats bigint, unknown_seats bigint,
  raw_gross_paise numeric, raw_net_paise numeric,
  gross_paise numeric, net_paise numeric,
  gross_method text, net_method text, walkup_applied boolean, override_applied boolean
) LANGUAGE sql STABLE SET search_path=boxoffice,pg_catalog AS $$
  WITH scope AS (
    SELECT s.*, m.slug AS movie_slug, m.title AS movie_title, m.india_release_date,
           v.kind AS venue_kind, v.name AS venue_name, c.name AS city_name
    FROM shows s
    JOIN movies m ON m.id=s.movie_id
    JOIN venues v ON v.id=s.venue_id
    JOIN cities c ON c.id=s.city_id
    LEFT JOIN LATERAL (
      SELECT se.status FROM show_status_events se
      WHERE se.show_id=s.id AND se.recorded_at<=p_as_of
      ORDER BY se.recorded_at DESC,se.id DESC LIMIT 1
    ) st ON true
    WHERE s.business_date BETWEEN p_from AND p_to AND s.created_at<=p_as_of
      AND (p_movie_id IS NULL OR s.movie_id=p_movie_id)
      AND (NOT p_advance_only OR s.starts_at>p_as_of)
      AND COALESCE(st.status,'scheduled')<>'cancelled'
  ), selected AS (
    SELECT sc.*, sn.id AS snapshot_id, sn.observed_at, sn.observation_kind,
           COALESCE(w.multiplier,1::numeric) AS factor,
           (ov.gross_paise IS NOT NULL) AS overridden,
           ov.gross_paise AS override_gross, ov.net_paise AS override_net
    FROM scope sc
    LEFT JOIN LATERAL (
      SELECT ss.id,ss.observed_at,ss.observation_kind FROM show_snapshots ss
      WHERE ss.show_id=sc.id AND ss.observed_at<=p_as_of AND ss.ingested_at<=p_as_of
      ORDER BY ss.observed_at DESC,ss.id DESC LIMIT 1
    ) sn ON true
    LEFT JOIN LATERAL (
      SELECT wr.multiplier FROM walkup_rules wr
      WHERE wr.venue_id=sc.venue_id AND wr.recorded_at<=p_as_of
        AND sc.business_date BETWEEN wr.valid_from AND wr.valid_to
        AND sc.venue_kind='single_screen' AND sc.starts_at<=p_as_of AND NOT p_advance_only
      ORDER BY wr.recorded_at DESC,wr.id DESC LIMIT 1
    ) w ON true
    LEFT JOIN LATERAL (
      SELECT so.gross_paise,so.net_paise FROM show_overrides so
      WHERE so.show_id=sc.id AND so.recorded_at<=p_as_of
        AND sc.starts_at<=p_as_of AND NOT p_advance_only
      ORDER BY so.recorded_at DESC,so.id DESC LIMIT 1
    ) ov ON true
  ), tier_values AS (
    SELECT s.id AS show_id, t.total_seats,CASE WHEN s.observation_kind='availability_only' THEN NULL ELSE t.booked_seats END AS booked_seats,t.available_seats,t.blocked_seats,t.unknown_seats,
      CASE WHEN s.observation_kind='availability_only' THEN NULL::numeric
           WHEN t.actual_gross_paise IS NOT NULL THEN t.actual_gross_paise::numeric
           WHEN t.booked_seats=0 THEN 0::numeric
           ELSE t.booked_seats::numeric*t.quoted_price_paise END AS raw_gross,
      CASE WHEN s.observation_kind='availability_only' THEN NULL::numeric
           WHEN t.actual_gross_paise IS NOT NULL THEN t.actual_gross_paise::numeric
           WHEN t.booked_seats=0 THEN 0::numeric
           ELSE LEAST(t.total_seats-t.blocked_seats,
                       round(t.booked_seats*s.factor))*t.quoted_price_paise END AS adjusted_gross,
      t.actual_gross_paise IS NOT NULL AS actual_gross,
      t.actual_net_paise IS NOT NULL AS actual_net,
      t.actual_net_paise, t.gst_bps,
      (s.observation_kind='confirmed_sales' AND t.actual_gross_paise IS NULL AND t.quoted_price_paise>0 AND
        LEAST(t.total_seats-t.blocked_seats,round(t.booked_seats*s.factor))>t.booked_seats) AS walked
    FROM selected s JOIN snapshot_tiers t ON t.snapshot_id=s.snapshot_id
  ), net_values AS (
    SELECT t.*,
      CASE WHEN t.actual_net THEN t.actual_net_paise::numeric
           WHEN t.raw_gross=0 THEN 0::numeric
           ELSE round(t.raw_gross*10000/(10000+t.gst_bps)) END AS raw_net,
      CASE WHEN t.actual_net THEN t.actual_net_paise::numeric
           WHEN t.adjusted_gross=0 THEN 0::numeric
           ELSE round(t.adjusted_gross*10000/(10000+t.gst_bps)) END AS adjusted_net
    FROM tier_values t
  ), rolled AS (
    SELECT n.show_id,
      sum(n.total_seats) AS total_seats,sum(n.booked_seats) AS booked_seats,
      sum(n.available_seats) AS available_seats,sum(n.blocked_seats) AS blocked_seats,
      sum(n.unknown_seats) AS unknown_seats,
      CASE WHEN count(n.raw_gross)=count(*) THEN sum(n.raw_gross) END AS raw_gross,
      CASE WHEN count(n.raw_net)=count(*) THEN sum(n.raw_net) END AS raw_net,
      CASE WHEN count(n.adjusted_gross)=count(*) THEN sum(n.adjusted_gross) END AS adjusted_gross,
      CASE WHEN count(n.adjusted_net)=count(*) THEN sum(n.adjusted_net) END AS adjusted_net,
      bool_and(n.actual_gross) AS all_gross_actual,
      bool_and(n.actual_net) AS all_net_actual,
      COALESCE(bool_or(n.walked),false) AS walked
    FROM net_values n GROUP BY n.show_id
  )
  SELECT s.id,s.movie_id,s.movie_slug,s.movie_title,s.business_date,
    (s.business_date-s.india_release_date)+1,s.starts_at,s.show_kind,s.format,
    s.language_code,s.city_id,s.city_name,s.state_code,s.territory_code,s.venue_id,s.venue_name,
    s.snapshot_id,s.observed_at,r.total_seats,r.booked_seats,r.available_seats,r.blocked_seats,r.unknown_seats,
    r.raw_gross,r.raw_net,
    CASE WHEN s.overridden THEN s.override_gross::numeric ELSE r.adjusted_gross END,
    CASE WHEN s.overridden THEN s.override_net::numeric ELSE r.adjusted_net END,
    CASE WHEN s.overridden THEN 'manual_override' WHEN r.adjusted_gross IS NULL THEN 'missing'
         WHEN r.all_gross_actual THEN 'source_reported' WHEN r.walked THEN 'walkup_estimate' ELSE 'price_estimate' END,
    CASE WHEN s.overridden THEN 'manual_override' WHEN r.adjusted_net IS NULL THEN 'missing'
         WHEN r.all_net_actual THEN 'source_reported' WHEN r.walked THEN 'walkup_estimate' ELSE 'tax_estimate' END,
    (COALESCE(r.walked,false) AND NOT s.overridden),s.overridden
  FROM selected s LEFT JOIN rolled r ON r.show_id=s.id;
$$;
INSERT INTO schema_migrations VALUES (4,clock_timestamp());
COMMIT;
BEGIN;
SET LOCAL search_path=boxoffice,pg_catalog;
-- Source-specific profile assertions. Corrections create new immutable versions.
CREATE TABLE movie_profiles (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 movie_id bigint NOT NULL REFERENCES movies(id),
 source_id bigint NOT NULL REFERENCES data_sources(id),
 profile_key text NOT NULL CHECK (length(trim(profile_key)) BETWEEN 1 AND 200),
 source_url text NOT NULL CHECK (source_url ~ '^https://[^[:space:]]+$'),
 text_language text NOT NULL CHECK (text_language IN ('en','te','hi','ta','kn','ml')),
 text_license text NOT NULL CHECK (text_license IN ('CC0','CC-BY-SA-4.0','original_summary','authorized')),
 description text CHECK (length(description) BETWEEN 1 AND 500),
 synopsis text CHECK (length(synopsis) BETWEEN 1 AND 4000),
 cast_names text[] NOT NULL DEFAULT '{}',
 directors text[] NOT NULL DEFAULT '{}',
 producers text[] NOT NULL DEFAULT '{}',
 production_companies text[] NOT NULL DEFAULT '{}',
 genres text[] NOT NULL DEFAULT '{}',
 runtime_minutes integer CHECK(runtime_minutes BETWEEN 1 AND 1440),
 ingested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(source_id,profile_key),
 CHECK (cardinality(cast_names)<=200 AND cardinality(directors)<=30 AND cardinality(producers)<=50 AND cardinality(production_companies)<=50 AND cardinality(genres)<=30),
 CHECK (description IS NOT NULL OR synopsis IS NOT NULL OR cardinality(cast_names)>0 OR cardinality(directors)>0 OR cardinality(producers)>0 OR cardinality(production_companies)>0 OR cardinality(genres)>0 OR runtime_minutes IS NOT NULL)
);
CREATE INDEX movie_profile_latest_idx ON movie_profiles(movie_id,source_id,text_language,ingested_at DESC,id DESC);
-- Do not confuse rights sales, production cost, distributor share and gross collections.
CREATE TABLE commercial_reports (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 movie_id bigint NOT NULL REFERENCES movies(id),
 source_id bigint NOT NULL REFERENCES data_sources(id),
 report_key text NOT NULL CHECK(length(trim(report_key)) BETWEEN 1 AND 200),
 source_url text NOT NULL CHECK(source_url ~ '^https://[^[:space:]]+$'),
 metric text NOT NULL CHECK(metric IN ('production_budget','total_budget','theatrical_rights','break_even_share','verdict')),
 scope text NOT NULL CHECK(scope IN ('film','worldwide','india','overseas','country','state','territory')),
 scope_code text NOT NULL DEFAULT '',
 currency_code text CHECK(currency_code IN ('INR','USD','EUR','GBP','AUD','CAD','NZD','AED','SGD','MYR','SAR','QAR','JPY','KWD','BHD','OMR')),
 amount_minor bigint CHECK(amount_minor>=0),
 amount_high_minor bigint CHECK(amount_high_minor>=0),
 rights_type text CHECK(rights_type IN ('sale_price','minimum_guarantee','advance','estimated_value','unspecified')),
 distributor text CHECK(length(distributor) BETWEEN 1 AND 200),
 verdict text CHECK(verdict IN ('disaster','flop','below_average','average','above_average','break_even','semi_hit','hit','super_hit','blockbuster','all_time_blockbuster','pending')),
 published_on date,
 quality text NOT NULL CHECK(quality IN ('producer_reported','distributor_reported','cinema_reported','trade_estimate','published_unverified')),
 notes text CHECK(length(notes)<=2000),
 ingested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(source_id,report_key),
 CHECK ((scope IN ('film','worldwide','india','overseas') AND scope_code='') OR
 (scope IN ('country','state') AND scope_code ~ '^[A-Z]{2}$') OR
 (scope='territory' AND scope_code IN ('NIZAM','CEDED','ANDHRA','UTTARANDHRA','EAST_GODAVARI','WEST_GODAVARI','KRISHNA','GUNTUR','NELLORE','AP_TG','ROI','OVERSEAS'))),
 CHECK ((metric IN ('production_budget','total_budget') AND scope='film') OR (metric NOT IN ('production_budget','total_budget') AND scope<>'film')),
 CHECK ((metric='verdict' AND verdict IS NOT NULL AND currency_code IS NULL AND amount_minor IS NULL AND amount_high_minor IS NULL) OR
 (metric<>'verdict' AND verdict IS NULL AND currency_code IS NOT NULL AND (amount_minor IS NOT NULL OR (metric='theatrical_rights' AND distributor IS NOT NULL)) AND (amount_high_minor IS NULL OR (amount_minor IS NOT NULL AND amount_high_minor>=amount_minor)))),
 CHECK ((metric='theatrical_rights' AND rights_type IS NOT NULL) OR (metric<>'theatrical_rights' AND rights_type IS NULL AND distributor IS NULL)),
 CHECK (published_on IS NULL OR published_on<=(ingested_at AT TIME ZONE 'Asia/Kolkata')::date)
);
CREATE INDEX commercial_movie_idx ON commercial_reports(movie_id,metric,scope,published_on DESC,ingested_at DESC,id DESC);
CREATE TRIGGER immutable_rows BEFORE UPDATE OR DELETE ON movie_profiles FOR EACH ROW EXECUTE FUNCTION deny_fact_mutation();
CREATE TRIGGER immutable_rows BEFORE UPDATE OR DELETE ON commercial_reports FOR EACH ROW EXECUTE FUNCTION deny_fact_mutation();
-- Both tables use the source-active and server ingest-time guard from migration 4.
CREATE TRIGGER profile_ingest_guard BEFORE INSERT ON movie_profiles FOR EACH ROW EXECUTE FUNCTION reported_collection_guard();
CREATE TRIGGER commercial_ingest_guard BEFORE INSERT ON commercial_reports FOR EACH ROW EXECUTE FUNCTION reported_collection_guard();
INSERT INTO schema_migrations VALUES (5,clock_timestamp());
COMMIT;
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
SET LOCAL search_path=boxoffice,pg_catalog;
INSERT INTO languages(code,name) VALUES ('te','Telugu'),('hi','Hindi'),('ta','Tamil'),('kn','Kannada'),('ml','Malayalam'),('en','English') ON CONFLICT DO NOTHING;
INSERT INTO territories(code,name) VALUES ('NIZAM','Nizam'),('CEDED','Ceded'),('ANDHRA','Andhra'),('ROI','Rest of India') ON CONFLICT DO NOTHING;
-- Internal state codes (TG for Telangana, OD for Odisha); use consistently in ingestion.
INSERT INTO states(code,name) VALUES
('AP','Andhra Pradesh'),('TG','Telangana'),('KA','Karnataka'),('TN','Tamil Nadu'),
('MH','Maharashtra'),('DL','Delhi'),('HR','Haryana'),('UP','Uttar Pradesh'),('WB','West Bengal'),
('GJ','Gujarat'),('KL','Kerala'),('OD','Odisha'),('AS','Assam'),('AR','Arunachal Pradesh'),
('BR','Bihar'),('CG','Chhattisgarh'),('GA','Goa'),('HP','Himachal Pradesh'),('JH','Jharkhand'),
('MP','Madhya Pradesh'),('MN','Manipur'),('ML','Meghalaya'),('MZ','Mizoram'),('NL','Nagaland'),
('PB','Punjab'),('RJ','Rajasthan'),('SK','Sikkim'),('TR','Tripura'),('UK','Uttarakhand'),
('AN','Andaman and Nicobar Islands'),('CH','Chandigarh'),('DH','Dadra and Nagar Haveli and Daman and Diu'),
('JK','Jammu and Kashmir'),('LA','Ladakh'),('LD','Lakshadweep'),('PY','Puducherry') ON CONFLICT DO NOTHING;
-- Configurable launch candidates, NOT a researched popularity ranking or verified venue coverage.
-- Exactly 30 separate ROI city markets; NCR is modeled by component city.
INSERT INTO cities(state_code,name,slug) VALUES
('KA','Bengaluru','bengaluru'),('TN','Chennai','chennai'),('MH','Mumbai','mumbai'),
('MH','Pune','pune'),('DL','Delhi','delhi'),('HR','Gurugram','gurugram'),
('UP','Noida','noida'),('UP','Ghaziabad','ghaziabad'),('HR','Faridabad','faridabad'),
('WB','Kolkata','kolkata'),('KA','Mysuru','mysuru'),('KA','Ballari','ballari'),
('KA','Hubballi','hubballi'),('KA','Mangaluru','mangaluru'),('KA','Belagavi','belagavi'),
('KA','Tumakuru','tumakuru'),('KA','Raichur','raichur'),('GJ','Ahmedabad','ahmedabad'),
('GJ','Surat','surat'),('GJ','Vadodara','vadodara'),('MH','Nagpur','nagpur'),
('MH','Nashik','nashik'),('MH','Thane','thane'),('MH','Navi Mumbai','navi-mumbai'),
('TN','Coimbatore','coimbatore'),('TN','Madurai','madurai'),('TN','Tiruchirappalli','tiruchirappalli'),
('KL','Kochi','kochi'),('KL','Thiruvananthapuram','thiruvananthapuram'),('OD','Bhubaneswar','bhubaneswar')
ON CONFLICT(state_code,slug) DO NOTHING;
-- Initial AP/TG catalog only. Import the verified complete town/venue roster in phase 3.
INSERT INTO cities(state_code,name,slug) VALUES
('AP','Visakhapatnam','visakhapatnam'),('AP','Vijayawada','vijayawada'),('AP','Guntur','guntur'),
('AP','Tirupati','tirupati'),('AP','Kurnool','kurnool'),('AP','Nellore','nellore'),
('AP','Rajamahendravaram','rajamahendravaram'),('AP','Kakinada','kakinada'),('AP','Anantapur','anantapur'),
('AP','Kadapa','kadapa'),('AP','Srikakulam','srikakulam'),('AP','Vizianagaram','vizianagaram'),
('TG','Hyderabad','hyderabad'),('TG','Warangal','warangal'),('TG','Karimnagar','karimnagar'),
('TG','Nizamabad','nizamabad'),('TG','Khammam','khammam'),('TG','Mahbubnagar','mahbubnagar'),
('TG','Nalgonda','nalgonda'),('TG','Adilabad','adilabad')
ON CONFLICT(state_code,slug) DO NOTHING;
COMMIT;
