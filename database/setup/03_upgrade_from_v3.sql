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
GRANT SELECT ON boxoffice.reported_collections TO boxoffice_api,boxoffice_ingest;
GRANT INSERT (observation_kind,evidence_url) ON boxoffice.show_snapshots TO boxoffice_ingest;
GRANT INSERT (release_year,catalog_source_url) ON boxoffice.movies TO boxoffice_ingest;
GRANT INSERT (movie_id,source_id,report_key,source_url,scope,scope_code,language_code,metric,currency_code,amount_minor,period_kind,period_start,period_end,published_on,quality,notes) ON boxoffice.reported_collections TO boxoffice_ingest;
GRANT USAGE ON SEQUENCE boxoffice.reported_collections_id_seq TO boxoffice_ingest;
REVOKE ALL ON FUNCTION boxoffice.reported_collection_guard() FROM PUBLIC;
COMMIT;
