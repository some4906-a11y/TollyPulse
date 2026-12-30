"""Private, attributed source reporting. Never place CinemaIP data into public feeds."""
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated
from collections import Counter, defaultdict
import unicodedata
from pydantic import BaseModel, Field, ConfigDict, model_validator

BoundedInt = Annotated[int, Field(strict=True, ge=0, le=9_000_000_000_000_000)]
Percent = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]
Title = Annotated[str, Field(min_length=1, max_length=250)]

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

class Day(Strict):
    business_date: date
    gross_paise: BoundedInt | None = None
    net_paise: BoundedInt | None = None
    shows: BoundedInt | None = None
    theatres: BoundedInt | None = None
    tickets_sold: BoundedInt | None = None
    seats: BoundedInt | None = None
    occupancy_pct: Percent | None = None
    net_coverage_pct: Percent | None = None

    @model_validator(mode="after")
    def check_counts(self):
        if self.tickets_sold is not None and self.seats is not None and self.tickets_sold > self.seats:
            raise ValueError("Ticket count exceeds seat inventory")
        return self

class Candidate(Strict):
    cpid: Annotated[int, Field(strict=True, gt=0, le=9_000_000_000_000_000)]
    title: Title
    release_date: date
    daily: Annotated[list[Day], Field(min_length=1, max_length=30)]

class Batch(Strict):
    run_key: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")]
    source_as_of: date
    window_start: date
    movies: Annotated[list[Candidate], Field(max_length=100)]

    @model_validator(mode="after")
    def check_window(self):
        if not timedelta(0) <= self.source_as_of-self.window_start < timedelta(days=30):
            raise ValueError("Invalid chart window")
        if len({m.cpid for m in self.movies}) != len(self.movies):
            raise ValueError("Duplicate provider film ID")
        for m in self.movies:
            dates = [d.business_date for d in m.daily]
            if len(dates) != len(set(dates)) or any(not self.window_start<=d<=self.source_as_of for d in dates):
                raise ValueError("Duplicate or out of window dates")
        return self

FIELDS = ("gross_paise","net_paise","shows","theatres","tickets_sold","seats","occupancy_pct","net_coverage_pct")

def canonical_title(title):
    return " ".join(unicodedata.normalize("NFKC", title).casefold().split())

def matches(movie, catalog):
    # An independently registered Telugu-origin film must match title and year.
    # A known Indian date, when present, must also agree.
    return [r for r in catalog if canonical_title(r["title"]) == canonical_title(movie.title)
            and (r["release_year"] or (r["india_release_date"].year if r["india_release_date"] else None)) == movie.release_date.year
            and (not r["india_release_date"] or r["india_release_date"] == movie.release_date)]

async def import_reports(pool, batch):
    async with pool.acquire() as conn, conn.transaction():
        # Serialize this source's import only; no external request holds DB locks.
        await conn.execute("SELECT pg_advisory_xact_lock(481209431)")
        previous = await conn.fetchrow("SELECT matched_movies,added_revisions,unlinked_movies FROM cinemaip.import_runs WHERE run_key=$1",batch.run_key)
        if previous:
            return {**dict(previous),"replayed":True}
        latest_as_of=await conn.fetchval("SELECT max(source_as_of) FROM cinemaip.import_runs")
        if latest_as_of and batch.source_as_of<latest_as_of:
            return {"matched_movies":0,"added_revisions":0,"unlinked_movies":len(batch.movies),"stale":True}
        years = sorted({m.release_date.year for m in batch.movies})
        catalog = await conn.fetch("""SELECT id,title,release_year,india_release_date
            FROM boxoffice.movies WHERE original_language_code='te'
            AND (release_year=ANY($1::integer[]) OR extract(year FROM india_release_date)::int=ANY($1::integer[]))""",years)
        links = await conn.fetch("SELECT cpid,movie_id,source_title,source_release_date FROM cinemaip.movie_links")
        known = {l["cpid"]:l for l in links}
        occupied = {l["movie_id"]:l["cpid"] for l in links}
        planned = {}
        for m in batch.movies:
            found = matches(m,catalog)
            if m.cpid in known:
                link = known[m.cpid]
                # Never silently change the identity of a previously linked source ID.
                if canonical_title(link["source_title"]) == canonical_title(m.title) and link["source_release_date"] == m.release_date:
                    planned[m.cpid] = link["movie_id"]
            elif len(found)==1 and found[0]["id"] not in occupied:
                planned[m.cpid] = found[0]["id"]
        collisions = Counter(planned.values())
        matched=added=0
        for m in batch.movies:
            mid=planned.get(m.cpid)
            if mid is None or collisions[mid]>1:
                continue
            if m.cpid not in known:
                await conn.execute("INSERT INTO cinemaip.movie_links(cpid,movie_id,source_title,source_release_date) VALUES($1,$2,$3,$4)",m.cpid,mid,m.title,m.release_date)
            matched+=1
            # Fetch only the most recent source revision of each covered day.
            old=await conn.fetch("""SELECT DISTINCT ON(business_date) business_date, source_as_of,
                gross_paise,net_paise,shows,theatres,tickets_sold,seats,occupancy_pct,net_coverage_pct
                FROM cinemaip.daily_revisions WHERE cpid=$1 AND business_date BETWEEN $2 AND $3
                ORDER BY business_date,revision_id DESC""",m.cpid,batch.window_start,batch.source_as_of)
            last={r["business_date"]:r for r in old}
            for d in m.daily:
                prev=last.get(d.business_date)
                vals=tuple(getattr(d,f) for f in FIELDS)
                # Never replace newer provider dates with a stale source response.
                if prev and (prev["source_as_of"]>batch.source_as_of or all(prev[f]==v for f,v in zip(FIELDS,vals))):
                    continue
                await conn.execute("""INSERT INTO cinemaip.daily_revisions
                    (cpid,business_date,source_as_of,gross_paise,net_paise,shows,theatres,tickets_sold,seats,occupancy_pct,net_coverage_pct)
                    VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)""",m.cpid,d.business_date,batch.source_as_of,*vals)
                added+=1
        result=dict(matched_movies=matched,added_revisions=added,unlinked_movies=len(batch.movies)-matched)
        await conn.execute("""INSERT INTO cinemaip.import_runs(run_key,source_as_of,matched_movies,added_revisions,unlinked_movies)
            VALUES($1,$2,$3,$4,$5)""",batch.run_key,batch.source_as_of,matched,added,len(batch.movies)-matched)
        return result

LATEST = """SELECT DISTINCT ON(r.cpid,r.business_date)
    r.cpid,r.business_date,r.source_as_of,r.observed_at,r.gross_paise,r.net_paise,r.shows,r.theatres,
    r.tickets_sold,r.seats,r.occupancy_pct,r.net_coverage_pct
    FROM cinemaip.daily_revisions r
    JOIN cinemaip.movie_links l USING(cpid) JOIN boxoffice.movies m ON m.id=l.movie_id
    WHERE {where}
    ORDER BY r.cpid,r.business_date,r.revision_id DESC"""

async def board(pool):
    # A small presentation slice, not a bulk export or public JSON endpoint.
    async with pool.acquire() as conn:
        last=await conn.fetchrow("SELECT source_as_of,received_at FROM cinemaip.import_runs ORDER BY received_at DESC LIMIT 1")
        if not last:
            return {"day":None,"updated_at":None,"data":[]}
        day=await conn.fetchval("SELECT max(business_date) FROM cinemaip.daily_revisions WHERE business_date<=$1",last["source_as_of"])
        if not day:
            return {"day":None,"updated_at":last["received_at"],"data":[]}
        data=await conn.fetch("""WITH daily AS ("""+LATEST.format(where="r.business_date=$1")+""")
            SELECT daily.gross_paise,daily.net_paise,daily.tickets_sold,daily.occupancy_pct,daily.shows,
            m.slug,m.title FROM daily JOIN cinemaip.movie_links l USING(cpid)
            JOIN boxoffice.movies m ON m.id=l.movie_id ORDER BY gross_paise DESC NULLS LAST,m.slug LIMIT 15""",day)
        return {"day":day,"source_as_of":last["source_as_of"],"updated_at":last["received_at"],"data":[dict(r) for r in data]}

def aggregate(rows):
    # Unknown never converted to zero; expose incomplete field counts.
    result={"days":len(rows)}
    for f in ("gross_paise","net_paise","shows","tickets_sold"):
        vals=[r[f] for r in rows if r[f] is not None]
        result[f]=sum(vals) if vals else None
        result[f+"_days"]=len(vals)
    paired=[r for r in rows if r["tickets_sold"] is not None and r["seats"] is not None]
    seats=sum(r["seats"] for r in paired)
    result["occupancy_pct"]=round(Decimal(100)*sum(r["tickets_sold"] for r in paired)/seats,2) if seats else None
    result["occupancy_days"]=len(paired)
    return result

async def movie_report(pool,slug):
    async with pool.acquire() as conn:
        link=await conn.fetchrow("""SELECT l.cpid, l.source_release_date,m.india_release_date
            FROM cinemaip.movie_links l JOIN boxoffice.movies m ON m.id=l.movie_id WHERE m.slug=$1""",slug)
        if not link:
            return {"daily":[],"weekly":[],"monthly":[],"total":None}
        # Group in SQL over all retained latest days, but display at most 90 daily
        # and 26 weekly/12 monthly aggregates, avoiding a machine-readable public feed.
        rows=[dict(r) for r in await conn.fetch(LATEST.format(where="m.slug=$1"),slug)]
        if not rows:
            return {"daily":[],"weekly":[],"monthly":[],"total":None}
        release=link["india_release_date"] or link["source_release_date"]
        week,month=defaultdict(list),defaultdict(list)
        for r in rows:
            # Use the confirmed canonical release date when available; otherwise provider date.
            day=(r["business_date"]-release).days+1
            r["day_number"]=day if day>0 else None
            wk=f"Week {(day-1)//7+1}" if day>0 else "Pre-release"
            week[wk].append(r)
            month[r["business_date"].strftime("%Y-%m")].append(r)
        def groups(by,limit):
            return [{"label":k,"from":g[0]["business_date"],"to":g[-1]["business_date"],**aggregate(g)} for k,g in list(by.items())[-limit:][::-1]]
        latest=await conn.fetchrow("SELECT source_as_of,received_at FROM cinemaip.import_runs ORDER BY received_at DESC LIMIT 1")
        return {"daily":rows[-90:][::-1],"weekly":groups(week,26),"monthly":groups(month,12),"total":aggregate(rows),
            "first_day":rows[0]["business_date"],"last_day":rows[-1]["business_date"],"source_as_of":latest["source_as_of"] if latest else None,
            "updated_at":latest["received_at"] if latest else None,"release_date":release,"release_confirmed":link["india_release_date"] is not None}
