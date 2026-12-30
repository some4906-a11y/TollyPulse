"""Export potentially useful open-data box-office claims for evidence review.
Scope, metric, time period, references and reliability must be verified before
publishing; this tool deliberately never writes collection reports to the API.
"""
import argparse,csv,json,os,re
from decimal import Decimal,InvalidOperation
from pathlib import Path
from urllib.parse import urlencode
from feed_client import request_json
from wikidata_catalog import ENDPOINT
QUERY="""
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX p: <http://www.wikidata.org/prop/>
PREFIX psv: <http://www.wikidata.org/prop/statement/value/>
PREFIX pq: <http://www.wikidata.org/prop/qualifier/>
PREFIX wikibase: <http://wikiba.se/ontology#>
SELECT DISTINCT ?film ?claim ?amount ?unit ?location ?jurisdiction ?claim_type WHERE {
 ?film wdt:P364 wd:Q8097; wdt:P31/wdt:P279* wd:Q11424.
 { ?film p:P2142 ?claim. ?claim psv:P2142 ?value. BIND("box_office" AS ?claim_type) }
 UNION
 { ?film p:P2130 ?claim. ?claim psv:P2130 ?value. BIND("capital_cost" AS ?claim_type) }
 ?claim wikibase:rank ?rank.
 FILTER(?rank != wikibase:DeprecatedRank)
 ?value wikibase:quantityAmount ?amount; wikibase:quantityUnit ?unit.
 OPTIONAL { ?claim pq:P276 ?location. }
 OPTIONAL { ?claim pq:P1001 ?jurisdiction. }
}
ORDER BY ?film ?claim
"""
# Known unit identifiers only; unknown units remain raw instead of guessing.
CURRENCIES={"Q80524":"INR","Q4917":"USD","Q4916":"EUR","Q25224":"GBP","Q259502":"AUD","Q1104069":"CAD","Q8146":"JPY","Q163712":"MYR"}
def candidates(data):
    for row in data["results"]["bindings"]:
        get=lambda key:row.get(key,{}).get("value","")
        qid=get("film").rsplit("/",1)[-1]
        if not re.fullmatch(r"Q[1-9][0-9]*",qid):continue
        currency=CURRENCIES.get(get("unit").rsplit("/",1)[-1],"")
        raw=get("amount");minor=""
        if currency:
            try:
                amount=Decimal(raw)*Decimal(1 if currency=="JPY" else 100)
                if amount.is_finite() and amount==amount.to_integral_value() and 0<=amount<=9223372036854775807:minor=str(int(amount))
            except InvalidOperation:pass
        yield {"movie_slug":"wikidata-"+qid.lower(),"claim_id":get("claim").rsplit("/",1)[-1],
               "claim_type":get("claim_type") or "box_office","raw_amount":raw,"raw_unit":get("unit"),"currency_code":currency,"amount_minor":minor,
               "location_hint":get("location"),"jurisdiction_hint":get("jurisdiction"),
               "source_url":"https://www.wikidata.org/wiki/"+qid,"review_status":"UNREVIEWED—do not publish until scope, metric, period and reference are verified"}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",type=Path);p.add_argument("--output",type=Path,default=Path("wikidata-claims-review.csv"))
    args=p.parse_args()
    if args.input:data=json.loads(args.input.read_text(encoding="utf-8"))
    else:
        contact=os.getenv("WIKIDATA_CONTACT","").strip()
        if not contact:p.error("Set WIKIDATA_CONTACT to an email or project URL")
        data=request_json(ENDPOINT+"?"+urlencode({"query":QUERY,"format":"json"}),headers={"User-Agent":"TeluguBoxOfficeCatalog/3.0 ("+contact+")"},maximum=25_000_000,timeout=90)
    rows=list(candidates(data))
    if not rows:print("No usable claims returned; no report was imported");return
    with args.output.open("x",newline="",encoding="utf-8-sig") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print(f"Exported {len(rows)} candidate rows for manual review; nothing published")
if __name__=="__main__":main()
