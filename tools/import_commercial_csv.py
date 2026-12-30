"""Import reviewed budget, rights and verdict claims in batches; no derived verdicts."""
import argparse,csv,json
from pathlib import Path
from feed_client import upload
REQUIRED={"movie_slug","report_key","source_url","metric","scope","quality"}
OPTIONAL={"scope_code","currency_code","amount_minor","amount_high_minor","rights_type","distributor","verdict","published_on","notes","is_final","run_ended_on"}
def records(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f);fields=set(reader.fieldnames or [])
        if not REQUIRED<=fields or fields-(REQUIRED|OPTIONAL):raise ValueError("Wrong CSV columns; use the commercial template")
        for i,row in enumerate(reader,2):
            if None in row or any(row.get(k) is None for k in REQUIRED):raise ValueError(f"Malformed row {i}")
            r={k:v.strip() for k,v in row.items() if v is not None and v.strip()}
            if not REQUIRED<=set(r):raise ValueError(f"Required field missing on row {i}")
            for k in ("amount_minor","amount_high_minor"):
                if k in r:
                    if not r[k].isascii() or not r[k].isdigit():raise ValueError(f"Use integer minor amount on row {i}")
                    r[k]=int(r[k])
            if "is_final" in r:
                if r["is_final"].lower() not in {"true","false"}:raise ValueError(f"Invalid is_final on row {i}")
                r["is_final"]=r["is_final"].lower()=="true"
            yield r
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv",type=Path);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--output",type=Path,default=Path("commercial-export"));p.add_argument("--upload",action="store_true")
    args=p.parse_args()
    source=json.loads(args.source.read_text(encoding="utf-8"));rows=list(records(args.csv))
    if not rows:p.error("No rows")
    if not args.upload:
        args.output.mkdir(parents=True,exist_ok=True)
        if any(args.output.glob("commercial-*.json")):p.error("Choose empty export folder")
    for i in range(0,len(rows),100):
        batch={"source":source,"reports":rows[i:i+100]}
        if args.upload:print(upload("import-commercial",batch))
        else:(args.output/f"commercial-{i//100+1:04d}.json").write_text(json.dumps(batch,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Processed {len(rows)} reviewed claims")
if __name__=="__main__":main()
