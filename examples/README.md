# Authorized report JSON format

The example is completely fictional, has no real cinema or real movie, and is **not** automatically loaded.
Use it only in a disposable test database, or replace every example value with verified authorized observations.

- One source per batch; up to 50 observations, 30 tiers per observation.
- Source authorization_reference is the operator's reference to real permission or authorized reporting. Do not insert secrets or customer details.
- Money fields use integer INR paise, excluding convenience/platform fees. GST basis points must come from the actual applicable source report; null means unknown.
- Inventory is the sum of all tiers. Unknown seats are inferred as the remainder, not booked.
- Reuse the same source/city/venue/screen/movie/show IDs and observation key for retries. A later observation has a new key and its own source timestamp; conflicting retries are rejected.
- Import via the owner-only Admin Console or tools/import_report.py. Source adapters can send this JSON only with authorized access. No third-party feed credentials, automated scraping, or unverified estimates are provided.
