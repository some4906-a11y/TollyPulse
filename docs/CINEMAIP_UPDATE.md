# TollyPulse — CinemaIP free chart integration
This incremental patch is for the already-deployed Full Automated release (boxoffice schema 6).
It only adds or replaces the files in this archive. Do not create a second Git repository or
replace the original .git directory. Do not commit keys, passwords or downloaded provider data.

## Deployment
1. On Supabase, paste and run database/setup/06_cinemaip_source.sql as the database owner.
   It creates a separate, non-exposed cinemaip schema and least-privilege role grants.
   This is an optional source-specific migration; the original schema stays version 6.
   It is additive and will not delete existing movies, reports or observations.
2. Extract this archive and copy its root contents (including .github) into your existing
   TollyPulse clone, accepting replacements for the changed files. Commit and push once.
   Render and Vercel should redeploy from main. If not, deploy the latest commit manually.
3. Confirm the Render /health/ready still shows schema_version 6, ingestion_enabled true.
   The new UI has an attributed Reported India box office panel; it is blank until an import succeeds.
4. GitHub Settings → Secrets and variables → Actions: verify CINEMAIP_API_KEY, API_BASE_URL and
   ADMIN_TOKEN as repository secrets. No new Render or Vercel secrets are needed, because
   the importer uses the GitHub key and Vercel already holds the backend admin token.
5. Add repository variable CINEMAIP_ENABLED=true. Actions → CinemaIP daily box office →
   Run workflow (main). Wait for successful job, then refresh the Vercel homepage.
   On each scheduled run the importer performs two API product requests, no automated
   retry loops or pagination. Daily schedule is 22:17 UTC (03:47 IST next calendar day).
6. Verify counts in Supabase SQL Editor:
   SELECT count(*) AS matched_films FROM cinemaip.movie_links;
   SELECT count(*) AS saved_daily_revisions FROM cinemaip.daily_revisions;
   SELECT source_as_of, matched_movies, added_revisions, unlinked_movies
     FROM cinemaip.import_runs ORDER BY received_at DESC LIMIT 5;
   If no matches, verify that the open Telugu catalogue has been imported, and check
   provider availability/coverage. Do not force-match similar names.

## Coverage and restrictions
- India nationwide aggregate (provider coverage), not state/city/territory or seat-level
  data. Only the available top 100 titles in a trailing 30-day chart are considered.
- A single Telugu catalogue search page over the latest 180 release days is intersected
  with chart CPIDs. The filter can include dubbed movies. Existing canonical Telugu-origin
  film identity, unique normalized title plus release year, and confirmed Indian date if
  available must match; ambiguous/unmatched titles are skipped, no guessing or duplicate
  registration. Old re-releases and catalogue gaps can be missed.
- Each film stores only displayed daily metrics, not raw source datasets or descriptions.
  Changes append new revisions; unchanged days don't accumulate duplicate rows. Stale older
  provider dates are rejected. The latest revision per date is used for week/month and
  covered-period totals. Missing fields remain null; sums expose known-day counts. No
  deduced territory splits, advance bookings, or automatic verdicts from these estimates.
- The provider says free tier 500 units/month, 100 requests/day, 10/minute. Unit costs
  can vary by endpoint. Two daily requests normally mean about 60–62 product requests
  monthly, plus any manual tests; that is NOT a guarantee of unit consumption. Monitor
  CinemaIP usage and turn CINEMAIP_ENABLED to false if approaching the quota. The importer
  stops on plan/quota/access rejection without retries. Do not upgrade or bypass limits
  without an explicit decision. GitHub Actions private-repository minutes are limited too.
- Terms https://cinemaip.ai/terms (section 08) permit display to your own users with
  attribution and forbid bulk redistribution or making the data available as your own API.
  Therefore this source is stored separately and is read through admin-token authenticated
  internal routes only, excluded from the public API docs and both browser JSON proxies.
  Server-rendered website panels credit "Data: CinemaIP"; capped presentation: homepage
  15 films, film page 90 daily rows, 26 weeks and 12 months with captured total. Do not add
  bulk download/export features or a public JSON route for these records. Confirm retention
  and specific intended usage with the provider if your licence changes or you scale.
- This is a daily automated approach with provider estimates, not continuous live seat
  tracking. Full historic box office, budgets, distribution rights and verdicts are still
  only as complete as explicitly available sources. Preserve independent source claims.
- The test fixture uses synthetic records, not the provider response. Live requests use
  your secret; they have not been run by the author. Core logic and frontend compilation
  can be tested offline; verify hosted database migration and first workflow import.

## Validation
Seven offline unit tests (including a simulated revision/replay transaction) pass, and the
Next.js production build completes. The selected environment has no PostgreSQL server or
asyncpg/Redis runtime, so the new SQL and complete API startup were not executed here.
Use the hosted migration, readiness and workflow checks above before relying on the results.
