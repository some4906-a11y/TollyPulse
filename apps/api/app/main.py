from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
import hmac
import json
import logging
from typing import Annotated, Literal

import asyncpg
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from redis.exceptions import RedisError

from .config import Settings
from . import cinemaip, historical_finance
from .models import MAX_BIGINT, OverrideRequest, WalkupRequest, ShowStatusRequest
from . import queries as q
from .ingestion import ImportBatch, Conflict, import_batch
from .discovery import DiscoveryBatch,import_discovery
from .profiles import ProfileBatch,CommercialBatch,CommercialMetric,import_profiles,import_commercial,PROFILE_SQL,COMMERCIAL_SQL,GROSS_SQL
from .archive import CatalogBatch, PublishedBatch, Scope, Metric as ArchiveMetric, Period, import_catalog, import_published, REPORTS_SQL
from .service import cached, envelope, fact_params, ist_date, json_safe, knowledge_cutoff, validate_window

logger = logging.getLogger(__name__)
AsOf = Annotated[datetime | None, Query(description="Knowledge cutoff, timezone required")] 
Language = Annotated[str | None, Query(pattern=r"^[a-z]{2,3}$")]
State = Annotated[str | None, Query(pattern=r"^[A-Z]{2}$")]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100000)]


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.pool = await asyncpg.create_pool(
            host=cfg.db_host, port=cfg.db_port, database=cfg.db_name,
            user=cfg.db_user, password=cfg.db_password, min_size=1, max_size=cfg.pool_max,
            command_timeout=20, timeout=10,
            server_settings={"application_name": "boxoffice-api", "timezone": "UTC",
                             "statement_timeout": "15000", "lock_timeout": "5000"},
        )
        app.state.cache = Redis.from_url(cfg.redis_url, decode_responses=True,
                                         socket_connect_timeout=0.5, socket_timeout=0.8,
                                         max_connections=cfg.pool_max * 2)
        app.state.ingest_pool = None
        try:
            if cfg.ingest_db_user:
                app.state.ingest_pool = await asyncpg.create_pool(host=cfg.db_host, port=cfg.db_port, database=cfg.db_name,
                    user=cfg.ingest_db_user, password=cfg.ingest_db_password, min_size=1, max_size=2, command_timeout=30, timeout=10,
                    server_settings={"application_name":"boxoffice-ingest", "timezone":"UTC","statement_timeout":"25000","lock_timeout":"5000"})
            version = await app.state.pool.fetchval("SELECT max(version) FROM boxoffice.schema_migrations")
            if version != 6:
                raise RuntimeError("Database migrations do not match API")
            yield
        finally:
            if app.state.ingest_pool is not None:
                await app.state.ingest_pool.close()
            await app.state.cache.aclose()
            await app.state.pool.close()

    app = FastAPI(title="Telugu Box Office API", version="5.0.0", lifespan=lifespan)
    if cfg.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(cfg.cors_origins),
                           allow_methods=["GET", "POST"], allow_headers=["Content-Type", "X-Admin-Token"])

    def cutoff(as_of: AsOf = None):
        return knowledge_cutoff(as_of, cfg.live_bucket_seconds)

    async def get_movie(request: Request, slug: str, at: datetime) -> dict:
        # Fetch only registered and visible movie; language versions are catalog metadata.
        row = await request.app.state.pool.fetchrow(q.MOVIE_SQL, slug, at)
        if row is None:
            raise HTTPException(404, "Movie not found")
        result = dict(row)
        result["versions"] = json.loads(result["versions"])
        return result

    async def rows(request: Request, sql: str, *params) -> list[dict]:
        return [dict(row) for row in await request.app.state.pool.fetch(sql, *params)]

    async def run_cached(request: Request, namespace: str, params: dict, ctx: tuple, load):
        at, live = ctx
        return await cached(request.app.state.cache, namespace=namespace, params=params, cutoff=at,
                            live=live, ttl=cfg.live_bucket_seconds, load=load)

    async def require_admin(x_admin_token: Annotated[str | None, Header()] = None) -> str:
        if x_admin_token is None or not hmac.compare_digest(x_admin_token.encode(), cfg.admin_token.encode()):
            raise HTTPException(401, "Invalid admin credentials")
        return cfg.admin_actor

    @app.exception_handler(asyncpg.PostgresError)
    async def database_error(_request: Request, exc: asyncpg.PostgresError):
        logger.error("Database operation failed, SQLSTATE=%s", exc.sqlstate)
        return JSONResponse(status_code=503 if exc.sqlstate in {"57014","55P03","53300"} else 500,
                            content={"detail": "Database operation failed"})

    @app.get("/health/live")
    async def live():
        return {"status": "ok"}

    @app.get("/health/ready")
    async def ready(request: Request):
        try:
            version = await request.app.state.pool.fetchval("SELECT max(version) FROM boxoffice.schema_migrations")
            if version != 6:
                return JSONResponse(status_code=503, content={"status": "not_ready"})
        except Exception:
            return JSONResponse(status_code=503, content={"status": "not_ready"})
        try:
            await request.app.state.cache.ping()
            cache_state = "ok"
        except RedisError:
            cache_state = "degraded"
        return {"status": "ready", "cache": cache_state, "schema_version": version, "ingestion_enabled": request.app.state.ingest_pool is not None}

    @app.get("/v1/movies")
    async def movies(request: Request, ctx=Depends(cutoff), search: Annotated[str | None, Query(max_length=100)] = None,
                     limit: Limit = 50, offset: Offset = 0, year: Annotated[int | None, Query(ge=1900,le=2200)] = None,
                     tracking_status: Literal["tracking","upcoming","announced","awaiting_verdict","archived","catalogued"] | None=None):
        at, _ = ctx
        async def load():
            items = await rows(request,q.MOVIES_SQL,at,search,limit,offset,year,tracking_status)
            return envelope(at,items,limit=limit,offset=offset)
        return await run_cached(request,"movies",dict(search=search,limit=limit,offset=offset,year=year,tracking_status=tracking_status),ctx,load)

    @app.get("/v1/reported-collections")
    async def reported(request: Request, ctx=Depends(cutoff), movie_slug: Annotated[str | None,Query(max_length=100)]=None,
                       scope: Scope | None=None, scope_code: Annotated[str | None,Query(max_length=30)]=None,
                       metric: ArchiveMetric | None=None, year: Annotated[int | None,Query(ge=1900,le=2200)]=None,
                       period_kind: Period | None=None, search: Annotated[str | None,Query(max_length=100)]=None,
                       limit: Limit=50, offset: Offset=0):
        at,_=ctx
        async def load():
            data=await rows(request,REPORTS_SQL,at,movie_slug,scope,scope_code,metric,year,period_kind,search,limit,offset)
            return envelope(at,data,limit=limit,offset=offset,aggregation="individual_source_assertions_not_additive",currency="per_record",money_unit="currency_minor_units",coverage="source_reports_only")
        return await run_cached(request,"reported-collections",dict(movie_slug=movie_slug,scope=scope,scope_code=scope_code,
            metric=metric,year=year,period_kind=period_kind,search=search,limit=limit,offset=offset),ctx,load)

    @app.get("/v1/movies/{slug}")
    async def movie(request: Request, slug: str, ctx=Depends(cutoff)):
        at, _ = ctx
        async def load():
            return envelope(at,await get_movie(request,slug,at))
        return await run_cached(request,"movie",dict(slug=slug),ctx,load)

    @app.get("/v1/movies/{slug}/historical-finance")
    async def movie_historical_finance(request: Request, slug: str, ctx=Depends(cutoff)):
        at,_=ctx
        async def load():
            m=await get_movie(request,slug,at)
            data=await historical_finance.movie_claims(request.app.state.pool,m["id"],at)
            return envelope(at,data,coverage="wikidata_referenced_claims_not_verified_totals")
        return await run_cached(request,"historical-finance",dict(slug=slug),ctx,load)

    @app.get("/v1/movies/{slug}/profile")
    async def movie_profile(request: Request,slug: str,ctx=Depends(cutoff)):
        at,_=ctx
        async def load():
            m=await get_movie(request,slug,at)
            return envelope(at,await rows(request,PROFILE_SQL,m["id"],at),coverage="source_profile_assertions")
        return await run_cached(request,"movie-profile",dict(slug=slug),ctx,load)

    @app.get("/v1/movies/{slug}/commercial")
    async def movie_commercial(request: Request,slug: str,metric: CommercialMetric | None=None,
                               limit: Limit=50,offset: Offset=0,ctx=Depends(cutoff)):
        at,_=ctx
        async def load():
            m=await get_movie(request,slug,at)
            return envelope(at,await rows(request,COMMERCIAL_SQL,m["id"],at,metric,limit,offset),limit=limit,offset=offset,currency="per_record",money_unit="currency_minor_units",coverage="source_assertions_only")
        return await run_cached(request,"movie-commercial",dict(slug=slug,metric=metric,limit=limit,offset=offset),ctx,load)

    @app.get("/v1/movies/{slug}/worldwide-gross-reports")
    async def worldwide_gross_reports(request: Request,slug: str,ctx=Depends(cutoff)):
        at,_=ctx
        async def load():
            m=await get_movie(request,slug,at)
            return envelope(at,await rows(request,GROSS_SQL,m["id"],at),currency="per_record",money_unit="currency_minor_units",coverage="source_assertions_only")
        return await run_cached(request,"worldwide-gross-reports",dict(slug=slug),ctx,load)

    async def movie_report(request: Request, slug: str, date_from: date, date_to: date,
                           language: str | None, state: str | None, ctx, sql: str,
                           namespace: str, extra_params: tuple = (), advance_only: bool = False, **extra):
        validate_window(date_from,date_to,31 if advance_only else 366)
        at, _ = ctx
        async def load():
            m = await get_movie(request,slug,at)
            params = fact_params(date_from,date_to,at,m["id"],advance_only,language,state)
            data = await rows(request,sql,*params,*extra_params)
            return envelope(at,data,movie_slug=slug,date_from=date_from,date_to=date_to,
                            language=language,state=state,advance_only=advance_only,**extra)
        return await run_cached(request,namespace,
              dict(slug=slug,date_from=date_from,date_to=date_to,language=language,state=state,advance_only=advance_only,**extra),ctx,load)

    @app.get("/v1/movies/{slug}/daily")
    async def daily(request: Request, slug: str, date_from: date, date_to: date,
                    language: Language = None, state: State = None, ctx=Depends(cutoff)):
        return await movie_report(request,slug,date_from,date_to,language,state,ctx,q.daily_sql(),"daily")

    @app.get("/v1/movies/{slug}/periods")
    async def periods(request: Request,slug: str,date_from: date,date_to: date,
                      group_by: q.PeriodGroup=q.PeriodGroup.week,language: Language=None,state: State=None,ctx=Depends(cutoff)):
        return await movie_report(request,slug,date_from,date_to,language,state,ctx,q.periods_sql(group_by),"periods",group_by=group_by.value)

    @app.get("/v1/movies/{slug}/lifetime")
    async def lifetime(request: Request,slug: str,language: Language=None,state: State=None,ctx=Depends(cutoff)):
        at,_=ctx
        async def load():
            m=await get_movie(request,slug,at)
            first,last=m["first_show_date"],m["last_show_date"]
            # All registered show dates up to the knowledge cutoff; no future advance revenue.
            today=ist_date(at)
            start=first or today
            end=min(last or today,today)
            data=await rows(request,q.totals_sql(),*fact_params(start,end,at,m["id"],False,language,state))
            return envelope(at,data,date_from=first,date_to=end if first and first<=end else None,coverage="registered_shows_only_lifetime")
        return await run_cached(request,"lifetime",dict(slug=slug,language=language,state=state),ctx,load)

    @app.get("/v1/movies/{slug}/reported-periods")
    async def reported_periods(request: Request,slug: str,group_by: q.PeriodGroup=q.PeriodGroup.week,
                               date_from: date | None=None,date_to: date | None=None,limit: Limit=50,offset: Offset=0,ctx=Depends(cutoff)):
        if date_from and date_to:validate_window(date_from,date_to,3660)
        at,_=ctx
        async def load():
            m=await get_movie(request,slug,at)
            items=await rows(request,q.reported_periods_sql(group_by),m["id"],at,date_from,date_to,limit,offset)
            return envelope(at,items,group_by=group_by.value,limit=limit,offset=offset,currency="per_record",money_unit="currency_minor_units",coverage="daily_source_assertions_only")
        return await run_cached(request,"reported-periods",dict(slug=slug,group_by=group_by.value,date_from=date_from,date_to=date_to,limit=limit,offset=offset),ctx,load)

    @app.get("/v1/movies/{slug}/advance")
    async def movie_advance(request: Request, slug: str,date_from: date | None = None,date_to: date | None = None,
                            language: Language = None,state: State = None,ctx=Depends(cutoff)):
        at, _ = ctx
        date_from = date_from or ist_date(at)
        date_to = date_to or date_from+timedelta(days=6)
        return await movie_report(request,slug,date_from,date_to,language,state,ctx,q.daily_sql(),
                                  "movie-advance",advance_only=True)

    @app.get("/v1/movies/{slug}/totals")
    async def totals(request: Request, slug: str, date_from: date, date_to: date,
                     language: Language = None, state: State = None, ctx=Depends(cutoff)):
        return await movie_report(request,slug,date_from,date_to,language,state,ctx,q.totals_sql(),"totals")

    @app.get("/v1/movies/{slug}/breakdown")
    async def breakdown(request: Request, slug: str, date_from: date, date_to: date,
                        group_by: q.Breakdown, language: Language = None, state: State = None, ctx=Depends(cutoff)):
        return await movie_report(request,slug,date_from,date_to,language,state,ctx,
                                  q.breakdown_sql(group_by),"breakdown",group_by=group_by.value)

    @app.get("/v1/movies/{slug}/shows")
    async def shows(request: Request, slug: str, date_from: date, date_to: date,
                    language: Language = None, state: State = None, limit: Limit = 50, offset: Offset = 0,
                    ctx=Depends(cutoff)):
        return await movie_report(request,slug,date_from,date_to,language,state,ctx,q.SHOWS_SQL,
                                  "shows",(limit,offset),limit=limit,offset=offset)

    @app.get("/v1/shows/{show_id}/snapshot")
    async def show_snapshot(request: Request, show_id: Annotated[int,Path(gt=0,le=MAX_BIGINT)],ctx=Depends(cutoff)):
        at, _ = ctx
        async def load():
            row = await request.app.state.pool.fetchrow(q.SNAPSHOT_SQL,show_id,at)
            if row is None:
                raise HTTPException(404,"Show not found")
            data = dict(row)
            data["tiers"] = await rows(request,q.TIERS_SQL,data["snapshot_id"]) if data["snapshot_id"] is not None else []
            return envelope(at,data,raw_observation_only=True)
        return await run_cached(request,"show-snapshot",dict(show_id=show_id),ctx,load)

    @app.get("/v1/leaderboards/daily")
    async def daily_leaderboard(request: Request, day: date | None = None, metric: q.Metric = q.Metric.gross,
                                limit: Limit = 20, language: Language = None, state: State = None, ctx=Depends(cutoff)):
        at, _ = ctx
        day = day or ist_date(at)
        async def load():
            data = await rows(request,q.leaderboard_sql(metric),*fact_params(day,day,at,None,False,language,state),limit)
            return envelope(at,data,day=day,metric=metric.value,language=language,state=state,limit=limit)
        return await run_cached(request,"daily-board",dict(day=day,metric=metric.value,language=language,state=state,limit=limit),ctx,load)

    @app.get("/v1/leaderboards/advance")
    async def advance_leaderboard(request: Request,date_from: date | None = None,date_to: date | None = None,
                                  metric: q.Metric = q.Metric.gross,limit: Limit = 20,
                                  language: Language = None,state: State = None,ctx=Depends(cutoff)):
        at, _ = ctx
        date_from = date_from or ist_date(at)
        date_to = date_to or date_from+timedelta(days=6)
        validate_window(date_from,date_to,31)
        async def load():
            data = await rows(request,q.leaderboard_sql(metric),*fact_params(date_from,date_to,at,None,True,language,state),limit)
            return envelope(at,data,date_from=date_from,date_to=date_to,metric=metric.value,
                            language=language,state=state,limit=limit,advance_only=True)
        return await run_cached(request,"advance-board",dict(date_from=date_from,date_to=date_to,
                                metric=metric.value,language=language,state=state,limit=limit),ctx,load)

    @app.get("/v1/dashboard")
    async def dashboard(request: Request, day: date | None = None, limit: Limit = 10, ctx=Depends(cutoff)):
        at, _ = ctx
        day = day or ist_date(at)
        start = ist_date(at)
        end = start+timedelta(days=6)
        async def load():
            async with request.app.state.pool.acquire() as conn:
                async with conn.transaction(isolation="repeatable_read",readonly=True):
                    day_params = fact_params(day,day,at,None,False,None,None)
                    advance_params = fact_params(start,end,at,None,True,None,None)
                    # Daily gross and occupancy are separate rankings, not separate calculations.
                    daily_rows = await conn.fetch(q.leaderboard_sql(q.Metric.gross),*day_params,limit)
                    advance_rows = await conn.fetch(q.leaderboard_sql(q.Metric.gross),*advance_params,limit)
                    occupancy = await conn.fetch(q.leaderboard_sql(q.Metric.occupancy),*day_params,limit)
                    total = await conn.fetchrow(q.totals_sql(),*day_params)
            data = {"daily": [dict(r) for r in daily_rows], "advance": [dict(r) for r in advance_rows],
                    "occupancy": [dict(r) for r in occupancy], "day_totals": dict(total)}
            return envelope(at,data,day=day,advance_date_from=start,advance_date_to=end,limit=limit)
        return await run_cached(request,"dashboard",dict(day=day,limit=limit),ctx,load)

    @app.get("/v1/coverage")
    async def coverage(request: Request, tier: Annotated[int | None, Query(ge=1,le=2)] = None,
                       state: State = None, limit: Limit = 100, offset: Offset = 0):
        # Current catalog, not a claim of all cinema inventory or a historical reconstruction.
        return json_safe({"coverage":"registered_catalog_only","data":await rows(request,q.COVERAGE_SQL,tier,state,limit,offset),
                          "limit":limit,"offset":offset})

    async def append_event(request: Request, table: str, columns: tuple[str,...], values: tuple) -> dict:
        # table and columns are supplied exclusively by hard-coded routes.
        placeholders = ",".join(f"${i}" for i in range(1,len(columns)+1))
        fields = ",".join(columns)
        sql = f"INSERT INTO boxoffice.{table} ({fields}) VALUES ({placeholders}) ON CONFLICT(request_id) DO NOTHING RETURNING *"
        try:
            async with request.app.state.pool.acquire() as conn:
                async with conn.transaction():
                    result = await conn.fetchrow(sql,*values)
                    if result is None:
                        old = await conn.fetchrow(f"SELECT * FROM boxoffice.{table} WHERE request_id=$1",values[0])
                        if old is None or any(old[k] != v for k,v in zip(columns,values)):
                            raise HTTPException(409,"request_id reused with a different payload")
                        result = old
            return json_safe(dict(result))
        except asyncpg.ForeignKeyViolationError:
            raise HTTPException(404,"Referenced show or venue not found") from None
        except asyncpg.CheckViolationError:
            raise HTTPException(422,"Adjustment not permitted for this show, venue, or value") from None

    @app.post("/v1/admin/walkup-rules")
    async def walkup(request: Request, body: WalkupRequest, actor: str = Depends(require_admin)):
        cols = ("request_id","venue_id","valid_from","valid_to","multiplier","reason","actor")
        return await append_event(request,"walkup_rules",cols,tuple(getattr(body,c) for c in cols[:-1])+(actor,))

    @app.post("/v1/admin/show-overrides")
    async def override(request: Request, body: OverrideRequest, actor: str = Depends(require_admin)):
        cols = ("request_id","show_id","gross_paise","net_paise","reason","actor")
        values = (body.request_id,body.show_id,
                  int(body.gross_paise) if body.gross_paise is not None else None,
                  int(body.net_paise) if body.net_paise is not None else None,body.reason,actor)
        return await append_event(request,"show_overrides",cols,values)

    @app.post("/v1/admin/import")
    async def ingest(request: Request, body: ImportBatch, actor: str = Depends(require_admin)):
        pool = request.app.state.ingest_pool
        if pool is None:
            raise HTTPException(503, "Ingestion credentials are not configured")
        try:
            return await import_batch(pool,body)
        except Conflict as exc:
            raise HTTPException(409,str(exc)) from None
        except (asyncpg.ForeignKeyViolationError, asyncpg.CheckViolationError, asyncpg.DataError):
            raise HTTPException(422,"Import rejected: invalid reference, territory, source, timestamp or seat inventory; no batch rows were committed") from None

    async def archive_import(request,body,handler):
        pool=request.app.state.ingest_pool
        if pool is None:
            raise HTTPException(503,"Ingestion credentials are not configured")
        try:
            return await handler(pool,body)
        except Conflict as exc:
            raise HTTPException(409,str(exc)) from None
        except (asyncpg.ForeignKeyViolationError,asyncpg.CheckViolationError,asyncpg.DataError):
            raise HTTPException(422,"Archive import rejected; no batch rows committed") from None

    @app.get("/v1/admin/wikidata-finance/ids",include_in_schema=False)
    async def wikidata_finance_ids(request: Request,actor: str=Depends(require_admin)):
        return {"qids":await historical_finance.previously_tracked(request.app.state.pool)}

    @app.post("/v1/admin/wikidata-finance/import",include_in_schema=False)
    async def wikidata_finance_import(request: Request,body: historical_finance.Batch,actor: str=Depends(require_admin)):
        return await archive_import(request,body,historical_finance.import_batch)

    @app.post("/v1/admin/discover")
    async def auto_discover(request: Request,body: DiscoveryBatch,actor: str=Depends(require_admin)):
        return await archive_import(request,body,import_discovery)

    @app.post("/v1/admin/import-catalog")
    async def catalog_import(request: Request,body: CatalogBatch,actor: str=Depends(require_admin)):
        return await archive_import(request,body,import_catalog)

    @app.post("/v1/admin/import-published")
    async def published_import(request: Request,body: PublishedBatch,actor: str=Depends(require_admin)):
        return await archive_import(request,body,import_published)

    @app.post("/v1/admin/import-profiles")
    async def profile_import(request: Request,body: ProfileBatch,actor: str=Depends(require_admin)):
        return await archive_import(request,body,import_profiles)

    @app.post("/v1/admin/import-commercial")
    async def commercial_import(request: Request,body: CommercialBatch,actor: str=Depends(require_admin)):
        return await archive_import(request,body,import_commercial)

    @app.post("/v1/admin/show-status")
    async def show_status(request: Request, body: ShowStatusRequest, actor: str = Depends(require_admin)):
        cols=("request_id","show_id","status","reason","actor")
        return await append_event(request,"show_status_events",cols,tuple(getattr(body,c) for c in cols[:-1])+(actor,))

    @app.get("/v1/admin/show-status")
    async def audit_status(request: Request,show_id: Annotated[int,Query(gt=0,le=MAX_BIGINT)],
                           limit: Limit=50,offset: Offset=0,actor: str=Depends(require_admin)):
        data=await rows(request,"SELECT * FROM boxoffice.show_status_events WHERE show_id=$1 ORDER BY recorded_at DESC,id DESC LIMIT $2 OFFSET $3",show_id,limit,offset)
        return json_safe({"data":data,"limit":limit,"offset":offset})

    @app.get("/v1/admin/walkup-rules")
    async def audit_walkup(request: Request, venue_id: Annotated[int,Query(gt=0,le=MAX_BIGINT)],
                           limit: Limit = 50, offset: Offset = 0, actor: str = Depends(require_admin)):
        data = await rows(request,"SELECT * FROM boxoffice.walkup_rules WHERE venue_id=$1 ORDER BY recorded_at DESC,id DESC LIMIT $2 OFFSET $3",venue_id,limit,offset)
        return json_safe({"data":data,"limit":limit,"offset":offset})

    @app.get("/v1/admin/show-overrides")
    async def audit_override(request: Request,show_id: Annotated[int,Query(gt=0,le=MAX_BIGINT)],
                             limit: Limit = 50,offset: Offset = 0,actor: str = Depends(require_admin)):
        data = await rows(request,"SELECT * FROM boxoffice.show_overrides WHERE show_id=$1 ORDER BY recorded_at DESC,id DESC LIMIT $2 OFFSET $3",show_id,limit,offset)
        return json_safe({"data":data,"limit":limit,"offset":offset})

    # Proprietary provider data is never returned by the public /v1 JSON API,
    # including the generic Vercel proxy. Only the owner/SSR server can read it.
    @app.post("/internal/cinemaip/import", include_in_schema=False)
    async def cinemaip_import(request: Request, body: cinemaip.Batch, actor: str=Depends(require_admin)):
        pool=request.app.state.ingest_pool
        if pool is None:
            raise HTTPException(503,"Ingestion credentials not configured")
        try:
            return await cinemaip.import_reports(pool,body)
        except (asyncpg.UndefinedTableError,asyncpg.InvalidSchemaNameError):
            raise HTTPException(503,"Run optional CinemaIP schema migration first") from None

    @app.get("/internal/cinemaip/board", include_in_schema=False)
    async def cinemaip_board(request: Request, actor: str=Depends(require_admin)):
        try:
            return JSONResponse(content=json_safe(await cinemaip.board(request.app.state.pool)),headers={"Cache-Control":"no-store"})
        except (asyncpg.UndefinedTableError,asyncpg.InvalidSchemaNameError):
            raise HTTPException(503,"CinemaIP schema not installed") from None

    @app.get("/internal/cinemaip/movie/{slug}", include_in_schema=False)
    async def cinemaip_movie(request: Request, slug: Annotated[str, Path(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",max_length=150)], actor: str=Depends(require_admin)):
        try:
            return JSONResponse(content=json_safe(await cinemaip.movie_report(request.app.state.pool,slug)),headers={"Cache-Control":"no-store"})
        except (asyncpg.UndefinedTableError,asyncpg.InvalidSchemaNameError):
            raise HTTPException(503,"CinemaIP schema not installed") from None

    return app
