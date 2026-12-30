# One repository, full online deployment

Create one **private** GitHub repository and upload the root contents of this project. Do not create
separate repos for front and back. Never upload real passwords, tokens, session secrets or filled
environment files. Keep hidden .gitignore and .env.example files. The project uses two service roots.

## Step 1 — Supabase database

Create a project (select a region close to your intended users; keep its owner password private).
Open SQL Editor → New Query.

1. Run **database/setup/01_schema.sql** in the fresh project. It has all six migrations and the
   reference seeds; no psql commands. A correct fresh project has version 6 in boxoffice.schema_migrations.
2. In a separate query, paste **database/setup/02_roles.sql**. Replace its two REPLACE_WITH values with
   different 32+ character random hexadecimal passwords generated locally. Run once. Never commit this
   filled query. The API role can read data and append adjustment/status events; the ingest role can
   insert validated data but cannot mutate historical observations.
3. In Supabase's Connect screen, select the **Session pooler** and copy its actual host. Use port 5432,
   database postgres, username boxoffice_api.PROJECT_REF for public/API operations, and
   boxoffice_ingest.PROJECT_REF for imports. Use each separate restricted role's password.
4. Download the database's trusted CA certificate from Supabase SSL configuration/Database Settings.
   Use verified TLS. Do not expose the boxoffice schema through the Supabase Data API.

If phase 1 schema was already deployed, do not rerun the fresh setup. Back up your database, run
database/migrations/003_ingestion.sql without its first psql meta-command, then apply
infra/upgrade-v3-grants.sql without its first psql meta-command. Create the ingest role and grants
from infra/ingest-role.sql, replacing its psql password expression with a private generated password
and removing the meta-command. Do not recreate an already existing role. Coordinate a maintenance
window with the API upgrade, and apply 03_upgrade_from_v3.sql before applying 04_upgrade_from_v4.sql and 05_upgrade_from_v5.sql and deploying v5.

## Step 2 — Upstash Redis

Create a Redis database and copy its TLS connection string (rediss://, not the HTTP REST API URL).
Keep the URL secret. Redis is an optional cache, not the database of record.

## Step 3 — Render API

New → Web Service → Connect the private GitHub repository.

- Root Directory: apps/api
- Runtime: Python
- Build Command: pip install -r requirements.txt
- Start Command: uvicorn app.main:create_app --factory --host 0.0.0.0 --port $PORT
- Health check: /health/ready
- Instance: Free for a trial (may sleep and has usage limits). You may also use render.yaml Blueprint.

Set these values in Render Environment (examples are placeholders):

| Key | Value |
|---|---|
| PYTHON_VERSION | 3.12.10 |
| DB_HOST | Actual Supabase Session pooler host, without protocol |
| DB_PORT | 5432 |
| DB_NAME | postgres |
| DB_USER | boxoffice_api.PROJECT_REF |
| DB_PASSWORD | Restricted API role password |
| INGEST_DB_USER | boxoffice_ingest.PROJECT_REF |
| INGEST_DB_PASSWORD | Restricted ingest role password |
| DB_POOL_MAX | 4 |
| PGSSLMODE | verify-full |
| PGSSLROOTCERT | /etc/secrets/supabase-ca.crt |
| REDIS_URL | Upstash TLS connection URL |
| ADMIN_TOKEN | Independently generated 32+ character secret |
| ADMIN_ACTOR | owner |

Upload the Supabase CA certificate as Render Secret File: supabase-ca.crt. Use the exact host
from the Session pooler and trusted certificate; don't disable TLS certificate verification.
Confirm Render's /health/ready returns status ready, schema_version 6 and ingestion_enabled true.
Visit /docs and /v1/coverage?tier=2. New installations have no real movies or collections yet.

## Step 4 — Vercel frontend

Import the same repo in Vercel, choose framework Next.js, Root Directory **apps/web**. Leave standard
Next.js install/build/output commands. Add these environment variables server-side:

| Key | Value |
|---|---|
| API_BASE_URL | Render HTTPS service URL, no /v1 suffix |
| ADMIN_TOKEN | Exactly the same secret as Render |
| ADMIN_ACCESS_PASSWORD | Separate strong owner login password, minimum 16 chars; recommend 32+ |
| ADMIN_SESSION_SECRET | Separate random secret, minimum 32 chars |
| PUBLIC_SITE_URL | Optional final canonical HTTPS frontend URL; use only when known and exact |

Do not prefix any credentials with NEXT_PUBLIC_. The public reports travel through a whitelisted
server proxy. The admin password is used only to create a signed, HttpOnly, 2-hour session cookie.
If PUBLIC_SITE_URL is configured, sign in from the exact canonical origin. Protect public production
login with rate limits and inventory/monitoring. Deploy, open the dashboard and confirm the coverage
catalog loads. A cold Render instance may briefly return a retry message. Then sign in at /admin.

## Step 5 — Authorized data import

Use authorized reports (never assume a seat marked unavailable is sold). Normalize to the JSON
shape in examples/authorized-report.example.json; do not load the fictional example into production.
Select the file in Admin Console → Import authorized report. The importer creates canonical source,
city, venue, screen, movie, version, show, external mapping, snapshot and tier rows atomically.
A repeat of identical observation keys is acknowledged; conflicting data is rejected. New source
observations must have new observation keys; raw history remains immutable.

You may use tools/import_report.py for trusted automated integrations by setting API_BASE_URL and
ADMIN_TOKEN in its environment. The website does **not** magically access private ticketing APIs.
To turn this into always-on tracking, integrate an authorized feed on a scheduled worker and provide
credentials via its hosting secrets. API data and cache quotas, snapshot retention and source rights
must be reviewed before nationwide deployment.

## Troubleshooting

- empty dashboard / no movie: expected until a verified report is imported.
- version mismatch: run missing migrations only, following upgrade instructions.
- ingestion_enabled false: configure both INGEST_DB_USER and INGEST_DB_PASSWORD.
- import HTTP 409: an existing canonical identity or observation key conflicts; inspect the report,
  do not generate a random new show ID to force duplicate counting.
- invalid/unknown net: GST basis or actual net is absent; null is intentional.
- 503 API start: check Render logs, credentials, project status, CA certificate and host.
- 401 admin: use the separate Vercel owner login password; check server-side ADMIN_TOKEN matches.
- Supabase free projects and Render free API can pause/sleep and have usage limits. Obtain current
  provider plan details before scaling. Keep the database of record backed up; free storage is limited.

## v3 hybrid / archive upgrade (schema version 4)

For an existing v2/schema-3 database, back up first. Run database/setup/03_upgrade_from_v3.sql once as the database owner (both restricted roles must already exist). Do not re-run initial schema or role scripts on initialized databases. If the database is at schema version 1 or 2, first apply the earlier migration/role steps, then upgrade to 4. Then perform the v4 upgrade below before deploying the current API and frontend. For clean deployments, the consolidated initial schema and roles already include migrations 4 and 5. See HISTORICAL_ARCHIVE.md for the historical catalogue, reviewed financial reports and optional scheduled feed.

## v4 movie profiles / Reality pilot upgrade (schema 5)

Existing schema 4: back up and run database/setup/04_upgrade_from_v4.sql once as owner. If at schema 3, first apply 03_upgrade_from_v3.sql. Fresh install includes all migrations and grants. Deploy the new frontend and API together. See MOVIE_PROFILES_AND_REALITY_PILOT.md for loading the sourced pilot and historical profile data.

## v5 automatic all-movie lifecycle (schema 6)
Existing schema 5: back up and run database/setup/05_upgrade_from_v5.sql once as owner. Fresh installations use the consolidated initial schema. Deploy current API/frontend together. Follow AUTOMATED_WEBSITE.md for one-time workflow configuration and all-film feeds.
