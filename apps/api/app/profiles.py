"""Film-profile metadata and independent commercial claims, with source provenance."""
from datetime import date
from typing import Annotated,Literal
from pydantic import Field,HttpUrl,field_validator,model_validator,StringConstraints
from .ingestion import StrictModel,Source,Name,Slug,Amount,Conflict,canonical,https_url
from .archive import Currency,Territories

TextLicense=Literal["CC0","CC-BY-SA-4.0","original_summary","authorized"]
ShortText=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=500)]
Synopsis=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=4000)]
class Profile(StrictModel):
    movie_slug: Slug
    profile_key: Name
    source_url: HttpUrl
    text_language: Literal["en","te","hi","ta","kn","ml"]="en"
    text_license: TextLicense
    description: ShortText | None=None
    synopsis: Synopsis | None=None
    cast_names: Annotated[list[Name],Field(max_length=200)]=Field(default_factory=list)
    directors: Annotated[list[Name],Field(max_length=30)]=Field(default_factory=list)
    producers: Annotated[list[Name],Field(max_length=50)]=Field(default_factory=list)
    production_companies: Annotated[list[Name],Field(max_length=50)]=Field(default_factory=list)
    genres: Annotated[list[Name],Field(max_length=30)]=Field(default_factory=list)
    runtime_minutes: Annotated[int,Field(strict=True,ge=1,le=1440)] | None=None

    @field_validator("source_url")
    @classmethod
    def check_url(cls,v):return https_url(v)
    @field_validator("cast_names","directors","producers","production_companies","genres")
    @classmethod
    def no_duplicates(cls,v):
        if len({x.casefold() for x in v})!=len(v):raise ValueError("Duplicate credit names")
        return v
    @model_validator(mode="after")
    def nonempty(self):
        if not any([self.description,self.synopsis,self.cast_names,self.directors,self.producers,self.production_companies,self.genres,self.runtime_minutes]):
            raise ValueError("Profile must contain a sourced detail")
        return self

class ProfileBatch(StrictModel):
    source: Source
    profiles: Annotated[list[Profile],Field(min_length=1,max_length=100)]

CommercialMetric=Literal["production_budget","total_budget","theatrical_rights","break_even_share","verdict"]
CommercialScope=Literal["film","worldwide","india","overseas","country","state","territory"]
RightsType=Literal["sale_price","minimum_guarantee","advance","estimated_value","unspecified"]
Verdict=Literal["disaster","flop","below_average","average","above_average","break_even","semi_hit","hit","super_hit","blockbuster","all_time_blockbuster","pending"]

class Commercial(StrictModel):
    movie_slug: Slug
    report_key: Name
    source_url: HttpUrl
    metric: CommercialMetric
    scope: CommercialScope
    scope_code: Annotated[str,Field(max_length=30)]=""
    currency_code: Currency | None=None
    amount_minor: Amount | None=None
    amount_high_minor: Amount | None=None
    rights_type: RightsType | None=None
    distributor: Name | None=None
    verdict: Verdict | None=None
    is_final: bool=False
    run_ended_on: date | None=None
    published_on: date | None=None
    quality: Literal["producer_reported","distributor_reported","cinema_reported","trade_estimate","published_unverified"]
    notes: Annotated[str,Field(max_length=2000)] | None=None

    @field_validator("source_url")
    @classmethod
    def check_url(cls,v):return https_url(v)

    @model_validator(mode="after")
    def consistent(self):
        if self.scope in {"film","worldwide","india","overseas"} and self.scope_code:raise ValueError("Aggregate scope code must be empty")
        if self.scope in {"country","state"} and (len(self.scope_code)!=2 or not self.scope_code.isascii() or not self.scope_code.isalpha() or not self.scope_code.isupper()):
            raise ValueError("Country or state needs uppercase two-letter code")
        if self.scope=="territory" and self.scope_code not in Territories:raise ValueError("Unknown Telugu trade territory")
        if (self.metric in {"production_budget","total_budget"})!=(self.scope=="film"):raise ValueError("Budget assertions are scoped to the whole film")
        if self.is_final:
            if self.metric!="verdict" or self.verdict in {None,"pending"} or self.scope not in {"worldwide","india"} or self.quality not in {"producer_reported","distributor_reported","trade_estimate"} or not self.run_ended_on or not self.published_on or self.run_ended_on>self.published_on:
                raise ValueError("Final verdict needs an established verdict, whole-market scope, credible source classification, published date and completed theatrical run date")
        elif self.run_ended_on is not None:raise ValueError("Run end date belongs to a final verdict")
        if self.metric=="verdict":
            if self.verdict is None or any(v is not None for v in (self.amount_minor,self.amount_high_minor,self.currency_code)):raise ValueError("Verdict must not assert a monetary amount")
        else:
            if self.verdict is not None or self.currency_code is None or (self.amount_minor is None and not (self.metric=="theatrical_rights" and self.distributor)):
                raise ValueError("Monetary assertion requires currency and amount, except a named distributor with undisclosed deal value")
            if self.amount_high_minor is not None and (self.amount_minor is None or self.amount_high_minor<self.amount_minor):raise ValueError("Invalid amount range")
        if self.metric=="theatrical_rights":
            if self.rights_type is None:raise ValueError("Rights require deal-type or unspecified")
        elif self.rights_type is not None or self.distributor is not None:
            raise ValueError("Rights fields belong only to theatrical-rights assertions")
        return self

class CommercialBatch(StrictModel):
    source: Source
    reports: Annotated[list[Commercial],Field(min_length=1,max_length=100)]

async def import_assertions(pool,batch,table,key,items):
    inserted=0
    async with pool.acquire() as conn,conn.transaction():
        source,_=await canonical(conn,"data_sources",("code",),batch.source.model_dump())
        if not source["active"] or (table=="commercial_reports" and source["kind"]=="open_catalog"):
            raise Conflict("Source is inactive or unsuitable for commercial assertions")
        for item in items:
            movie=await conn.fetchrow("SELECT id,india_release_date FROM boxoffice.movies WHERE slug=$1",item.movie_slug)
            if movie is None:raise Conflict("Unknown movie slug: import the catalogue first")
            movie_id=movie["id"]
            if table=="commercial_reports" and item.is_final and movie["india_release_date"] and item.run_ended_on<movie["india_release_date"]:
                raise Conflict("Final run end precedes the verified theatrical release")
            values=item.model_dump(exclude={"movie_slug"})
            values["source_url"]=str(item.source_url)
            _,new=await canonical(conn,table,("source_id",key),dict(movie_id=movie_id,source_id=source["id"],**values))
            inserted+=int(new)
    return {"inserted":inserted,"replayed":len(items)-inserted}

async def import_profiles(pool,batch):return await import_assertions(pool,batch,"movie_profiles","profile_key",batch.profiles)
async def import_commercial(pool,batch):return await import_assertions(pool,batch,"commercial_reports","report_key",batch.reports)

PROFILE_SQL="""
SELECT DISTINCT ON (p.source_id,p.text_language) p.id,p.description,p.synopsis,p.cast_names,p.directors,p.producers,p.production_companies,p.genres,p.runtime_minutes,p.text_language,p.text_license,p.source_url,d.name AS source_name,p.ingested_at
FROM boxoffice.movie_profiles p JOIN boxoffice.data_sources d ON d.id=p.source_id
WHERE p.movie_id=$1 AND p.ingested_at<=$2 ORDER BY p.source_id,p.text_language,p.ingested_at DESC,p.id DESC
"""
COMMERCIAL_SQL="""
SELECT c.id,c.metric,c.scope,c.scope_code,c.currency_code,c.amount_minor,c.amount_high_minor,c.rights_type,c.distributor,c.verdict,c.is_final,c.run_ended_on,c.published_on,c.quality,c.notes,c.source_url,d.name AS source_name,c.ingested_at
FROM boxoffice.commercial_reports c JOIN boxoffice.data_sources d ON d.id=c.source_id
WHERE c.movie_id=$1 AND c.ingested_at<=$2 AND ($3::text IS NULL OR c.metric=$3)
ORDER BY c.published_on DESC NULLS LAST,c.ingested_at DESC,c.id DESC LIMIT $4 OFFSET $5
"""
GROSS_SQL="""
SELECT r.id,r.amount_minor,r.currency_code,r.period_kind,r.period_start,r.period_end,r.published_on,r.quality,r.source_url,d.name AS source_name
FROM boxoffice.reported_collections r JOIN boxoffice.data_sources d ON d.id=r.source_id
WHERE r.movie_id=$1 AND r.ingested_at<=$2 AND r.scope='worldwide' AND r.metric='gross' AND r.language_code IS NULL
AND r.period_kind IN ('lifetime','cumulative')
ORDER BY r.published_on DESC NULLS LAST,r.ingested_at DESC,r.id DESC LIMIT 100
"""
