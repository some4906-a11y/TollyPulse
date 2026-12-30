# Verification — v5 all-film discovery, timelines and permanent archive
- PostgreSQL 16.2 fresh migrations 1–6 and restricted-role setup succeeded; existing SQL aggregation/integrity assertions passed.
- Upgrade from schema 5 to schema 6 retained an existing synthetic movie.
- 19 automated backend tests passed, including multiple-film discovery/replay, filling a year-only film's confirmed date on first authorized observation, same canonical show secondary-source skip, week/day/month and lifetime totals, source-specific historical revisions, final-verdict validation, archive and later-run reopening.
- Next.js production build and lint/type checking passed after final UI edits.
- HTTPS feed runner tested with mocked same-origin pagination, all-movie mode, pilot guard and cross-origin rejection. Discovery conflict isolation tested using mocked 409 response. Open data exporter verified with a synthetic offline SPARQL-shaped fixture.
- Local full-stack HTTP test loaded the sourced Reality starter data, automatic discovery of a synthetic upcoming film, archive status filter and published weekly rollup via the frontend proxy.
- Chromium desktop/mobile smoke test passed for upcoming-movie list filter, lifetime and collection timeline, historical weekly/monthly records and no page-level horizontal overflow.
- Actual remote Wikidata queries, authorized ticketing/financial providers, scheduled workflows, Vercel/Render/Supabase deployment and production load have not been executed here. The pilot's sourced published claims are not live seat observations. Source coverage and all historical financial completeness are not guaranteed.
