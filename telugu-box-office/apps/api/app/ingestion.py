"""Trusted manual/authorized report ingestion. No scraping, no speculative seat sales."""
from datetime import date
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, AwareDatetime, HttpUrl, field_validator, model_validator
from .models import MAX_BIGINT

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=100)]
State = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
Lang = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}$")]
Count = Annotated[int, Field(strict=True, ge=0, le=100_000)]
PositiveCount = Annotated[int, Field(strict=True, gt=0, le=100_000)]
Amount = Annotated[int, Field(strict=True, ge=0, le=MAX_BIGINT)]

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

def https_url(value: HttpUrl) -> HttpUrl:
    if value.scheme != "https" or value.username is not None or value.password is not None:
        raise ValueError("An HTTPS source URL without credentials is required")
    return value

class Source(StrictModel):
    code: Slug
    name: Name
    kind: Literal["authorized_platform", "cinema_pos", "manual", "distributor", "public_report", "open_catalog"]
    authorization_reference: Name

class Movie(StrictModel):
    slug: Slug
    title: Name
    india_release_date: date
    language_code: Lang
    version_title: Name
    version_release_date: date | None = None
    external_movie_id: Name | None = None

class Market(StrictModel):
    state_code: State
    city_slug: Slug
    city_name: Name
    venue_slug: Slug
    venue_name: Name
    territory_code: Literal["NIZAM", "CEDED", "ANDHRA", "ROI"]
    venue_kind: Literal["single_screen", "multiplex", "other"]
    screen_name: Name
    nominal_capacity: PositiveCount | None = None

class Tier(StrictModel):
    tier_key: Name
    tier_name: Name
    total_seats: PositiveCount
    booked_seats: Count
    available_seats: Count
    blocked_seats: Count = 0
    quoted_price_paise: Amount | None = None
    gst_bps: Annotated[int, Field(strict=True, ge=0, le=10000)] | None = None
    actual_gross_paise: Amount | None = None
    actual_net_paise: Amount | None = None

    @model_validator(mode="after")
    def validate_counts(self):
        if self.booked_seats + self.available_seats + self.blocked_seats > self.total_seats:
            raise ValueError("Booked, available and blocked seats exceed tier inventory")
        if self.actual_net_paise is not None and (self.actual_gross_paise is None or self.actual_net_paise > self.actual_gross_paise):
            raise ValueError("Actual net must have actual gross and cannot exceed it")
        return self

class Observation(StrictModel):
    movie: Movie
    market: Market
    external_show_id: Name
    starts_at: AwareDatetime
    format: Name = "2D"
    show_kind: Literal["regular", "premiere", "benefit", "preview"] = "regular"
    external_snapshot_key: Name
    observed_at: AwareDatetime
    inventory_seats: PositiveCount
    observation_kind: Literal["confirmed_sales","availability_only"] = "confirmed_sales"
    evidence_url: HttpUrl | None = None
    @field_validator("evidence_url")
    @classmethod
    def valid_evidence(cls, value):
        return https_url(value) if value is not None else None

    tiers: Annotated[list[Tier], Field(min_length=1, max_length=30)]

    @model_validator(mode="after")
    def validate_inventory(self):
        if self.observation_kind == "availability_only" and any(
            t.booked_seats or t.actual_gross_paise is not None or t.actual_net_paise is not None for t in self.tiers
        ):
            raise ValueError("Availability-only input must use booked_seats=0 as a storage sentinel and no actual revenue; unavailable seats remain unknown")
        if sum(t.total_seats for t in self.tiers) != self.inventory_seats:
            raise ValueError("Tier inventory must equal snapshot inventory")
        if len({t.tier_key for t in self.tiers}) != len(self.tiers):
            raise ValueError("Tier keys must be distinct")
        return self

class ImportBatch(StrictModel):
    source: Source
    observations: Annotated[list[Observation], Field(min_length=1, max_length=50)]

class Conflict(ValueError):
    pass

# All SQL identifiers come exclusively from code, not the imported JSON.
async def canonical(conn, table: str, keys: tuple[str, ...], fields: dict, match: tuple[str,...] | None = None):
    columns = tuple(fields)
    values = tuple(fields.values())
    placeholders = ",".join("$"+str(i) for i in range(1,len(columns)+1))
    inserted = await conn.fetchrow(
        f"INSERT INTO boxoffice.{table} ({','.join(columns)}) VALUES ({placeholders}) ON CONFLICT ({','.join(keys)}) DO NOTHING RETURNING *",
        *values)
    if inserted is not None:
        return inserted, True
    filter_sql = " AND ".join(f"{k}=$"+str(i) for i,k in enumerate(keys,1))
    row = await conn.fetchrow(f"SELECT * FROM boxoffice.{table} WHERE {filter_sql}", *(fields[k] for k in keys))
    if row is None:
        raise Conflict(f"Concurrent conflict for {table}; retry the batch")
    for col in (match if match is not None else columns):
        if row[col] != fields[col]:
            raise Conflict(f"Conflicting {table}.{col}; existing canonical identity was not modified")
    return row, False

async def import_batch(pool, batch: ImportBatch) -> dict:
    inserted_count = 0
    reused_count = 0
    show_ids = set()
    secondary_skipped = 0
    async with pool.acquire() as conn:
        async with conn.transaction():
            # Each batch is atomic. The deferred inventory constraint checks at commit.
            source, _ = await canonical(conn, "data_sources", ("code",), batch.source.model_dump())
            if not source["active"]:
                raise Conflict("Source is inactive")
            if batch.source.kind in {"public_report","open_catalog"}:
                raise Conflict("Published or catalog sources cannot assert show observations")
            for ob in batch.observations:
                m, g = ob.movie, ob.market
                city, _ = await canonical(conn,"cities",("state_code","slug"),dict(state_code=g.state_code,slug=g.city_slug,name=g.city_name))
                venue, _ = await canonical(conn,"venues",("city_id","slug"),
                    dict(city_id=city["id"],state_code=g.state_code,slug=g.venue_slug,name=g.venue_name,territory_code=g.territory_code,kind=g.venue_kind))
                screen, _ = await canonical(conn,"screens",("venue_id","name"),dict(venue_id=venue["id"],name=g.screen_name,nominal_capacity=g.nominal_capacity),
                    match=("venue_id","name") if g.nominal_capacity is None else None)
                movie, _ = await canonical(conn,"movies",("slug",),dict(slug=m.slug,title=m.title,india_release_date=m.india_release_date),match=("slug","title"))
                if movie["india_release_date"] is None:
                    await conn.execute("UPDATE boxoffice.movies SET india_release_date=$1 WHERE id=$2 AND india_release_date IS NULL",m.india_release_date,movie["id"])
                    current=await conn.fetchval("SELECT india_release_date FROM boxoffice.movies WHERE id=$1",movie["id"])
                    if current!=m.india_release_date:raise Conflict("Concurrent release-date conflict")
                elif movie["india_release_date"]!=m.india_release_date:
                    raise Conflict("Observed release date conflicts with canonical movie")
                if m.external_movie_id:
                    await canonical(conn,"external_movie_ids",("source_id","external_id"),dict(source_id=source["id"],external_id=m.external_movie_id,movie_id=movie["id"]))
                version, _ = await canonical(conn,"movie_versions",("movie_id","language_code"),
                    dict(movie_id=movie["id"],language_code=m.language_code,title=m.version_title,india_release_date=m.version_release_date),
                    match=("movie_id","language_code","title") if m.version_release_date is None else None)
                show, _ = await canonical(conn,"shows",("screen_id","starts_at"),
                    dict(version_id=version["id"],movie_id=movie["id"],language_code=m.language_code,screen_id=screen["id"],venue_id=venue["id"],
                         city_id=city["id"],state_code=g.state_code,territory_code=g.territory_code,primary_source_id=source["id"],starts_at=ob.starts_at,
                         format=ob.format,show_kind=ob.show_kind),match=("version_id","movie_id","language_code","screen_id","venue_id","city_id","state_code","territory_code","starts_at","format","show_kind"))
                await canonical(conn,"external_show_ids",("source_id","external_id"),dict(source_id=source["id"],external_id=ob.external_show_id,show_id=show["id"]))
                show_ids.add(str(show["id"]))
                if show["primary_source_id"] != source["id"]:
                    # Same physical show, same canonical film and version. Its first
                    # authorized source remains authoritative; never add duplicate sales.
                    secondary_skipped+=1
                    continue
                snapshot, inserted = await canonical(conn,"show_snapshots",("show_id","source_id","external_snapshot_key"),
                    dict(show_id=show["id"],source_id=source["id"],external_snapshot_key=ob.external_snapshot_key,observed_at=ob.observed_at,inventory_seats=ob.inventory_seats,observation_kind=ob.observation_kind,evidence_url=str(ob.evidence_url) if ob.evidence_url else None))
                if inserted:
                    for tier in ob.tiers:
                        await canonical(conn,"snapshot_tiers",("snapshot_id","tier_key"),dict(snapshot_id=snapshot["id"],**tier.model_dump()))
                    inserted_count += 1
                else:
                    old = await conn.fetch("SELECT * FROM boxoffice.snapshot_tiers WHERE snapshot_id=$1 ORDER BY tier_key",snapshot["id"])
                    expected = sorted((t.model_dump() for t in ob.tiers), key=lambda t:t["tier_key"])
                    if len(old) != len(expected) or any(any(r[k] != v for k,v in e.items()) for r,e in zip(old,expected)):
                        raise Conflict("Snapshot key already exists with different tier data; use a new observation key for corrections")
                    reused_count += 1
                show_ids.add(str(show["id"]))
    return {"inserted_snapshots":inserted_count,"replayed_snapshots":reused_count,"secondary_source_skipped":secondary_skipped,"show_ids":sorted(show_ids,key=int)}
