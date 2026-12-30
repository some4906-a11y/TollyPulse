"""Download openly licensed Telugu-language film metadata; no inferred collections.
Default writes reviewable 100-film JSON batches. --upload sends reviewed metadata.
Use WIKIDATA_CONTACT for a descriptive User-Agent and source identification.
"""
import argparse,json,os,re
from pathlib import Path
from urllib.parse import urlencode
from feed_client import request_json,upload
QUERY = """
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX bd: <http://www.bigdata.com/rdf#>
SELECT ?film ?filmLabel ?releaseYear WHERE {
 { SELECT ?film (MIN(YEAR(?date)) AS ?releaseYear) WHERE {
   ?film wdt:P364 wd:Q8097; wdt:P31/wdt:P279* wd:Q11424.
   OPTIONAL { ?film wdt:P577 ?date. }
 } GROUP BY ?film }
 SERVICE wikibase:label { bd:serviceParam wikibase:language "en,te". }
}
ORDER BY ?film
"""
ENDPOINT="https://query.wikidata.org/sparql"
def normalized(data, mappings):
    seen={}
    for row in data["results"]["bindings"]:
        qid=row["film"]["value"].rsplit("/",1)[-1]
        if not re.fullmatch(r"Q[1-9][0-9]*",qid): continue
        title=row.get("filmLabel",{}).get("value","").strip()
        if not title or title==qid or len(title)>200: continue
        val=row.get("releaseYear",{}).get("value")
        year=int(val) if val and re.fullmatch(r"\d{4}",val) and 1900<=int(val)<=2200 else None
        # Existing live records are deliberately not auto-merged by title.
        if qid in mappings: continue
        seen[qid]={"slug":"wikidata-"+qid.lower(),"title":title,"release_year":year,
                   "catalog_source_url":"https://www.wikidata.org/wiki/"+qid}
    return list(seen.values())

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,default=Path("catalog-export"))
    p.add_argument("--input",type=Path,help="Use a saved SPARQL JSON export instead of querying")
    p.add_argument("--skip-qids",type=Path,help="JSON list of already registered/reconciled QIDs")
    p.add_argument("--upload",action="store_true",help="Upload saved batches to the configured API after review")
    args=p.parse_args()
    if args.upload:
        files=sorted(args.output.glob("catalog-*.json"))
        if not files:p.error("No saved catalogue batches; export and review first")
        for path in files:
            print(path.name,upload("import-catalog",json.loads(path.read_text(encoding="utf-8"))))
        return
    if args.input:
        data=json.loads(args.input.read_text(encoding="utf-8"))
    else:
        contact=os.environ.get("WIKIDATA_CONTACT","").strip()
        if not contact:p.error("Set WIKIDATA_CONTACT to an email or project URL before querying")
        data=request_json(ENDPOINT+"?"+urlencode({"query":QUERY,"format":"json"}),headers={"User-Agent":"TeluguBoxOfficeCatalog/3.0 ("+contact+")"},maximum=25_000_000,timeout=90)
    mappings=set(json.loads(args.skip_qids.read_text(encoding="utf-8"))) if args.skip_qids else set()
    films=normalized(data,mappings)
    if not films: raise RuntimeError("No usable films returned; check query export")
    args.output.mkdir(parents=True,exist_ok=True)
    if any(args.output.glob("catalog-*.json")):p.error("Choose a new empty export folder to avoid stale batches")
    for i in range(0,len(films),100):
        path=args.output/f"catalog-{i//100+1:04d}.json"
        path.write_text(json.dumps({"movies":films[i:i+100]},ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Exported {len(films)} films for review. Missing dates were not invented. No financial data uploaded.")
if __name__=="__main__":
    main()
