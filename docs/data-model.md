# PostgreSQL data model and collection logic

## Tables

| Table | Purpose / keys |
| --- | --- |
| states | Indian state/UT code and name |
| territories | NIZAM, CEDED, ANDHRA, ROI |
| languages | te, hi, ta, kn, ml, en; additional language codes can be added |
| cities | state + canonical slug; tier generated from state; enabled flag |
| venues | canonical city, state, territory; single_screen/multiplex/other |
| screens | auditorium identity and optional nominal capacity |
| movies | Telugu-origin film, unique slug and canonical India release date |
| movie_versions | one version per movie and language; optional edition release date |
| data_sources | named authorized data origin with authorization reference |
| shows | canonical screen + start time; film, version, geography, primary reporting source |
| external_show_ids | provider namespace + provider show ID to canonical show ID |
| show_status_events | append-only cancellation/reinstatement history |
| show_snapshots | one observation header, observed and server ingest times, total tier inventory |
| snapshot_tiers | quoted ticket price/tax, seat counts, and optional reported gross/net by class |
| walkup_rules | auditable, date-effective, single-screen venue factor or reset |
| show_overrides | auditable final monetary override per show or reset |
| schema_migrations | installed schema versions |

Relationships:

```text
states 1──N cities 1──N venues 1──N screens 1──N shows
territories 1──N venues
movies 1──N movie_versions N──1 languages
movie_versions 1──N shows
data_sources 1──N shows (one primary)
shows 1──N external_show_ids
data_sources 1──N external_show_ids
shows 1──N show_snapshots 1──N snapshot_tiers
shows 1──N show_status_events
shows 1──N show_overrides
venues 1──N walkup_rules
```

Physical catalog keys are cross-checked with composite foreign keys: a show cannot point at a screen in a different venue, or at a language/movie not matching its movie version. Same screen/time cannot be listed twice. Inventory nominal_capacity is advisory; snapshot inventory may differ because of seat closures or layout. Validate actual venue capacity during ingestion.

## Raw snapshots and ingest contract

- For each canonical show, choose one authoritative provider for this version. Register external IDs from other providers without aggregating their observations. A source change requires a future, explicitly audited migration; this version intentionally locks show identity and source.
- A snapshot is a **complete cumulative observation** for one show, not an incremental sale event. Insert header and all price-tier rows in one DB transaction; deferred validation enforces sum(tier totals) equals header inventory.
- Idempotency: unique (show_id,source_id,external_snapshot_key). A retry with the same provider key should acknowledge the existing observation after verifying payload equality; never overwrite. Ingestion must quarantine conflicting keys and malformed or partial seat maps. Later observations, refunds and corrections receive a new key and timestamp.
- booked = confirmed sold/unrefunded seats. available = known available. blocked = known non-sale/house-held seats. unknown = remainder (including ambiguous unavailable). Do not count platform "unavailable" as booked without verified semantics.
- observed_at is source timestamp; ingested_at is server clock. Both must be at or before the report knowledge cutoff. Delayed-arrival records therefore do not change what the system knew before ingest. Among eligible observations use maximum observed_at, then maximum snapshot ID. Never sum snapshots. Ingestion must avoid post-show reset maps and prefer genuine final cinema reported snapshots when available.
- Shows are immutable; a reschedule is a cancelled old show plus new show. Status events are recorded when known and most recent event wins. Hard delete/update of fact records is blocked. Catalog descriptive labels and release dates are current metadata; they are not a fully bitemporal catalog in this version.
- Historical event times and show creation must be written by a trusted ingestion process. Schema grants the public/admin API role no catalog or snapshot writes. V2 implements a separate restricted ingestion writer role and authorized JSON import endpoint. Real provider adapters require authorized feed access.

## Money math

For each tier, let B = confirmed booked seats, P = current tax-inclusive ticket face price in INR paise (not platform fees), and R = applicable GST rate expressed in basis points. Source-reported amounts, if present, must be cumulative after refunds and ticket-fee-only, with net excluding GST.

```text
raw_gross = source_actual_gross if supplied
            otherwise B × P (if P known, or 0 if B=0)

raw_net = source_actual_net if supplied
          otherwise round(raw_gross × 10000 / (10000 + R))
          if R is known, or 0 when raw_gross=0

occupancy_pct = 100 × sum(B) / sum(inventory seats)
sellable_occupancy_pct = 100 × sum(B) / sum(inventory seats - blocked seats)
```

Tax arithmetic assumes the quoted/reported ticket gross is tax-inclusive and one effective rate applies to the tier. If actual sales span different tax categories, require source-reported net or separate homogeneous tiers; do not guess. This is an analytical formula, not legal tax advice. Source-reported raw is not independently audited. Estimated raw is not actual sale amount because historic paid prices, coupons, complimentary tickets and refunds may differ. Net is net box-office receipts excluding GST, not distributor share or profit.

Sum tier results into one show. If any tier's complete gross/net is unknown, that show-level figure is NULL (gross and net handled independently); never silently substitute zero. The API totals sum **known complete show amounts only** and publish known-show counts. If all are unknown, the total is NULL. An untracked show appears in scheduled counts but contributes no money or seats. An empty group is not reported as a zero-sales day. A zero known figure remains zero. Seat occupancy uses weighted aggregate counts, not an average of per-show percentages. Unknown seats/absent shows make it incomplete (known booked occupancy, not whole-market truth).

## Offline adjustment and override

For a started single-screen show, find latest rule recorded by as_of whose valid_from..valid_to covers its business date. If factor M is non-null, use it only on non-source-reported price-based tiers:

```text
projected_booked = min(total_seats - blocked_seats, round(booked_seats × M))
adjusted_gross = projected_booked × current_price
adjusted_net = adjusted_gross × 10000 / (10000 + GST_bps), rounded
```

The factor is restricted to 1.000–10.000. It cannot invent bookings from zero, cannot adjust actual reported revenue, and cannot apply to future shows. It is a rough walk-up model only; it does not mutate booked or occupancy. Rule reset is a newer null multiplier for the same date range. A show-level manual gross+net override has final precedence, even if no snapshot exists; it does not change seat figures. Write both amounts or both null to clear. Audit records retain reason, authenticated actor, request UUID and recording time.

The API supplies raw and adjusted totals, counts of source-reported/estimated/overridden/unknown figures, and oldest/latest observation timestamps. Always present these with monetary totals.

## Daily, language and geographic attribution

Business date = starts_at converted to Asia/Kolkata then cast to date, calendar day begins at midnight. A 00:30 benefit show counts on the calendar day it starts. Day number = business_date - movie.india_release_date + 1. Non-positive values are pre-release calendar dates; show_kind separately labels premieres and benefits. All versions use canonical film day numbering even when dubbed release occurs later.

Daily collection is money for performances on each show business date, as known at cutoff, **not the date customers purchased their tickets**. Daily scope includes future shows on the requested day if already listed/booked. Advance booking is a separate as-of view: only shows starting strictly after cutoff within the requested inclusive date window. It uses raw latest snapshot money, without walk-up forecasts or overrides. It is not an incremental booking velocity or retained pre-release historical total. Use historical cutoff and exact date window for historical advance reports. Do not add advance totals onto the same daily totals.

Movie rollups aggregate canonical shows once. Language, city, territory and state breakdowns each independently group the same facts. Each dimension can reconcile to the unfiltered total when using identical dates, filters and as-of. Never sum multiple dimensions together.

## Scaling

The current SQL function bounds scope by indexed show dates and movie ID, then performs latest-row indexed lookups for each show, joins the selected tier facts, and rolls up. Redis buckets live reads by exact normalized parameters and cutoff. Incremental rollup workers and partitions are the next performance layer once real ingest rates and query plans are measured. Production numbers depend on source latency, accuracy and inventory coverage.
