"""Convert permitted, source-reviewed historical CSV rows into bounded API batches.
Default exports JSON for review; --upload imports the same normalized rows. All
amount_minor values are integer currency minor units, not rupees or crores.
"""
import argparse,csv,json
from pathlib import Path
from feed_client import upload
REQUIRED={"movie_slug","report_key","source_url","scope","metric","currency_code","amount_minor","period_kind","quality"}
OPTIONAL={"scope_code","language_code","period_start","period_end","published_on","notes"}
def records(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f)
        fields=set(reader.fieldnames or [])
        if not REQUIRED<=fields or fields-(REQUIRED|OPTIONAL):raise ValueError("CSV columns must match examples/published-collections.template.csv")
        for i,row in enumerate(reader,2):
            if None in row or any(row.get(k) is None for k in REQUIRED):raise ValueError(f"Malformed row {i}")
            result={k:v.strip() for k,v in row.items() if v is not None and v.strip()}
            if not REQUIRED<=set(result):raise ValueError(f"Missing required field on row {i}")
            val=result["amount_minor"]
            if not val.isascii() or not val.isdigit():raise ValueError(f"Invalid integer amount_minor on row {i}")
            result["amount_minor"]=int(val)
            yield result
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv",type=Path);p.add_argument("--source",type=Path,required=True,help="JSON Source descriptor for all rows")
    p.add_argument("--output",type=Path,default=Path("published-export"));p.add_argument("--upload",action="store_true")
    args=p.parse_args()
    source=json.loads(args.source.read_text(encoding="utf-8"));rows=list(records(args.csv))
    if not rows:p.error("No report rows")
    if not args.upload:
        args.output.mkdir(parents=True,exist_ok=True)
        if any(args.output.glob("published-*.json")):p.error("Choose an empty export directory")
    for i in range(0,len(rows),100):
        batch=dict(source=source,reports=rows[i:i+100])
        if args.upload:print(upload("import-published",batch))
        else:(args.output/f"published-{i//100+1:04d}.json").write_text(json.dumps(batch,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Processed {len(rows)} report rows")
if __name__=="__main__":main()
