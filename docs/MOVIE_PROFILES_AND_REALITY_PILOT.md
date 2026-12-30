> **Current version:** See [AUTOMATED_WEBSITE.md](AUTOMATED_WEBSITE.md) for v5/schema 6 automation and deployment. Older one-film workflow instructions below are legacy; all-movie mode now defaults on for an enabled authorized feed.

# Movie profiles and the Reality pilot — v4 (database schema 5)

## New fields and reports
The movie page displays independently source-attributed profiles: synopsis/description,
cast, director, producer, production company, runtime and genres where known. Multiple
sources may disagree; latest assertion per source and text language is returned, with
evidence and text license. The separate commercial table stores production budget,
production + promotion estimates, territorial theatrical rights (deal type, distributor,
reported amount or range), break-even distributor share targets and reported verdicts.
All amounts preserve original currency in exact minor units. Budget versus worldwide
gross compares explicitly selected claims in the same currency and labels the gross
period; the comparison is NOT profit or audited recovery. A missing verdict stays
"Verdict not established". A theatrical verdict requires an attributable claim: gross
alone, social media ratings and speculative estimates cannot determine profitability.

## Reality pilot: one title, multiple possible sources
The pilot is Reality (Telugu; Indian release 25 December 2026), slug reality-2026.
The real source-attributed starter files in data/reality contain film metadata, cast,
original synopsis, unofficial production/promotion and rights estimates, the Nizam
distributor named in a producer interview, plus a three-day worldwide/India/overseas
box-office report dated 28 December. They are not independent tracked sales.
The source URLs and date/quality of each claim are included. No final verified verdict
was supplied by these sources. Separate rights and revenue reports can overlap and
must not be added. The reported ₹35 Cr budget is an estimate including promotion,
not an officially audited production cost. The ₹28.15 Cr gross is through 27 Dec only.
Do not treat these as current live figures.

Load the starter records once after deploying schema 5 and API 4:
- GitHub Actions → Load Reality 2026 pilot → Run workflow.
- Set repository Actions secrets API_BASE_URL and ADMIN_TOKEN first.
- Or use PowerShell: `python tools/load_reality_pilot.py` after setting those environment variables.
- Or import JSON files 01–06 in order from data/reality via Admin Console, using the correct types.
  01 catalogue, 02/03 profiles, 04/05 commercial, 06 published collections.
  Do NOT import providers.json as an observation batch. Data is not automatically seeded on install.

Booking source discovery performed 29 December 2026:
- BookMyShow movie id ET00526620. Its terms restrict data scraping absent express permission:
  https://in.bookmyshow.com/terms-and-conditions
- District movie id MV235531. Personal/non-commercial access terms restrict redistribution:
  https://www.district.in/policies/terms-of-service/
- TicketNew movie id 235531. Its terms restrict automated access and monitoring/republishing:
  https://ticketnew.com/movies/terms-and-conditions
- Cinépolis India movie id HO00003643; no authorization confirmed:
  https://cinepolisindia.com/movie-details/REALITY-HO00003643?cid=15

See data/reality/providers.json for verified listings. Public pages are not authorized live
feeds. Do not scrape or bypass access controls or use hidden endpoints. No seat counts were
collected from these sites. Request permission/access from the provider or independent cinema
operators. A provided authorized POS feed can be normalized into examples/authorized-report.example.json;
permitted availability data follows examples/availability-only.example.json.

The scheduled runner is restricted to reality-2026 by default. It accepts one configured
authorized endpoint or up to 20 via repository secret AUTHORIZED_FEEDS_JSON. Set repository
variable AUTHORIZED_FEED_ENABLED=true only after obtaining authorization, and set PILOT_MOVIE_SLUG
to reality-2026. A multi-provider JSON secret follows:

```json
[
  {"url":"https://YOUR-PERMITTED-FEED.example/observations","permission_reference":"YOUR-WRITTEN-PERMISSION-REFERENCE","token":"OPTIONAL-FEED-TOKEN","type":"observations"}
]
```

The example values above are intentionally not actual credentials or endpoints.
The API accepts one authoritative source per canonical show; if two providers list the same
physical screen and time, reconcile their identity and choose one primary source instead of
counting both. Conflicting batches are rejected. The runner reports failure without logging
secrets and attempts remaining configured feeds. Provider-specific normalization is still needed
if a feed is not in our normalized schema. The workflow is hourly rather than continuous
and is disabled until explicitly configured.

## Historical backfill
All available original-Telugu film catalogue items can be imported using the existing open-data
workflow; it now also retrieves CC0 English brief descriptions and cast/crew/genre names.
The open catalogue is incomplete and cannot promise every theatrical film. Long story summaries
are not scraped from third-party sites: use an original synopsis or authorized text with attribution.
Missing credits, descriptions, budgets, rights, collections and verdicts remain unknown.

After exporting the catalogue (HISTORICAL_ARCHIVE.md), run:
```powershell
python tools/wikidata_profiles.py --catalog-dir catalog-export --output profile-export
python tools/wikidata_profiles.py --output profile-export --upload
```
Register the catalogue before uploading profiles. The existing Historical Telugu catalogue
workflow exports both metadata types and optionally loads a fresh empty database. An existing
Reality pilot may overlap with Wikidata; review QIDs and reconcile movie slugs first.
The API never automatically merges titles. In a manual import, exclude the QID if already
registered, or map its metadata to the canonical slug. Review credit labels for completeness.
The financial candidate exporter now retrieves P2130 (capital cost/budget) as well as P2142
(box-office takings); it only exports leads, not publication-ready financial assertions.

For budgets, rights, targets and verdicts, supply reviewed factual source reports using:
```powershell
python tools/import_commercial_csv.py reviewed-commercial.csv --source source.json
python tools/import_commercial_csv.py reviewed-commercial.csv --source source.json --upload
```
Use examples/commercial-reports.template.csv. Amounts are exact integer minor units:
1 crore INR = 1,000,000,000 paise. If the source reports a low/high range, enter both.
Do not infer deal type, ownership or undisclosed rights prices. To record a distributor
with an unknown contract value, use rights_type=unspecified and distributor, with null amount.
For verdict, set metric=verdict, scope (e.g. worldwide), verdict (e.g. hit) and no amount or currency.
Use a different report key for corrected or later assertions; these remain visible by source.

## API and upgrade
GET /v1/movies/{slug}/profile returns source-specific profiles.
GET /v1/movies/{slug}/commercial accepts metric, limit, offset, as_of.
GET /v1/movies/{slug}/worldwide-gross-reports returns report candidates for comparison.
POST /v1/admin/import-profiles and POST /v1/admin/import-commercial accept up to 100 rows
with stable keys and atomic writes; validation errors reject the entire batch.
Existing v3/schema 4 deployments: back up, run database/setup/04_upgrade_from_v4.sql
as owner, then deploy API/frontend v4. Fresh installations use consolidated 01_schema.sql
and 02_roles.sql. For schema 3 upgrade through schema 4 first.
