"""Scheduled open Telugu film discovery with stable Wikidata IDs.
Uses source-attributed metadata, not ticketing sales. --all backfills catalog;
default scans recent/upcoming release years. No invented exact Indian dates.
"""
import argparse,hashlib,json,os,re
from datetime import datetime,date
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
from feed_client import request_json,upload,HTTPStatusError
from wikidata_catalog import ENDPOINT,QUERY,normalized
SOURCE={"code":"wikidata-auto-discovery","name":"Wikidata open Telugu film catalogue","kind":"open_catalog","authorization_reference":"CC0 structured data: https://www.wikidata.org/wiki/Wikidata:Copyright"}
RECENT="""
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX p: <http://www.wikidata.org/prop/>
PREFIX ps: <http://www.wikidata.org/prop/statement/>
PREFIX psv: <http://www.wikidata.org/prop/statement/value/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX bd: <http://www.bigdata.com/rdf#>
SELECT ?film ?filmLabel ?releaseYear ?releaseHint WHERE {
 { SELECT ?film (MIN(YEAR(?release)) AS ?releaseYear) (MIN(?precise) AS ?releaseHint) WHERE {
   ?film wdt:P364 wd:Q8097; wdt:P31/wdt:P279* wd:Q11424; wdt:P577 ?release.
   FILTER(YEAR(?release)>=START_YEAR && YEAR(?release)<=END_YEAR)
   OPTIONAL { ?film p:P577 ?st. ?st ps:P577 ?precise; psv:P577 ?value.
     ?value wikibase:timePrecision ?precision. FILTER(?precision>=11 && ?precise=?release)
   }
 } GROUP BY ?film }
 SERVICE wikibase:label { bd:serviceParam wikibase:language "en,te". }
}
ORDER BY ?film
"""
def records(data,from_source_map=None):
    mappings=from_source_map or {}
    films=normalized(data,set())
    hints={}
    for row in data["results"]["bindings"]:
        qid=row.get("film",{}).get("value","").rsplit("/",1)[-1]
        val=row.get("releaseHint",{}).get("value","")
        if re.match(r"^\d{4}-\d\d-\d\dT",val):
            try:hints[qid]=date.fromisoformat(val[:10]).isoformat()
            except ValueError:pass
    result=[]
    for film in films:
        qid=film["catalog_source_url"].rsplit("/",1)[-1]
        slug=mappings.get(qid,film["slug"])
        row={"slug":slug,"title":film["title"],"external_movie_id":qid,"source_url":film["catalog_source_url"],"release_year":film["release_year"]}
        if qid in hints:row["release_hint_date"]=hints[qid]
        # Changed metadata generates an append-only new discovery claim, not a duplicate film.
        row["discovery_key"]="wd-"+qid.lower()+"-"+hashlib.sha256(json.dumps(row,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:24]
        result.append(row)
    return result
def submit(group,quarantine):
    if not group:return []
    try:
        result=upload("discover",{"source":SOURCE,"films":group})
        print("Imported",result["inserted_movies"],"new movies from",len(group),"records",flush=True)
        return group
    except HTTPStatusError as exc:
        if exc.code not in {409,422}:raise
        if len(group)==1:
            quarantine.append({"slug":group[0]["slug"],"external_movie_id":group[0]["external_movie_id"],"http_status":exc.code})
            return []
        mid=len(group)//2
        return submit(group[:mid],quarantine)+submit(group[mid:],quarantine)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--all",action="store_true",help="Backfill entire open film catalogue")
    p.add_argument("--input",type=Path,help="Offline SPARQL JSON export")
    p.add_argument("--output",type=Path,default=Path("automatic-catalog"))
    p.add_argument("--export-only",action="store_true")
    args=p.parse_args()
    if args.input:data=json.loads(args.input.read_text(encoding="utf-8"))
    else:
        contact=os.getenv("WIKIDATA_CONTACT","").strip()
        if not contact:p.error("Configure WIKIDATA_CONTACT")
        year=datetime.now(ZoneInfo("Asia/Kolkata")).year
        query=QUERY if args.all else RECENT.replace("START_YEAR",str(year-1)).replace("END_YEAR",str(year+2))
        data=request_json(ENDPOINT+"?"+urlencode({"query":query,"format":"json"}),headers={"User-Agent":"TeluguBoxOfficeDiscovery/5.0 ("+contact+")"},maximum=25_000_000,timeout=100)
    mappings=json.loads(os.getenv("WIKIDATA_SLUG_MAP_JSON") or "{}")
    films=records(data,mappings)
    if not films:raise RuntimeError("No usable open film records; no changes made")
    args.output.mkdir(parents=True,exist_ok=True)
    if any(args.output.glob("catalog-*.json")):p.error("Use a new or empty output directory")
    quarantine=[]
    accepted=0
    for i in range(0,len(films),100):
        group=films[i:i+100]
        if not args.export_only:
            group=submit(group,quarantine)
        accepted+=len(group)
        # The profile collector reads this compatible catalogue export.
        films_for_profiles=[{"slug":x["slug"],"title":x["title"],"release_year":x["release_year"],"catalog_source_url":x["source_url"]} for x in group]
        (args.output/f"catalog-{i//100+1:04d}.json").write_text(json.dumps({"movies":films_for_profiles},ensure_ascii=False,indent=2),encoding="utf-8")
    if quarantine:(args.output/"identity-conflicts.json").write_text(json.dumps(quarantine,indent=2),encoding="utf-8")
    print(f"Accepted {accepted} of {len(films)} source records; {len(quarantine)} identity/validation conflicts quarantined. No monetary claims inferred.")
    if not accepted:raise RuntimeError("No records accepted; check source mappings")
if __name__=="__main__":main()
