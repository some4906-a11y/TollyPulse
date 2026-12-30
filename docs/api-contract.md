> **Current version:** See [AUTOMATED_WEBSITE.md](AUTOMATED_WEBSITE.md) for v5/schema 6 automation and deployment. Older one-film workflow instructions below are legacy; all-movie mode now defaults on for an enabled authorized feed.

# Backend API contract: /v1

Base URL in local Compose: http://localhost:8000. Interactive OpenAPI docs: /docs.

All public financial reports use `as_of` as an optional timezone-aware ISO-8601 knowledge cutoff (e.g. 2026-12-29T12:30:00+05:30). If omitted, current time is rounded **down** to the 15-second UTC bucket and the exact cutoff is returned. Explicit historical queries bypass the cache. Subsequent rule/revenue changes become visible in the next live bucket, so UI should poll about every 15–30 seconds, not imply instant or verified sales.

## Public endpoints

| Method / path | Parameters and behavior |
| --- | --- |
| GET /health/live | Process health |
| GET /health/ready | Database migrations ready, Redis ok/degraded |
| GET /v1/movies | search, limit, offset, as_of; registered movie catalog |
| GET /v1/movies/{slug} | Canonical movie and versions |
| GET /v1/movies/{slug}/daily | date_from, date_to, language?, state?, as_of?; ordered show-business-date rows |
| GET /v1/movies/{slug}/totals | Same filters; one aggregate row, even if scope empty |
| GET /v1/movies/{slug}/advance | date_from?, date_to?, as_of?, language?, state?; future shows only grouped by business date |
| GET /v1/movies/{slug}/breakdown | Required group_by=city/state/territory/language; date range and optional filters |
| GET /v1/movies/{slug}/shows | Date range, optional filters, limit, offset; per-show facts, raw and adjusted amounts |
| GET /v1/shows/{show_id}/snapshot | as_of?; raw latest eligible snapshot and price-tier seat counts; status included even if cancelled |
| GET /v1/leaderboards/daily | day?, metric=gross/occupancy/booked, limit?, language?, state?, as_of? |
| GET /v1/leaderboards/advance | date_from?, date_to?, metric, limit?, language?, state?, as_of?; only starts_at greater than cutoff |
| GET /v1/dashboard | day?, limit?, as_of?; daily gross, advance gross, occupancy rankings, day totals |
| GET /v1/coverage | tier=1/2?, state?, limit, offset; current registered market, venue and screen coverage |

Daily and other regular movie date windows are limited to 366 inclusive days. Advance windows default to current IST date through six days later (7 inclusive days); maximum 31 days. Leaderboard defaults to gross. List/page limit is max 100. Language/state filter uses internal codes. Money amounts are **string-encoded INR paise**. Divide by 100 for rupees, by 10,000,000 for lakh rupees, and by 1,000,000,000 for crore rupees; use BigInt/decimal arithmetic at display boundaries. IDs in responses are strings to protect JavaScript precision. Admin requests accept integer IDs, or use a server-side integer-safe JSON serializer for very large IDs.

A financial response envelope carries `as_of`, `currency:"INR"`, `money_unit:"paise"`, `coverage:"registered_shows_only"`, scope fields and `data`. A row of a movie aggregate contains:
- `scheduled_shows`, `tracked_shows`, `untracked_shows`, `scheduled_cities`, `tracked_cities`
- `total_seats`, `booked_seats`, `available_seats`, `blocked_seats`, `unknown_seats`, `occupancy_pct`, `sellable_occupancy_pct`
- `gross_paise`, `net_paise`, `raw_gross_paise`, `raw_net_paise`
- `gross_known_shows`, `net_known_shows`, `raw_gross_known_shows`, `raw_net_known_shows`
- counts for source_reported, estimated, walkup_estimated, overridden shows
- oldest/latest observation timestamps (null if none)
- grouping fields like business_date/day_number/is_pre_release_day, movie_id/slug/title or breakdown key/label.

Example GET (use a real registered slug after ingestion):
```text
/v1/movies/my-movie/daily?date_from=2026-12-29&date_to=2027-01-05
/v1/movies/my-movie/breakdown?group_by=territory&date_from=2026-12-29&date_to=2027-01-05
/v1/movies/my-movie/breakdown?group_by=language&date_from=2026-12-29&date_to=2027-01-05
/v1/movies/my-movie/breakdown?group_by=city&state=AP&date_from=2026-12-29&date_to=2027-01-05
/v1/leaderboards/advance?date_from=2026-12-29&date_to=2027-01-04
```

## Admin endpoints

All require `X-Admin-Token: <server-side ADMIN_TOKEN>` (only for the owner in this phase). Actor is determined server-side, not accepted from the body. Every write is append-only. Reusing request_id with the exact same canonical values is idempotent; a different payload returns HTTP 409. Each route has its own request UUID namespace.

### POST /v1/admin/walkup-rules

Illustrative request using an existing single-screen venue:

```json
{
  "request_id": "66d6c6dc-95fb-48e3-a7e0-4c354e4e45a1",
  "venue_id": 123,
  "valid_from": "2026-12-29",
  "valid_to": "2027-01-04",
  "multiplier": "1.250",
  "reason": "Cinema report suggests additional offline walk-up tickets."
}
```

Factor is limited to 1.000–10.000, applies only to started shows and non-actual quoted-price tiers, and never modifies booked seats. To clear, send a new UUID and null multiplier covering the relevant dates. A partially overlapping newer rule takes precedence only inside its own date window.

### POST /v1/admin/show-overrides

Illustrative request for an existing started show:
```json
{
  "request_id": "7b3912d4-a2fb-4aeb-81a2-62c9cfa369dd",
  "show_id": 456,
  "gross_paise": "12500000",
  "net_paise": "11000000",
  "reason": "Reconciled ticket-revenue report from theater operator."
}
```

Here gross is ₹125,000 and net is ₹110,000, merely example amounts, not a stated GST rate. Both must be supplied, net <= gross, or both must be null in a new request to clear. A manual override takes precedence over the model but preserves raw facts. Overrides on future shows rejected.

### Audit history

```text
GET /v1/admin/walkup-rules?venue_id=123&limit=50&offset=0
GET /v1/admin/show-overrides?show_id=456&limit=50&offset=0
```

HTTP 401 invalid/missing token, 404 unknown movie or referenced entity (the adjustment trigger can return 422 for an ineligible venue/show), 409 conflicting idempotency key, 422 invalid parameters or adjustment, 500/503 database failure. PostgreSQL command timeout and bounded date windows guard expensive queries. In production apply external rate limits and per-user auth.

## V2 added owner-only APIs

- POST /v1/admin/import: normalized JSON payload matching examples/authorized-report.example.json.
  Requires the restricted ingestion pool to be configured. Returns inserted_snapshots,
  replayed_snapshots and show_ids. The batch is atomic; conflicting keys return 409.
- POST /v1/admin/show-status: request_id (UUID), show_id (integer), status ("cancelled" or
  "scheduled"), reason. Appends audited status, idempotent per request_id.
- GET /v1/admin/show-status?show_id=123: cancellation/reinstatement history.

The Next.js app proxies public GET requests and explicitly allowlisted admin operations.
Read docs/DEPLOYMENT.md for server-only environment secrets.

## v3 archive / hybrid additions

See HISTORICAL_ARCHIVE.md for endpoints, query filters, and the exact source-attributed financial report format. Published assertions use currency minor units and never enter live show aggregation. Availability-only snapshots have NULL bookings and collection, not numeric zero.

## v4 film and commercial claims
See MOVIE_PROFILES_AND_REALITY_PILOT.md for the latest profile, commercial, worldwide-gross and import APIs.
