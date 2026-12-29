"""All SQL is parameterized; only fixed internal grouping/order strings are interpolated."""
from enum import Enum


class Breakdown(str, Enum):
    language = "language"
    state = "state"
    territory = "territory"
    city = "city"


class Metric(str, Enum):
    gross = "gross"
    occupancy = "occupancy"
    booked = "booked"


FACTS = """
SELECT * FROM boxoffice.show_facts($1::date,$2::date,$3::timestamptz,$4::bigint,$5::boolean)
WHERE ($6::text IS NULL OR language_code=$6)
  AND ($7::text IS NULL OR state_code=$7)
"""
# All raw/adjusted money totals exclude shows whose complete corresponding figure
# is missing. Counts expose this partial-coverage nature; NULL = no known figures.
AGG = """
count(*) AS scheduled_shows,
count(snapshot_id) AS tracked_shows,
count(*)-count(snapshot_id) AS untracked_shows,
count(DISTINCT city_id) AS scheduled_cities,
count(DISTINCT city_id) FILTER (WHERE snapshot_id IS NOT NULL) AS tracked_cities,
sum(total_seats) AS total_seats,
sum(booked_seats) AS booked_seats,
count(booked_seats) AS booking_observed_shows,
count(*) FILTER (WHERE snapshot_id IS NOT NULL AND booked_seats IS NULL) AS availability_only_shows,
sum(total_seats) FILTER (WHERE booked_seats IS NOT NULL) AS occupancy_inventory_seats,
sum(available_seats) AS available_seats,
sum(blocked_seats) AS blocked_seats,
sum(unknown_seats) AS unknown_seats,
round(100*sum(booked_seats)::numeric / NULLIF(sum(total_seats) FILTER (WHERE booked_seats IS NOT NULL),0),2) AS occupancy_pct,
round(100*sum(booked_seats)::numeric / NULLIF(sum(total_seats-blocked_seats) FILTER (WHERE booked_seats IS NOT NULL),0),2) AS sellable_occupancy_pct,
sum(raw_gross_paise) AS raw_gross_paise,
sum(raw_net_paise) AS raw_net_paise,
sum(gross_paise) AS gross_paise,
sum(net_paise) AS net_paise,
count(raw_gross_paise) AS raw_gross_known_shows,
count(raw_net_paise) AS raw_net_known_shows,
count(gross_paise) AS gross_known_shows,
count(net_paise) AS net_known_shows,
count(*) FILTER (WHERE gross_method='source_reported') AS gross_source_reported_shows,
count(*) FILTER (WHERE net_method='source_reported') AS net_source_reported_shows,
count(*) FILTER (WHERE gross_method IN ('price_estimate','walkup_estimate')) AS gross_estimated_shows,
count(*) FILTER (WHERE net_method IN ('tax_estimate','walkup_estimate')) AS net_estimated_shows,
count(*) FILTER (WHERE override_applied) AS overridden_shows,
count(*) FILTER (WHERE walkup_applied) AS walkup_estimated_shows,
min(observed_at) AS oldest_observation_at,
max(observed_at) AS latest_observation_at
"""
GROUPS = {
    Breakdown.language: ("f.language_code", "l.name", "JOIN boxoffice.languages l ON l.code=f.language_code"),
    Breakdown.state: ("f.state_code", "st.name", "JOIN boxoffice.states st ON st.code=f.state_code"),
    Breakdown.territory: ("f.territory_code", "t.name", "JOIN boxoffice.territories t ON t.code=f.territory_code"),
    Breakdown.city: ("f.city_id", "f.city_name || ', ' || f.state_code", ""),
}
SORTS = {
    Metric.gross: "gross_paise DESC NULLS LAST",
    Metric.occupancy: "occupancy_pct DESC NULLS LAST",
    Metric.booked: "booked_seats DESC NULLS LAST",
}


def daily_sql() -> str:
    return f"""
    WITH f AS ({FACTS})
    SELECT business_date,day_number,(day_number<=0) AS is_pre_release_day,{AGG}
    FROM f GROUP BY business_date,day_number ORDER BY business_date
    """


def totals_sql() -> str:
    return f"WITH f AS ({FACTS}) SELECT {AGG} FROM f"


def breakdown_sql(group: Breakdown) -> str:
    key, label, join = GROUPS[group]
    return f"""
    WITH f AS ({FACTS})
    SELECT {key}::text AS key,{label} AS label,{AGG}
    FROM f {join} GROUP BY {key},{label}
    ORDER BY gross_paise DESC NULLS LAST,key
    """


def leaderboard_sql(metric: Metric) -> str:
    return f"""
    WITH f AS ({FACTS})
    SELECT movie_id,movie_slug,movie_title,{AGG}
    FROM f GROUP BY movie_id,movie_slug,movie_title
    ORDER BY {SORTS[metric]},movie_id LIMIT $8::integer
    """


SHOWS_SQL = f"""
WITH f AS ({FACTS})
SELECT f.* FROM f ORDER BY starts_at,show_id LIMIT $8::integer OFFSET $9::integer
"""
MOVIES_SQL = """
SELECT m.id,m.slug,m.title,m.original_language_code,m.india_release_date,
 COALESCE(m.release_year,extract(year FROM m.india_release_date)::integer) AS release_year,m.catalog_source_url,
 l.*
FROM boxoffice.movies m CROSS JOIN LATERAL boxoffice.movie_lifecycle(m.id,$1) l
WHERE m.created_at <= $1 AND ($2::text IS NULL OR m.title ILIKE '%' || $2 || '%' OR m.slug ILIKE '%' || $2 || '%')
AND ($5::integer IS NULL OR COALESCE(m.release_year,extract(year FROM m.india_release_date)::integer)=$5)
AND ($6::text IS NULL OR l.tracking_status=$6)
ORDER BY COALESCE(m.release_year,extract(year FROM m.india_release_date)::integer) DESC NULLS LAST,
 COALESCE(m.india_release_date,l.release_hint_date) DESC NULLS LAST,m.id DESC LIMIT $3 OFFSET $4
"""
MOVIE_SQL = """
SELECT m.id,m.slug,m.title,m.original_language_code,m.india_release_date,COALESCE(m.release_year,extract(year FROM m.india_release_date)::integer) AS release_year,m.catalog_source_url,l.*,
       COALESCE((SELECT jsonb_agg(jsonb_build_object(
          'language_code',v.language_code,'title',v.title,'india_release_date',v.india_release_date)
          ORDER BY v.language_code)
          FROM boxoffice.movie_versions v WHERE v.movie_id=m.id),'[]'::jsonb) AS versions
FROM boxoffice.movies m CROSS JOIN LATERAL boxoffice.movie_lifecycle(m.id,$2) l
WHERE m.slug=$1 AND m.created_at<=$2
"""
COVERAGE_SQL = """
SELECT c.id,c.name,c.slug,c.state_code,s.name AS state_name,c.coverage_tier,c.tracking_enabled,
       count(DISTINCT v.id) FILTER (WHERE v.active) AS active_venues,
       count(DISTINCT v.id) FILTER (WHERE v.active AND v.kind='single_screen') AS active_single_screen_venues,
       count(sc.id) FILTER (WHERE v.active) AS registered_screens
FROM boxoffice.cities c JOIN boxoffice.states s ON s.code=c.state_code
LEFT JOIN boxoffice.venues v ON v.city_id=c.id
LEFT JOIN boxoffice.screens sc ON sc.venue_id=v.id
WHERE ($1::smallint IS NULL OR c.coverage_tier=$1) AND ($2::text IS NULL OR c.state_code=$2)
GROUP BY c.id,s.name ORDER BY c.coverage_tier,c.state_code,c.name,c.id
LIMIT $3 OFFSET $4
"""

SNAPSHOT_SQL = """
SELECT s.id AS show_id,s.movie_id,s.language_code,s.starts_at,s.business_date,s.show_kind,s.format,
       COALESCE(st.status,'scheduled') AS status,
       ss.id AS snapshot_id,ss.observed_at,ss.ingested_at,ss.inventory_seats,ss.observation_kind,ss.evidence_url
FROM boxoffice.shows s
LEFT JOIN LATERAL (
  SELECT e.status FROM boxoffice.show_status_events e
  WHERE e.show_id=s.id AND e.recorded_at<=$2 ORDER BY e.recorded_at DESC,e.id DESC LIMIT 1
) st ON true
LEFT JOIN LATERAL (
  SELECT sn.* FROM boxoffice.show_snapshots sn
  WHERE sn.show_id=s.id AND sn.observed_at<=$2 AND sn.ingested_at<=$2
  ORDER BY sn.observed_at DESC,sn.id DESC LIMIT 1
) ss ON true
WHERE s.id=$1 AND s.created_at<=$2
"""
TIERS_SQL = """
SELECT tier_key,tier_name,total_seats,CASE WHEN ss.observation_kind='availability_only' THEN NULL ELSE booked_seats END AS booked_seats,available_seats,blocked_seats,
       unknown_seats,quoted_price_paise,gst_bps,actual_gross_paise,actual_net_paise
FROM boxoffice.snapshot_tiers t JOIN boxoffice.show_snapshots ss ON ss.id=t.snapshot_id WHERE snapshot_id=$1 ORDER BY tier_key
"""

class PeriodGroup(str,Enum):
    day="day"
    week="week"
    month="month"

def periods_sql(group:PeriodGroup)->str:
    # Release weeks are Day 1–7, Day 8–14, etc. Unknown release dates
    # use calendar Monday weeks. Previews are reported as a separate group.
    if group==PeriodGroup.day:
        start="business_date"
        number="day_number"
    elif group==PeriodGroup.week:
        start="""CASE WHEN day_number IS NULL THEN date_trunc('week',business_date)::date
          WHEN day_number<=0 THEN business_date-day_number
          ELSE business_date-((day_number-1)%7) END"""
        number="CASE WHEN day_number IS NULL THEN NULL WHEN day_number<=0 THEN 0 ELSE ((day_number-1)/7)+1 END"
    else:
        start="date_trunc('month',business_date)::date"
        number="NULL::integer"
    # Period date boundaries are actual observed show-business dates, not claims
    # of complete market coverage. Cumulative values only span the requested range.
    return f"""
    WITH f AS ({FACTS}), grouped AS (
      SELECT {start} AS period_key,{number} AS period_number,
             min(business_date) AS period_start,max(business_date) AS period_end,
             count(DISTINCT business_date) AS observed_days,{AGG}
      FROM f GROUP BY {start},{number}
    )
    SELECT grouped.*,
      sum(gross_paise) OVER (ORDER BY period_key,period_number NULLS LAST) AS cumulative_gross_paise,
      sum(net_paise) OVER (ORDER BY period_key,period_number NULLS LAST) AS cumulative_net_paise
    FROM grouped ORDER BY period_key,period_number NULLS LAST
    """

# Published daily reports form a second independent timeline. A revision for the
# same source/market/language/metric/currency/business date supersedes prior
# assertions for this derived view only. Source assertions are never deleted.
def reported_periods_sql(group:PeriodGroup)->str:
    start={PeriodGroup.day:"period_start",PeriodGroup.week:"date_trunc('week',period_start)::date",PeriodGroup.month:"date_trunc('month',period_start)::date"}[group]
    return f"""
    WITH latest AS (
      SELECT DISTINCT ON (r.source_id,r.scope,r.scope_code,r.language_code,r.metric,r.currency_code,r.period_start)
        r.source_id,r.scope,r.scope_code,r.language_code,r.metric,r.currency_code,r.period_start,r.amount_minor,r.quality,r.published_on,r.source_url,r.ingested_at
      FROM boxoffice.reported_collections r
      WHERE r.movie_id=$1 AND r.ingested_at<=$2 AND r.period_kind='daily'
        AND ($3::date IS NULL OR r.period_start >= $3) AND ($4::date IS NULL OR r.period_start <= $4)
      ORDER BY r.source_id,r.scope,r.scope_code,r.language_code,r.metric,r.currency_code,r.period_start,
               r.published_on DESC NULLS LAST,r.ingested_at DESC,r.id DESC
    )
    SELECT d.name AS source_name,latest.source_id,scope,scope_code,language_code,metric,currency_code,
      {start} AS bucket_start,min(period_start) AS first_day,max(period_start) AS last_day,
      count(*) AS reported_days,sum(amount_minor) AS amount_minor,
      array_agg(DISTINCT quality ORDER BY quality) AS qualities,
      (array_agg(source_url ORDER BY period_start DESC,ingested_at DESC))[1] AS latest_source_url
    FROM latest JOIN boxoffice.data_sources d ON d.id=latest.source_id
    GROUP BY d.name,latest.source_id,scope,scope_code,language_code,metric,currency_code,{start}
    ORDER BY bucket_start DESC,d.name,latest.source_id,scope,scope_code,language_code,metric,currency_code LIMIT $5 OFFSET $6
    """
