"""Import a local authorized JSON report or reviewed archive catalogue."""
import argparse,json
from pathlib import Path
from feed_client import upload,MAX_BYTES

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path)
    p.add_argument("--kind",choices=["observations","catalog","published","profiles","commercial","discovery"],default="observations")
    args=p.parse_args()
    if args.report.stat().st_size>MAX_BYTES: p.error("Report exceeds 1.5 MB")
    routes={"observations":"import","catalog":"import-catalog","published":"import-published","profiles":"import-profiles","commercial":"import-commercial","discovery":"discover"}
    print(json.dumps(upload(routes[args.kind],json.loads(args.report.read_text(encoding="utf-8"))),indent=2))
if __name__=="__main__":
    main()
