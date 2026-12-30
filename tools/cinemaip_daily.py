"""One chart + one filtered catalogue request per run. No scraping or raw data exports."""
import os
from datetime import date,timedelta
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlencode
from feed_client import request_json,check_url,HTTPStatusError

BASE="https://cinemaip-api-48276813435.asia-south1.run.app"
LIMIT=100

def amt(v):
    if v is None:return None
    d=Decimal(str(v))
    if not d.is_finite() or d<0:raise ValueError("Invalid amount")
    return int((d*100).quantize(Decimal(1),rounding=ROUND_HALF_UP))

def percent(v):
    if v is None:return None
    d=Decimal(str(v))
    if not d.is_finite() or not 0<=d<=100:raise ValueError("Invalid percentage")
    return str(d.quantize(Decimal("0.01"),rounding=ROUND_HALF_UP))

def count(v):
    if v is None:return None
    if isinstance(v,bool) or not isinstance(v,int) or v<0:raise ValueError("Invalid count")
    return v

def title(v):return " ".join(str(v).casefold().split())

def normalize(chart,catalog,run_key):
    if chart.get("region")!="india" or chart.get("currency")!="INR":
        raise ValueError("Unexpected provider region or currency")
    as_of=date.fromisoformat(chart["as_of"])
    start=date.fromisoformat(chart["window_start"])
    if not 0<=(as_of-start).days<30:raise ValueError("Unexpected time window")
    movie_rows=chart["movies"]
    catalogue_rows=catalog["movies"]
    if not isinstance(movie_rows,list) or not isinstance(catalogue_rows,list):
        raise ValueError("Unexpected provider movie list")
    # Catalogues can list dubbing languages; this alone never establishes origin.
    te={r["cpid"]:r for r in catalogue_rows if isinstance(r.get("languages"),list) and
        any(str(x).casefold() in {"te","tel","telugu"} for x in r["languages"])}
    candidates=[]
    skipped=0
    for m in movie_rows:
        cat=te.get(m["cpid"])
        if not cat or not m.get("release_date") or cat.get("release_date")!=m["release_date"] or title(cat.get("title"))!=title(m.get("title")):
            continue
        try:
            daily=[]
            for d in m["daily"]:
                business_date=date.fromisoformat(d["date"])
                if not start<=business_date<=as_of:
                    raise ValueError("Date outside chart window")
                row={"business_date":str(business_date),
                    "gross_paise":amt(d.get("gross_revenue")),"net_paise":amt(d.get("net_revenue")),
                    "shows":count(d.get("shows")),"theatres":count(d.get("theatres")),
                    "tickets_sold":count(d.get("tickets_sold")),"seats":count(d.get("seats")),
                    "occupancy_pct":percent(d.get("occupancy_pct")),"net_coverage_pct":percent(d.get("net_revenue_coverage_pct"))}
                if row["tickets_sold"] is not None and row["seats"] is not None and row["tickets_sold"]>row["seats"]:
                    raise ValueError("Bad inventory")
                daily.append(row)
            if not daily or len({d["business_date"] for d in daily})!=len(daily):
                raise ValueError("Empty or duplicate days")
            candidates.append({"cpid":m["cpid"],"title":cat["title"],"release_date":cat["release_date"],"daily":daily})
        except (KeyError,TypeError,ValueError,ArithmeticError):
            skipped+=1
    return {"run_key":run_key,"source_as_of":str(as_of),"window_start":str(start),"movies":candidates},skipped

def main():
    import json
    token=os.environ["CINEMAIP_API_KEY"]
    admin=os.environ["ADMIN_TOKEN"]
    base=check_url(os.environ["API_BASE_URL"].rstrip("/"))
    if not token or len(admin)<32:raise RuntimeError("Missing API credentials")
    headers={"X-API-Key":token,"User-Agent":"TollyPulse/1.0"}
    # A 30-day rolling chart captures late revisions and fills recent missing days.
    # Exactly two provider product calls; no retry loops or pagination on free tier.
    charts=request_json(BASE+"/v1/boxoffice/charts?"+urlencode({"region":"india","days":30,"limit":LIMIT}),headers=headers,maximum=4_000_000)
    end=date.fromisoformat(charts["as_of"])
    # Avoid the catalogue's future-dated announcements; use last 180 days.
    catalogue=request_json(BASE+"/v1/movies?"+urlencode({"language":"Telugu","released_from":str(end-timedelta(days=179)),
        "released_to":str(end),"limit":LIMIT,"offset":0}),headers=headers,maximum=4_000_000)
    run_key=f"gh-{os.environ['GITHUB_RUN_ID']}-{os.environ.get('GITHUB_RUN_ATTEMPT','1')}"
    body,skipped=normalize(charts,catalogue,run_key)
    if catalogue.get("has_more"):
        print("Free-tier catalogue page cap reached. Older/unfetched titles will be skipped.")
    print(f"Chart records={len(charts['movies'])}; Telugu catalogue intersections={len(body['movies'])}; invalid candidates={skipped}.")
    result=request_json(base+"/internal/cinemaip/import",json.dumps(body,separators=(",",":")).encode(),
        headers={"Content-Type":"application/json","X-Admin-Token":admin},maximum=100_000,timeout=120)
    print("Import counts:", {k:result.get(k) for k in ("matched_movies","added_revisions","unlinked_movies","replayed")})

if __name__=="__main__":
    try:
        main()
    except HTTPStatusError as exc:
        if exc.code in {402,403,429}:
            raise SystemExit("API plan/access/quota declined the request. Check CinemaIP usage or hosting credentials; no retries.")
        raise SystemExit(str(exc))
