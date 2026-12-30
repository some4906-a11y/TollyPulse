"""Build CC0 profile batches for reviewed, registered Wikidata film IDs.
Only structured descriptions and credit labels; no copied plot summaries.
"""
import argparse,hashlib,json,os,re,time
from pathlib import Path
from urllib.parse import urlencode
from feed_client import request_json,upload
from wikidata_catalog import ENDPOINT
SOURCE={"code":"wikidata-open-profiles","name":"Wikidata structured film metadata","kind":"open_catalog","authorization_reference":"CC0 structured data: https://www.wikidata.org/wiki/Wikidata:Copyright"}
QUERY="""
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX schema: <http://schema.org/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX bd: <http://www.bigdata.com/rdf#>
SELECT DISTINCT ?film ?kind ?value ?valueLabel ?description WHERE {
 VALUES ?film { FILMS }
 { ?film schema:description ?description. FILTER(LANG(?description)="en") BIND("description" AS ?kind) }
 UNION
 { VALUES (?property ?kind) {
   (wdt:P161 "cast_names") (wdt:P57 "directors") (wdt:P162 "producers") (wdt:P272 "production_companies") (wdt:P136 "genres")
  }
  ?film ?property ?value.
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,te". }
 }
}
ORDER BY ?film ?kind ?value
"""
CREDITS={"cast_names":200,"directors":30,"producers":50,"production_companies":50,"genres":30}
def normalized(data,allowed):
    found={}
    for row in data["results"]["bindings"]:
        get=lambda k:row.get(k,{}).get("value","")
        qid=get("film").rsplit("/",1)[-1]
        if qid not in allowed:continue
        p=found.setdefault(qid,{"movie_slug":allowed[qid],"source_url":"https://www.wikidata.org/wiki/"+qid,"text_language":"en","text_license":"CC0"})
        kind=get("kind")
        if kind=="description":
            d=get("description").strip()
            if 1<=len(d)<=500:p["description"]=d
        elif kind in CREDITS:
            title=get("valueLabel").strip()
            if not title or re.fullmatch(r"Q[0-9]+",title) or len(title)>200:continue
            values=p.setdefault(kind,[])
            if len(values)<CREDITS[kind] and title.casefold() not in {v.casefold() for v in values}:values.append(title)
    result=[]
    for qid,p in sorted(found.items()):
        if not any(k in p for k in ["description",*CREDITS]):continue
        for k in CREDITS:
            if k in p:p[k].sort(key=str.casefold)
        p["profile_key"]="wikidata-"+qid.lower()+"-"+hashlib.sha256(json.dumps(p,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:24]
        result.append(p)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--catalog-dir",type=Path,default=Path("catalog-export"))
    p.add_argument("--output",type=Path,default=Path("profile-export"))
    p.add_argument("--input",type=Path,help="Offline SPARQL JSON export for testing")
    p.add_argument("--upload",action="store_true",help="Import saved profile batches after catalog is registered")
    args=p.parse_args()
    if args.upload:
        files=sorted(args.output.glob("profile-*.json"))
        if not files:p.error("No profile export batches")
        for path in files:print(path.name,upload("import-profiles",json.loads(path.read_text(encoding="utf-8"))))
        return
    ids={}
    for path in sorted(args.catalog_dir.glob("catalog-*.json")):
        for x in json.loads(path.read_text(encoding="utf-8"))["movies"]:
            q=x.get("catalog_source_url","").rsplit("/",1)[-1]
            if re.fullmatch(r"Q[1-9][0-9]*",q):ids[q]=x["slug"]
    if not ids:p.error("Export the film catalogue first")
    args.output.mkdir(parents=True,exist_ok=True)
    if any(args.output.glob("profile-*.json")):p.error("Use an empty export folder")
    rows=[]
    if args.input:rows=normalized(json.loads(args.input.read_text(encoding="utf-8")),ids)
    else:
        contact=os.getenv("WIKIDATA_CONTACT","").strip()
        if not contact:p.error("Set WIKIDATA_CONTACT")
        keys=sorted(ids)
        for i in range(0,len(keys),75):
            current=keys[i:i+75]
            q=QUERY.replace("FILMS"," ".join("wd:"+k for k in current))
            data=request_json(ENDPOINT+"?"+urlencode({"query":q,"format":"json"}),headers={"User-Agent":"TeluguBoxOfficeProfiles/4.0 ("+contact+")"},maximum=15_000_000,timeout=90)
            rows.extend(normalized(data,{k:ids[k] for k in current}))
            print("Processed",min(i+75,len(keys)),"of",len(keys),"films",flush=True)
            time.sleep(1)
    for i in range(0,len(rows),50):
        path=args.output/f"profile-{i//50+1:04d}.json"
        path.write_text(json.dumps({"source":SOURCE,"profiles":rows[i:i+50]},ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Exported {len(rows)} sourced profiles; missing synopsis or credits remain unknown.")
if __name__=="__main__":main()
