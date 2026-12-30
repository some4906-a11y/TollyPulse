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
GRANT SELECT ON boxoffice.movie_profiles,boxoffice.commercial_reports TO boxoffice_api,boxoffice_ingest;
GRANT INSERT (movie_id,source_id,profile_key,source_url,text_language,text_license,description,synopsis,cast_names,directors,producers,production_companies,genres,runtime_minutes) ON boxoffice.movie_profiles TO boxoffice_ingest;
GRANT INSERT (movie_id,source_id,report_key,source_url,metric,scope,scope_code,currency_code,amount_minor,amount_high_minor,rights_type,distributor,verdict,published_on,quality,notes) ON boxoffice.commercial_reports TO boxoffice_ingest;
GRANT USAGE ON SEQUENCE boxoffice.movie_profiles_id_seq,boxoffice.commercial_reports_id_seq TO boxoffice_ingest;
COMMIT;
