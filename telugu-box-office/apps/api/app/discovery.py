"""Idempotent automatic movie discovery; metadata claims remain append-only."""
from datetime import date
from typing import Annotated
from pydantic import Field,HttpUrl,field_validator,model_validator
from .ingestion import StrictModel,Source,Name,Slug,Conflict,canonical,https_url

class DiscoveryFilm(StrictModel):
    slug: Slug
    title: Name
    external_movie_id: Name
    discovery_key: Name
    source_url: HttpUrl
    release_year: Annotated[int,Field(strict=True,ge=1900,le=2200)] | None=None
    release_hint_date: date | None=None
    india_release_date: date | None=None
    @field_validator("source_url")
    @classmethod
    def check_url(cls,v):return https_url(v)
    @model_validator(mode="after")
    def check_dates(self):
        if self.india_release_date and self.release_year and self.india_release_date.year!=self.release_year:
            raise ValueError("Confirmed India release date and reported year disagree")
        return self
class DiscoveryBatch(StrictModel):
    source: Source
    films: Annotated[list[DiscoveryFilm],Field(min_length=1,max_length=100)]

async def import_discovery(pool,batch:DiscoveryBatch):
    inserted=0;new_claims=0;resolved=[]
    async with pool.acquire() as conn,conn.transaction():
        source,_=await canonical(conn,"data_sources",("code",),batch.source.model_dump())
        if not source["active"]:raise Conflict("Inactive discovery source")
        for film in batch.films:
            if batch.source.kind in {"open_catalog","public_report"} and film.india_release_date:
                raise Conflict("Open or published discovery cannot confirm an India theatrical release date; use the hint field")
            # Stable existing mapping wins; do not guess based on spelling.
            known=await conn.fetchrow("SELECT m.* FROM boxoffice.external_movie_ids x JOIN boxoffice.movies m ON m.id=x.movie_id WHERE x.source_id=$1 AND x.external_id=$2",source["id"],film.external_movie_id)
            if known and known["slug"]!=film.slug:
                raise Conflict("Provider external ID already maps to a different canonical slug")
            if known:movie=known;new=False
            else:
                movie,new=await canonical(conn,"movies",("slug",),dict(slug=film.slug,title=film.title,india_release_date=film.india_release_date,
                    release_year=film.release_year,catalog_source_url=str(film.source_url)),match=("slug",))
                # A stable slug may be shared only if the identity is explicitly consistent.
                if movie["title"].casefold()!=film.title.casefold():
                    raise Conflict("Discovery title differs from the registered canonical title; reconcile source identity")
                await canonical(conn,"external_movie_ids",("source_id","external_id"),dict(source_id=source["id"],external_id=film.external_movie_id,movie_id=movie["id"]))
            if film.india_release_date and movie["india_release_date"] is None:
                await conn.execute("UPDATE boxoffice.movies SET india_release_date=$1 WHERE id=$2 AND india_release_date IS NULL",film.india_release_date,movie["id"])
            elif film.india_release_date and movie["india_release_date"]!=film.india_release_date:
                raise Conflict("Discovery conflicts with the confirmed theatrical release date")
            _,claim_new=await canonical(conn,"movie_discoveries",("source_id","discovery_key"),dict(
                movie_id=movie["id"],source_id=source["id"],discovery_key=film.discovery_key,
                source_url=str(film.source_url),reported_title=film.title,reported_release_year=film.release_year,
                release_hint_date=film.release_hint_date,confirmed_india_release_date=film.india_release_date))
            inserted+=int(new);new_claims+=int(claim_new)
            resolved.append({"slug":movie["slug"],"external_movie_id":film.external_movie_id,"new_movie":new})
    return {"inserted_movies":inserted,"inserted_discoveries":new_claims,"resolved":resolved}
