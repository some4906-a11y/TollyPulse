"""Import all Telugu-origin films from explicitly authorized normalized feeds.
Use AUTHORIZED_FEEDS_JSON or the single FEED_* settings. No manual film selection.
Optional TRACKING_MODE=pilot restricts observations to PILOT_MOVIE_SLUG for tests.
"""
import os,json
from urllib.parse import urlsplit,urljoin
from feed_client import request_json,upload,check_url
ROUTES={"discovery":"discover","profiles":"import-profiles","observations":"import",
        "published":"import-published","commercial":"import-commercial"}
def sync(feed,mode,pilot):
    permission=feed["permission_reference"].strip()
    if not permission:raise ValueError("Document authorization before enabling imports")
    kind=feed.get("type","observations")
    if kind not in ROUTES:raise ValueError("Unsupported feed type")
    token=feed.get("token","")
    headers={"Authorization":"Bearer "+token} if token else {}
    url=check_url(feed["url"])
    origin=urlsplit(url)
    max_pages=int(feed.get("max_pages",25))
    if not 1<=max_pages<=200:raise ValueError("max_pages must be 1–200")
    visited=set();summary={"pages":0,"imported_batches":0,"empty_batches":0,"secondary_source_skipped":0}
    for _ in range(max_pages):
        if url in visited:raise ValueError("Repeated pagination URL")
        visited.add(url)
        payload=request_json(url,headers=headers)
        if not isinstance(payload,dict):raise ValueError("Expected a normalized feed object")
        batch=payload.get("batch",payload)
        next_url=payload.get("next_url") if "batch" in payload else None
        if not isinstance(batch,dict) or batch.get("source",{}).get("authorization_reference")!=permission:
            raise ValueError("Feed authorization reference does not match configuration")
        if mode=="pilot" and kind=="observations":
            observations=batch.get("observations",[])
            if not pilot or any(x.get("movie",{}).get("slug")!=pilot for x in observations):
                raise ValueError("Batch contains a film outside pilot scope")
        item_field={"discovery":"films","profiles":"profiles","observations":"observations","published":"reports","commercial":"reports"}[kind]
        summary["pages"]+=1
        if batch.get(item_field)==[]:summary["empty_batches"]+=1
        else:
            result=upload(ROUTES[kind],batch);summary["imported_batches"]+=1
            summary["secondary_source_skipped"]+=int(result.get("secondary_source_skipped",0))
        if not next_url:return summary
        url=check_url(urljoin(url,next_url))
        target=urlsplit(url)
        if (target.scheme,target.hostname,target.port)!=(origin.scheme,origin.hostname,origin.port):
            raise ValueError("Cross-origin pagination is forbidden")
    raise RuntimeError("Feed exceeded page budget; configure smaller incremental windows or raise max_pages")

def main():
    mode=os.getenv("TRACKING_MODE") or "all"
    if mode not in {"all","pilot"}:raise ValueError("TRACKING_MODE must be all or pilot")
    pilot=(os.getenv("PILOT_MOVIE_SLUG") or "reality-2026").strip()
    multiple=os.getenv("AUTHORIZED_FEEDS_JSON","")
    feeds=json.loads(multiple) if multiple else [dict(url=os.environ["FEED_URL"],permission_reference=os.environ["FEED_PERMISSION_REFERENCE"],type=os.getenv("FEED_TYPE") or "observations",token=os.getenv("FEED_TOKEN",""))]
    if not isinstance(feeds,list) or not feeds or len(feeds)>20:raise ValueError("Configure 1–20 permitted feeds")
    # A film's discovery arrives before dependent profile, show, and financial batches.
    order={kind:i for i,kind in enumerate(ROUTES)}
    feeds=sorted(feeds,key=lambda f:order.get(f.get("type","observations"),99))
    failures=0
    for i,feed in enumerate(feeds,1):
        try:print("Feed",i,json.dumps(sync(feed,mode,pilot)))
        except Exception as exc:
            print("Feed",i,"failed:",type(exc).__name__)
            failures+=1
    if failures:raise SystemExit(f"{failures} feed(s) failed; check permission, source format and canonical identities")
if __name__=="__main__":main()
