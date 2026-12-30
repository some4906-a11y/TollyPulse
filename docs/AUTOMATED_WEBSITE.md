# Full automated movie lifecycle (v5, database migration 6)

## What is automatic and what depends on data access
The website is no longer restricted to Reality. It discovers and registers all Telugu-origin movies
returned by the configured sources. Original Telugu and dubbed language versions share the canonical
movie identity. It retains observations, reported figures, metadata and commercial claims permanently
in PostgreSQL. No scheduled deletion is configured. The public website can query archived releases.

The open Wikidata catalogue provides CC0 film metadata with gaps and delays, not verified ticket
sales or a complete inventory of releases. Authorized discovery feeds can provide a verified Indian
theatrical date, bookings, and other metadata. A verified date received later may fill a year-only
catalogue record before its first show. Public open catalogue dates are stored as hints, not verified
India release dates. For every provider, use its permitted data contract and stable canonical movie,
venue and screen identifiers. This repository does not possess provider permission or credentials.
It cannot promise all historical films/financial quantities or real-time nationwide sales.

There is no manual per-movie selection on the normal configured ingestion path. Genuine identity
conflicts or corrections do require source reconciliation: the system never merges unrelated titles
by guessing. Missing amounts and final verdicts stay unknown. All live observation integrations use
authorized normalized HTTPS endpoints; no private endpoints or automated login bypasses.

## Deploy the full project
- Fresh DB: run database/setup/01_schema.sql and 02_roles.sql; replace the two role passwords.
- Existing prior Reality pilot (database schema 5): back up, run database/setup/05_upgrade_from_v5.sql
  once as DB owner, deploy current API and web. For previous schemas apply each missing incremental
  upgrade in order. Never re-run fresh initialization on existing production data.
- Deploy FastAPI on Render and Next.js on Vercel with the previous environment settings.
- Check backend /health/ready: schema_version 6, ingestion_enabled true.

## Enable scheduled discovery once
GitHub repository → Settings → Secrets and variables → Actions:
1. Secrets API_BASE_URL (HTTPS Render API base), ADMIN_TOKEN (same backend token),
   WIKIDATA_CONTACT (contact email or project URL for identified data requests).
2. Variable OPEN_DISCOVERY_ENABLED=true.
3. Open Actions → Automatic Telugu movie discovery and profiles → Run workflow
   (full_backfill true to import the entire available open catalogue initially).
4. Daily scheduled jobs import recent and forthcoming film records and available CC0 profiles.
   Weekly Sunday job attempts a full open-catalogue backfill. Existing stable discovery keys
   are safely replayed. Short descriptions, cast, genres and filmmaker credits are included where
   the open dataset has them. Full original synopses and historic budget/rights/collection data
   require permitted sources; these are not made up. A metadata/source change creates a new
   discovery assertion. Title collisions are never automatically merged.

Open query service has rate limits, incomplete records and possible timeouts; jobs are retriable and
GitHub schedules can be delayed, paused, limited or disabled for inactive repos. A full large export
may need smaller dated partitions; keep source identity mappings consistent. Optional variable
WIKIDATA_SLUG_MAP_JSON is an object such as {"Q12345":"existing-canonical-slug"} for explicit
verified mappings to an existing movie, if needed. Do not assume sample QIDs represent real films.
If multiple providers use the same verified Wikidata Q-ID, normalize to wikidata-q<id> or the
verified established slug. The Reality pilot remains available at reality-2026. Avoid duplicate
canonical records if it appears in the open catalogue under a different slug.

## Enable all-movie live and commercial feeds once
Keep TRACKING_MODE unset or set to all. PILOT_MOVIE_SLUG is ignored in all mode.
Set AUTHORIZED_FEED_ENABLED=true only after arranging data access. Either configure one normalized
endpoint with previous FEED_URL, FEED_PERMISSION_REFERENCE, FEED_TYPE and optional FEED_TOKEN, or
configure the repository secret AUTHORIZED_FEEDS_JSON with an array of permitted feeds (max 20).

Feed types, matching JSON body formats:
- discovery: source + films (examples/discovery.example.json)
- profiles: source + profiles (v4 profile importer)
- observations: source + observations (examples/authorized-report.example.json)
- published: source + reports (examples/published-collections.example.json)
- commercial: source + reports (budget, distribution, final verdict; examples/final-verdict.example.json)

The scheduled worker sorts discovery first, then profiles, observations, published and commercial.
Every 15 minutes it fetches each permitted feed and submits bounded batches. Return either a direct
batch, or an envelope {"batch": <normalized batch>, "next_url": <next permitted URL or null>}.
Pagination is same-origin, bounded by max_pages (default 25, configurable up to 200), with a
repeated-URL guard, TLS, no redirects, and no secrets in logs. Sources must provide stable
external IDs and snapshot/report keys. Use incremental windows or a resumable feed contract for
large catalogues. Failed batches must be retried or corrected; a single failed source is reported
and the other configured sources are still attempted. Upstream normalized feeds must be supplied
by a provider or authorized adapter; simply pasting a consumer booking website URL does not work.

Canonical duplicate shows with identical film version, venue/screen and time keep the first
authoritative source. A matching secondary provider external show ID is recorded but secondary
sales snapshots are skipped, counted in import result—not double-counted. Incompatible screen,
version, title or territory identity is rejected. For precise overlap management, use verified
canonical cinema/screen mappings and deliberate primary-source ordering in the feed list.

## Lifecycle and archive
Movie page and list expose:
- announced: catalogue future-date hint but no verified India date;
- upcoming: confirmed India release date in the future;
- tracking: registered non-cancelled show within seven days or in future, after release date;
- awaiting_verdict: previously tracked shows are older, no completed run with a sourced final verdict;
- archived: a final attributed verdict and run-ended date are available, and there is no registered
  non-cancelled show after that run-ended date;
- catalogued: registered film not yet associated with an active tracked run or final verdict.

A commercial feed supplies final verdict assertions automatically (metric verdict, is_final=true,
scope India or worldwide, non-pending supported verdict, run_ended_on and published_on, source URL,
quality producer_reported/distributor_reported/trade_estimate). The run-ended date must not be
later than publication or earlier than the confirmed Indian release. A final claim is a sourced
classification, not a guaranteed audited verdict. No arbitrary number of days or gross/budget
ratio is used to invent a hit/flop verdict. If no final source supplies it, it stays pending.
When a later show arrives after archival, the film becomes active again without deleting any old
observations. The archive state is derived from retained data at the knowledge cutoff.

## Reports
- /movies: search by title, release year and tracking status.
- /movies/{slug}: profiles, budget-versus-worldwide-gross, reported business and rights, final
  verdict, separate worldwide/territory reports, tracked lifetime totals, day/week/month
  period table, cumulative gross/net, occupancy, city/state/language/territory and snapshot detail.
- Tracked release weeks: Day 1–7, Day 8–14, etc. Unknown release date uses Monday calendar weeks.
  Preview shows grouped separately. Date range is inclusive; charts expose observed coverage.
- Lifetime tracked totals use all registered show days up to the current IST business day.
  They are not complete India/overseas totals. The user can choose language/state as filters.
- Published daily source timeline: rolls up daily claims independently per source, geography,
  language, metric and currency; latest dated revision per same source and day is selected.
  Day/calendar-week/month reports expose reported day count and never invent missing days.
  Original lifetime/period/cumulative source claims remain available in the reports section,
  never added into the separately tracked totals. No exchange rates are assumed.
- Homepage shows live daily/advance/occupancy leaderboards plus current/upcoming/archived films.

New API routes: POST /v1/admin/discover; GET /v1/movies?tracking_status=...;
GET /v1/movies/{slug}/periods?group_by=day|week|month&date_from=...&date_to=...;
GET /v1/movies/{slug}/lifetime; GET /v1/movies/{slug}/reported-periods?group_by=day|week|month.
The existing profile, collection, commercial, show, coverage and admin routes remain.
Commercial imports may carry is_final and run_ended_on. All private import routes require owner
authentication and the restricted ingestion DB role.

## Before production scale
GitHub Actions schedules are best-effort, not guaranteed every 15 minutes. Render/Vercel free-tier
timeouts, managed database capacity, data retention, provider rate limits and privacy/license terms
may limit scale. Large national workloads need licensed feeds, persistent workers, queues, indexes
and monitoring, backups and appropriate storage/compute capacity. Configure backups separately;
the system does not automatically preserve a deleted database/hosting account. This is a verified
runnable foundation with genuine ingestion/aggregation logic, not a deployed national live service.

Open catalogue discovery safely splits a rejected 409/422 batch to isolate problematic identities.
The workflow saves the quarantined identity list as an artifact while continuing to load other
valid movie records. This is an exception review, not manual per-film registration.
