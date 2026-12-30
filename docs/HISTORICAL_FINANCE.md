# TollyPulse — automatic historical financial records

This update uses Wikidata's free Query Service and MediaWiki Action API. Its structured data is CC0 (https://www.wikidata.org/wiki/Wikidata:Copyright).
It does not change CinemaIP's existing API calls, script, daily workflow, database, or attribution. It does not connect to T2BLive, Sacnilk or any paid API.

## Install in this order
1. Open Supabase → SQL Editor → New query. Copy the complete contents of `database/setup/07_wikidata_financials.sql` and Run. The migration is additive and can be re-run. No password edits.
2. Extract the update into the existing TollyPulse repository folder, including the hidden `.github` directory. Replace files when asked. Commit and push with GitHub Desktop. This archive contains only the changed/new files. It must not be used as a fresh standalone repository.
3. Wait for Render and Vercel to finish redeploying from main. Verify the backend `/health/ready` still reports schema version 6.
4. In GitHub → Actions → **Historical Telugu film financial records** → Run workflow → main → Run workflow. It reuses existing `API_BASE_URL`, `ADMIN_TOKEN`, `WIKIDATA_CONTACT` repository secrets and the existing `OPEN_DISCOVERY_ENABLED=true` variable.
5. The workflow will log the number of candidates, referenced claims, matched movies, newly stored snapshots and identity mismatches. A weekly schedule (Sunday 11:11 IST, subject to GitHub scheduling delays) will update the source.

## Verification queries
```sql
WITH latest AS (
 SELECT DISTINCT ON (qid) qid, movie_id, claims
 FROM wikidata_finance.snapshots
 ORDER BY qid, source_revision DESC
)
SELECT COUNT(DISTINCT movie_id) FILTER (WHERE jsonb_array_length(claims)>0) AS films_with_financial_claims,
       COALESCE(SUM(jsonb_array_length(claims)),0) AS claims
FROM latest;
```

```sql
WITH latest AS (
  SELECT DISTINCT ON (qid) qid,movie_id,claims
  FROM wikidata_finance.snapshots
  ORDER BY qid,source_revision DESC
)
SELECT m.title,m.slug,c->>'property' AS property,c->>'market' AS market,
       c->>'currency' AS currency,c->>'amount_minor' AS amount_minor
FROM latest l JOIN boxoffice.movies m ON m.id=l.movie_id
CROSS JOIN LATERAL jsonb_array_elements(l.claims) AS c
ORDER BY m.title LIMIT 30;
```

Open a returned movie on the website. The new Historical financial records panel shows source links and, where appropriate, a same-currency production-cost/box-office comparison.

## Data semantics
- P2130 is capital/production cost, not necessarily promotional spend or the entire film budget. P2142 is accumulated film box office takings; the source may not identify geographic scope, period or tax basis. Such claims remain unspecified, not automatically labelled worldwide gross or net.
- Only nondeprecated claims with an external reference URL or stated-in reference are presented. References are not independently audited. Qualifiers are indicated and visible in the Wikidata source. Unsupported currencies, malformed quantities, and non-exact minor unit values are skipped.
- Source identity uses exact previously registered Wikidata QIDs and catalogue links; no approximate movie-name matching. Complete newer snapshots supersede older snapshots in the movie panel, while old snapshots are retained. The workflow also refreshes previously seen IDs to catch removed claims. Deleted or merged entities require manual reconciliation and their last observed records may remain visible.
- No invented distribution values, territory figures, verdicts, day/week histories, or missing dates. A trade territory is not necessarily the same as a state. No live seat maps from this API. Compare individual cited values; do not sum overlapping reports or infer profitability.
- No new API key and no CinemaIP quota use. Wikimedia service limits and availability still apply. GitHub Actions use hosting allowances; the workflow may be delayed or fail when external services are unavailable.
- First import must be verified against the deployed database. No direct access to the hosted project was used while preparing this patch.
