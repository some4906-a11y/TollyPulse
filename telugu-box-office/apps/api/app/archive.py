"""Historical catalog and source-attributed box office assertions; never infer totals."""
from datetime import date
from typing import Annotated, Literal
from pydantic import Field, HttpUrl, field_validator, model_validator
from .ingestion import StrictModel, Source, Name, Slug, Lang, Amount, Conflict, canonical, https_url

class CatalogMovie(StrictModel):
    slug: Slug
    title: Name
    india_release_date: date | None = None
    release_year: Annotated[int, Field(ge=1900, le=2200, strict=True)] | None = None
    catalog_source_url: HttpUrl
    @field_validator("catalog_source_url")
    @classmethod
    def check_url(cls, v): return https_url(v)
    @model_validator(mode="after")
    def date_year(self):
        if self.india_release_date and self.release_year and self.india_release_date.year != self.release_year:
            raise ValueError("India release date and release year disagree")
        return self

class CatalogBatch(StrictModel):
    movies: Annotated[list[CatalogMovie], Field(min_length=1,max_length=100)]

Scope = Literal["worldwide","india","overseas","country","state","territory"]
Metric = Literal["gross","net","distributor_share"]
Period = Literal["daily","period","cumulative","lifetime","unspecified"]
Territories = {"NIZAM","CEDED","ANDHRA","UTTARANDHRA","EAST_GODAVARI","WEST_GODAVARI","KRISHNA","GUNTUR","NELLORE","AP_TG","ROI","OVERSEAS"}
Currency = Literal["INR","USD","EUR","GBP","AUD","CAD","NZD","AED","SGD","MYR","SAR","QAR","JPY","KWD","BHD","OMR"]

class PublishedReport(StrictModel):
    movie_slug: Slug
    report_key: Name
    source_url: HttpUrl
    scope: Scope
    scope_code: Annotated[str,Field(max_length=30)] = ""
    language_code: Lang | None = None
    metric: Metric
    currency_code: Currency
    amount_minor: Amount
    period_kind: Period
    period_start: date | None = None
    period_end: date | None = None
    published_on: date | None = None
    quality: Literal["producer_reported","distributor_reported","cinema_reported","trade_estimate","published_unverified"]
    notes: Annotated[str,Field(max_length=2000)] | None = None

    @field_validator("source_url")
    @classmethod
    def check_url(cls,v): return https_url(v)

    @model_validator(mode="after")
    def validate_scope_period(self):
        a,b=self.period_start,self.period_end
        if self.scope in {"worldwide","india","overseas"} and self.scope_code:
            raise ValueError("Aggregate scope must have an empty scope_code")
        if self.scope in {"country","state"} and (len(self.scope_code)!=2 or not self.scope_code.isascii() or not self.scope_code.isalpha() or not self.scope_code.isupper()):
            raise ValueError("Country or Indian state requires a two-letter uppercase code")
        if self.scope=="territory" and self.scope_code not in Territories:
            raise ValueError("Unknown Telugu trade territory")
        if a and (not b or a>b):
            raise ValueError("Invalid collection period")
        if self.period_kind=="daily" and (not a or a!=b):
            raise ValueError("Daily report requires the same start and end date")
        if self.period_kind=="period" and (not a or not b):
            raise ValueError("Period report requires both dates")
        if self.period_kind=="cumulative" and not b:
            raise ValueError("Cumulative report requires an end date")
        if self.period_kind in {"lifetime","unspecified"} and (a or b):
            raise ValueError("Lifetime or unspecified period must not specify dates")
        if self.published_on and b and b>self.published_on:
            raise ValueError("Collection period extends beyond publication date")
        return self

class PublishedBatch(StrictModel):
    source: Source
    reports: Annotated[list[PublishedReport],Field(min_length=1,max_length=100)]

async def import_catalog(pool,batch:CatalogBatch):
    inserted=0
    async with pool.acquire() as conn, conn.transaction():
        for movie in batch.movies:
            fields=movie.model_dump()
            fields["catalog_source_url"]=str(movie.catalog_source_url)
            _,new=await canonical(conn,"movies",("slug",),fields)
            inserted+=int(new)
    return {"inserted_movies":inserted,"replayed_movies":len(batch.movies)-inserted}

async def import_published(pool,batch:PublishedBatch):
    inserted=0
    async with pool.acquire() as conn, conn.transaction():
        source,_=await canonical(conn,"data_sources",("code",),batch.source.model_dump())
        if not source["active"] or source["kind"]=="open_catalog":
            raise Conflict("Source not active or not intended for financial reports")
        for report in batch.reports:
            movie_id=await conn.fetchval("SELECT id FROM boxoffice.movies WHERE slug=$1",report.movie_slug)
            if movie_id is None:
                raise Conflict("Unknown movie slug: register it in the movie catalogue first")
            data=report.model_dump(exclude={"movie_slug"})
            data["source_url"]=str(report.source_url)
            _,new=await canonical(conn,"reported_collections",("source_id","report_key"),dict(movie_id=movie_id,source_id=source["id"],**data))
            inserted+=int(new)
    return {"inserted_reports":inserted,"replayed_reports":len(batch.reports)-inserted}

REPORTS_SQL = """
SELECT r.id,m.slug AS movie_slug,m.title AS movie_title,
       COALESCE(m.release_year,extract(year FROM m.india_release_date)::integer) AS release_year,
       r.scope,r.scope_code,r.language_code,r.metric,r.currency_code,r.amount_minor,
       r.period_kind,r.period_start,r.period_end,r.published_on,r.quality,r.source_url,
       d.name AS source_name,r.notes,r.ingested_at
FROM boxoffice.reported_collections r JOIN boxoffice.movies m ON m.id=r.movie_id
JOIN boxoffice.data_sources d ON d.id=r.source_id
WHERE r.ingested_at<=$1 AND ($2::text IS NULL OR m.slug=$2)
 AND ($3::text IS NULL OR r.scope=$3)
 AND ($4::text IS NULL OR r.scope_code=$4)
 AND ($5::text IS NULL OR r.metric=$5)
 AND ($6::integer IS NULL OR COALESCE(m.release_year,extract(year FROM m.india_release_date)::integer)=$6)
 AND ($7::text IS NULL OR r.period_kind=$7)
 AND ($8::text IS NULL OR m.title ILIKE '%' || $8 || '%')
ORDER BY r.published_on DESC NULLS LAST,r.ingested_at DESC,r.id DESC LIMIT $9 OFFSET $10
"""
