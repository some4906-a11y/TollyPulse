> **Current version:** See [AUTOMATED_WEBSITE.md](AUTOMATED_WEBSITE.md) for v5/schema 6 automation and deployment. Older one-film workflow instructions below are legacy; all-movie mode now defaults on for an enabled authorized feed.

# Hybrid tracking and historical archive (v3 / database migration 4)

## What can actually be collected
The live dashboard combines canonical show observations within India. Confirmed paid bookings and
venue revenue may be collected from an authorized platform or cinema POS. A permitted availability
feed may share showtimes, prices and seat availability but not verified paid bookings.
Published financial claims, including historical/worldwide numbers, are displayed independently.

The catalogue importer uses Wikidata's CC0 structured data:
- https://www.wikidata.org/wiki/Wikidata:Copyright
- https://www.wikidata.org/wiki/Property:P364 (original film language)
- https://www.wikidata.org/wiki/Q8097 (Telugu)
- https://www.wikidata.org/wiki/Property:P2142 (box-office takings)

This is an open, community-maintained catalogue. It may omit films, include non-theatrical works,
have wrong metadata, or lack exact dates. It is **not** a complete census of Telugu cinema,
nor a complete historical trade collection database. Verify missing/ambiguous film records
against permitted sources. No actual box-office or catalogue records are preloaded in this ZIP.
The example data are fictional. No use of private ticketing endpoints or unauthorized scraping.

## Step 1 — backfill the movie catalogue

**Online-only option:** in the GitHub repository configure Actions secret WIKIDATA_CONTACT
(your contact email or project URL). Manually run the included Historical Telugu catalogue
workflow. By default it produces a downloadable catalogue artifact for review without database
writes. For a fresh empty movie database, set API_BASE_URL and ADMIN_TOKEN as GitHub secrets
and explicitly select load_fresh_catalogue to populate it. Do not use that option in a database
with manually registered films until the overlapping identities are reconciled.
The financial-report import remains separate.

**Local one-time option:**
After deploying schema 5 and API (see DEPLOYMENT.md), run the Python 3 scripts from the repository
root. No additional pip dependencies are required.

PowerShell:
```powershell
$env:WIKIDATA_CONTACT = "your-contact-email-or-project-url"
python tools/wikidata_catalog.py --output catalog-export
```
Or use a saved Wikidata Query Service SPARQL JSON export:
```powershell
python tools/wikidata_catalog.py --input wikidata-export.json --output catalog-export
```

The first command queries the original Telugu language and film type. Each record uses the stable
Wikidata Q-ID, earliest reported release year if available, and item URL. It does NOT claim that
the earliest reported release date is the exact Indian theatrical release date. Review the batches.
If a film already exists in the live tracker, supply `--skip-qids existing-qids.json` (JSON array of QIDs)
to avoid duplicates; reconcile titles and slugs manually, not by fuzzy matching. For corrections,
a database owner should reconcile the canonical movie metadata before retrying an import.
A film can be catalogued with an unknown year/date; when later using it for live show registration,
the owner must supply a verified India release date and reconcile the title first.

Upload all reviewed catalogue batches:
```powershell
$env:API_BASE_URL = "https://YOUR-API.onrender.com"
$env:ADMIN_TOKEN = "YOUR-SERVER-ADMIN-TOKEN"
python tools/wikidata_catalog.py --output catalog-export --upload
```
Or select a catalogue JSON batch in the admin console. Never commit tokens or generated private data.
Importing the same unchanged batch is idempotent. A changed existing slug requires reconciliation.

The workflow now also exports movie profile metadata (description, cast, director and genre). See MOVIE_PROFILES_AND_REALITY_PILOT.md.

## Step 2 — backfill historical revenue
Obtain licensed/reusable reports or direct consent from producers, distributors, cinemas or
authorized data providers. Wikidata box-office claims can serve as review leads:
```powershell
python tools/wikidata_claims.py --output claims-for-review.csv
```
This exports only existing open structured claims (including original unit and geographic qualifier
hints); it does not guarantee their scope, period, metric or accuracy and **never automatically
publishes them**. Check the underlying source and avoid assuming worldwide scope from a currency.
A provider-reported worldwide figure is not equivalent to a verified audited worldwide total.

Use examples/published-collections.template.csv for reviewed records and a source descriptor
matching the `source` object in examples/published-collections.example.json. Supply actual source
URL per row and a stable source-specific report key. Every row references a registered movie slug.
```powershell
python tools/import_published_csv.py historical-reviewed.csv --source source.json
python tools/import_published_csv.py historical-reviewed.csv --source source.json --upload
```
Alternatively upload the resulting JSON batches in the Admin console (Published collections).
For corrected figures, preserve the old source assertion and use a new source report key with
the correction's own source/date and notes. Conflicting old and new reports remain visible.
Never add competing sources, cumulative reports, parent and child markets, or mixed currencies.

Scopes: worldwide, India, overseas, country (two-letter code, e.g. US), Indian state
(two-letter code), and trade territory. Territory codes:
NIZAM, CEDED, ANDHRA, UTTARANDHRA, EAST_GODAVARI, WEST_GODAVARI, KRISHNA, GUNTUR,
NELLORE, AP_TG, ROI, OVERSEAS. These are source-reported trade labels; historical boundaries
and accounting can differ. Do not infer territories from modern district boundaries or sum the
parent Andhra with its six sub-areas. Gross, net, and distributor share are distinct measurements.
Amounts are integer currency minor units (INR 100 paise = ₹1; USD 100 cents = $1; JPY zero decimals;
KWD/BHD/OMR three decimals). Dates support daily, period, cumulative, lifetime and unspecified.
Source publication date may be unknown. Language may be null (not separately specified).
Country totals are original-currency reports only; no automatic live overseas seat tracking or FX.

## Step 3 — authorized, automated live data
For seat availability snapshots, use examples/availability-only.example.json as the normalized
format. Use observation_kind=availability_only, booked_seats=0 solely as the raw sentinel, and
do not supply actual_gross_paise/actual_net_paise. Report available and genuinely blocked seats;
all remaining inventory stays unknown. API returns booked=null and no computed revenues for
availability-only snapshots. Occupancy only uses inventory for shows whose booked count is known.
If later observations have a different kind, the latest eligible observation determines the display.
A positive manual monetary override remains separately labelled.

Once a cinema or data provider supplies a permitted normalized JSON feed:
1. Add GitHub repository Actions secrets API_BASE_URL, ADMIN_TOKEN, FEED_URL,
   FEED_PERMISSION_REFERENCE (must equal source.authorization_reference), optional FEED_TOKEN.
2. Set repository Actions variable FEED_TYPE to observations or published.
3. Set AUTHORIZED_FEED_ENABLED=true and manually run Authorized box office feed once.
4. The opt-in workflow imports one batch each hour. Scheduled jobs may be delayed, and the feed
   must implement stable keys and fit configured batch limits. Scale with authorized adapters,
   queueing, provider-specific pagination and a durable scheduler as coverage grows.

This integration is intentionally disabled until configuration and permission exist. No live access,
nationwide coverage, historical completeness or website deployment is implied by the code.

## Data display and API
- /movies: searchable catalogue, year filter and pagination.
- /movies/{slug}: separate published data and tracked Indian show reports.
- /reports: global report archive filtered by market, territory, metric, year, period and film.
- GET /v1/reported-collections: accepts movie_slug, scope, scope_code, metric, year,
  period_kind, search, limit, offset, as_of; returns distinct claims, never a sum.
- POST /v1/admin/import-catalog: up to 100 movie records.
- POST /v1/admin/import-published: up to 100 sourced financial claims.
- POST /v1/admin/import: up to 50 confirmed or availability-only observations.
- All writes require admin authentication and the restricted ingestion role.
