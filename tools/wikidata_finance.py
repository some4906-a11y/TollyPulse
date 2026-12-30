"""Fetch referenced structured financial claims from the free Wikidata APIs.
Does not use CinemaIP quota or copy trade-site pages. All original source currency,
qualifier IDs, ranks and quantity bounds retained; no inferred daily totals/verdicts.
"""
import json, os, re, time
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
from feed_client import request_json, check_url
from wikidata_catalog import ENDPOINT

ENTITY_API="https://www.wikidata.org/w/api.php"
QUERY="""
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
SELECT DISTINCT ?film WHERE {
 ?film wdt:P364 wd:Q8097; wdt:P31/wdt:P279* wd:Q11424.
 { ?film wdt:P2130 ?amount. } UNION { ?film wdt:P2142 ?amount. }
}
ORDER BY ?film
"""
QID=re.compile(r"Q[1-9][0-9]{0,14}")
SID=re.compile(r"Q[1-9][0-9]{0,14}\$[0-9A-Fa-f-]{36}")
CURRENCY={"Q80524":("INR",100),"Q4917":("USD",100),"Q4916":("EUR",100),
          "Q25224":("GBP",100),"Q259502":("AUD",100),"Q1104069":("CAD",100),
          "Q8146":("JPY",1),"Q163712":("MYR",100)}
MARKET={"Q2":"worldwide","Q668":"india","Q30":"united_states","Q145":"united_kingdom",
        "Q408":"australia","Q16":"canada","Q1159":"andhra_pradesh","Q677037":"telangana"}
LIMIT=25

def qid(value):
    return isinstance(value,str) and QID.fullmatch(value) is not None

def minor(value, factor):
    # Avoid binary floats and rounding estimates to invented precision.
    if not isinstance(value,str) or len(value)>100:
        raise ValueError("Invalid quantity")
    try:
        d=Decimal(value)*factor
        if not d.is_finite() or not 0<=d<=9223372036854775807 or d!=d.to_integral_value():
            raise ValueError("Invalid or fractional minor-unit quantity")
        return int(d)
    except InvalidOperation as exc:
        raise ValueError("Invalid quantity") from exc

def snak_value(snak):
    if snak.get("snaktype")!="value":return None
    return snak.get("datavalue",{}).get("value")

def ref_count(statement):
    # A bare 'imported from Wikimedia' or retrieval date is not a citation.
    count=0
    for ref in statement.get("references",[]):
        snaks=ref.get("snaks",{})
        if any(isinstance(snak_value(s),str) and snak_value(s).startswith(("http://","https://")) for s in snaks.get("P854",[])) or any(isinstance(snak_value(s),dict) and qid(snak_value(s).get("id")) for s in snaks.get("P248",[])):
            count+=1
    return count

def parse_market(qualifiers):
    vals=[]
    for prop in ("P276","P1001"):
        for s in qualifiers.get(prop,[]):
            v=snak_value(s)
            if not isinstance(v,dict) or not qid(v.get("id")):return "unspecified"
            vals.append(v["id"])
    return MARKET.get(vals[0],"unspecified") if vals and len(set(vals))==1 else "unspecified"

def normalize_statement(film,prop,s):
    if s.get("rank") not in {"normal","preferred"}:
        return None
    refs=ref_count(s)
    if not 1<=refs<=1000:return None
    sid=s.get("id","")
    if not isinstance(sid,str) or not SID.fullmatch(sid) or not sid.startswith(film+"$"):return None
    main=s.get("mainsnak",{})
    if main.get("property")!=prop:return None
    value=snak_value(main)
    if not isinstance(value,dict) or main.get("datatype")!="quantity":return None
    unit=value.get("unit","").rsplit("/",1)[-1]
    code,factor=CURRENCY[unit]
    amount=minor(value["amount"],factor)
    low=high=None
    if "lowerBound" in value or "upperBound" in value:
        low=minor(value["lowerBound"],factor)
        high=minor(value["upperBound"],factor)
        if not low<=amount<=high:return None
        if low==high==amount:low=high=None
    qualifiers=s.get("qualifiers",{})
    props=sorted(qualifiers)
    if len(props)>40 or any(not re.fullmatch(r"P[1-9][0-9]{0,9}",p) for p in props):return None
    return dict(claim_id=sid,property=prop,currency=code,amount_minor=amount,
        lower_minor=low,upper_minor=high,market=parse_market(qualifiers) if prop=="P2142" else "unspecified",
        rank=s["rank"],reference_count=refs,qualifier_properties=props)

def normalize_entity(entity,expected):
    if entity.get("id")!=expected or entity.get("missing") is not None:
        return None
    revision=entity.get("lastrevid")
    if type(revision)!=int or revision<=0:raise ValueError("Missing source revision")
    claims=entity.get("claims")
    if not isinstance(claims,dict):raise ValueError("Incomplete entity response")
    result=[]
    for prop in ("P2130","P2142"):
        rows=claims.get(prop,[])
        if not isinstance(rows,list):raise ValueError("Incomplete statement response")
        for s in rows:
            try:
                c=normalize_statement(expected,prop,s)
            except (ValueError,KeyError,TypeError,AttributeError,ArithmeticError):
                c=None
            if c is not None:result.append(c)
    if len(result)>100 or len({x["claim_id"] for x in result})!=len(result):
        raise ValueError("Excessive or duplicate claim records; no partial snapshot made")
    return {"qid":expected,"source_revision":revision,"claims":result}

def provider_ids(data):
    out=set()
    for row in data["results"]["bindings"]:
        q=row["film"]["value"].rsplit("/",1)[-1]
        if qid(q):out.add(q)
    return out

def main():
    base=check_url(os.environ["API_BASE_URL"].rstrip("/"))
    admin=os.environ["ADMIN_TOKEN"]
    contact=os.environ.get("WIKIDATA_CONTACT","").strip()
    if len(admin)<32 or not contact or any(c in contact for c in "\r\n"):raise ValueError("Missing credentials/contact")
    hdr={"X-Admin-Token":admin,"Content-Type":"application/json"}
    source_headers={"User-Agent":"TollyPulseHistoricalFinance/1.0 ("+contact+")"}
    print("Starting: source film lookup",flush=True)
    data=request_json(ENDPOINT+"?"+urlencode({"query":QUERY,"format":"json"}),headers=source_headers,maximum=8_000_000,timeout=100)
    discovered=provider_ids(data)
    prev=request_json(base+"/v1/admin/wikidata-finance/ids",headers=hdr,maximum=1_500_000,timeout=90)
    old=prev["qids"]
    if not isinstance(old,list) or any(not qid(x) for x in old):raise ValueError("Unexpected tracked IDs")
    ids=sorted(discovered|set(old))
    if not ids:raise RuntimeError("No source records found; check Wikidata query")
    print(f"Financial film candidates: {len(discovered)}; previously observed: {len(old)}",flush=True)
    totals={k:0 for k in ("matched_movies","new_snapshots","unlinked_movies","replayed")}
    claims_seen=0
    for i in range(0,len(ids),LIMIT):
        batch=ids[i:i+LIMIT]
        data=request_json(ENTITY_API+"?"+urlencode({"action":"wbgetentities","ids":"|".join(batch),"props":"info|claims","format":"json","maxlag":5}),headers=source_headers,maximum=25_000_000,timeout=100)
        if data.get("error") or not isinstance(data.get("entities"),dict):raise RuntimeError("Wikidata entity request failed; no incomplete snapshots submitted")
        films=[]
        for q in batch:
            if q not in data["entities"]:raise ValueError("Incomplete Wikidata entity batch")
            f=normalize_entity(data["entities"][q],q)
            if f is not None:
                films.append(f);claims_seen+=len(f["claims"])
        if films:
            response=request_json(base+"/v1/admin/wikidata-finance/import",body=json.dumps({"films":films},separators=(",",":")).encode(),headers=hdr,maximum=100_000,timeout=120)
            for k in totals:totals[k]+=int(response[k])
        print(f"Processed {min(i+LIMIT,len(ids))}/{len(ids)} candidates",flush=True)
        time.sleep(1)
    print("Referenced claims observed:",claims_seen,flush=True)
    print("Import counts:",totals,flush=True)
    if totals["matched_movies"]==0:raise RuntimeError("No candidate matched the registered catalogue; check the discovery workflow")

if __name__=="__main__":
    main()
