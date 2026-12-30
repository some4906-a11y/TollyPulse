# Telugu Box Office — Automated Telugu movie tracking & permanent worldwide archive

A distinct Telugu cinema analytics website with a Next.js + Tailwind frontend, FastAPI backend,
PostgreSQL historical observation schema, Redis caching, hybrid observations, historical worldwide reports, authorized-report ingestion and owner-only
admin console. No live seat sales or cinema records are preloaded; one reviewed Reality film pilot is included for opt-in import; the market seed is a configurable
starting catalog, not a verified nationwide theatre roster.

## Upload once

Extract this ZIP. Open the extracted folder and upload its **contents** into one new private GitHub
repository such as Telugu-Box-Office. Keep the paths intact; the repository root should contain
apps/, database/, infra/, docs/, render.yaml, compose.yaml and this README. Enable showing hidden files
so .gitignore and .env.example are included. Never commit real credentials. Both future deployments
can use the same repository; Git pushes automatically deploy each service when configured.

## Deploy online (recommended)

Read **docs/DEPLOYMENT.md** in order:
1. Supabase: run database/setup/01_schema.sql and database/setup/02_roles.sql.
2. Upstash: create a TLS Redis database.
3. Render: root apps/api, Python service. Configure environment variables and CA certificate.
4. Vercel: root apps/web, Next.js. Configure server-only env values and a separate owner password.
5. Test /health/ready, /docs and the website; sign into Admin Console and import verified reports.

No need for Node or Docker to keep running on your laptop after deployment. Free services have
quotas and may pause/sleep; always-on nationwide collection and large snapshot volumes will require
suitable capacity. Vercel Hobby is intended for personal/noncommercial use.

## Run locally with Docker Compose

Copy .env.example to .env. Generate independent random secrets for all six password/token entries
(e.g. run `python -c "import secrets; print(secrets.token_hex(32))"` six times). Then:

```bash
docker compose up --build -d
docker compose ps
```

Frontend: http://localhost:3000
API Swagger: http://localhost:8000/docs
API readiness: http://localhost:8000/health/ready

Initial database creation runs migrations 1–6, reference seed, and API/ingest restricted roles.
Compose initializes only a **fresh PostgreSQL volume**; do not delete existing data to upgrade.
If you already installed v4 (schema version 5), run database/setup/05_upgrade_from_v5.sql as owner first. For older schemas apply each preceding incremental upgrade in order. If you applied phase 1, follow the upgrade section of docs/DEPLOYMENT.md.

## Automatic all-movie tracking

See **docs/AUTOMATED_WEBSITE.md**. The latest version enables open catalogue discovery,
configured all-movie authorized feeds, daily/weekly/monthly/lifetime reports, and sourced
final-verdict archival without deleting original records. Configure the open discovery and
authorized feed workflows once. No routine per-movie registration is required when stable
provider identities and normalized feeds are supplied.
The Reality starter is optional and is still included as a dated real-data example.

## Reality 2026 film profiles

See **docs/MOVIE_PROFILES_AND_REALITY_PILOT.md**. The real Reality starter data includes
source-attributed film details, commercial claims and a dated worldwide gross report.
Manually run the Load Reality 2026 pilot GitHub Actions workflow after deployment.
This is not live tracked sales; all four public ticketing listings remain unconnected
until approved feeds are supplied. The scheduled authorized collector now defaults to all movies; pilot restriction is optional.
All archived films support descriptions, synopsis, cast, budget comparison, distributor rights
and independently attributed verdicts. Complete historical financial data is not included.

## Historical films and worldwide box office

See **docs/HISTORICAL_ARCHIVE.md**. Import the open Telugu movie catalogue by running
tools/wikidata_catalog.py, then review and load the JSON batches. Historical collections are
separate source-attributed assertions: worldwide, India, overseas, countries, states and trade
territories, including gross/net/share in the reported currency. A separate reports dashboard
supports year/market/metric/period filters. Import reviewed data from JSON or CSV.
The catalogue source is incomplete; no source supplies complete historic collections.
The configured authorized feed runner and GitHub Actions workflow are opt-in, not active by default.

## Report intake

The provider-facing schema is examples/authorized-report.example.json (fictional, never automatically
loaded). Prepare JSON from an authorized cinema, distributor or ticketing report. Import via
the authenticated website Admin Console or tools/import_report.py. Each batch is atomic, rejects
conflicting duplicate observations, and uses the same canonical show IDs. Unknown seats are not
counted as bookings. Do not use the example as real data. No proprietary feed access is included.

## Implementation

- apps/web: Next.js App Router, Tailwind CSS, responsive dashboard, movie catalog/report charts, daily
  and language/geographic tables, per-show tier snapshots, advance leaderboard, coverage and admin.
- apps/api: FastAPI, asyncpg, Redis cache, read APIs, append-only adjustments and import APIs.
- database/migrations: schema and reproducible date-aware aggregation plus status idempotency.
- database/setup: consolidated SQL Editor-ready schema and role setup for Supabase.
- infra: restricted role scripts and local Compose database initialization.
- examples and tools: normalized JSON format and authorized import CLI.
- docs: data model, API contract, deployment and test results.

The reports intentionally show "—" and empty states until data exists. Movie pages show
observed/estimated/overridden amounts and missing-show coverage, not fabricated market totals.

## Production boundary

This is a runnable v5 foundation, not an independently audited national box office service.
Obtain authorization and verified venue/seat semantics before collecting data. No provider scraping,
credential bypass or fabricated data. Enable the supplied scheduled authorized adapter only after obtaining the source contract. Use appropriate production authentication, rate limits, backups,
monitoring, dependency updates, TLS, retention/partitioning and load testing for a public launch.
