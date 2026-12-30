"""Load the included real, source-referenced Reality pilot catalogue and reported claims.
No actual historical or live seat sales are fabricated. Replays are idempotent.
Requires deployed API version 4/schema 5 and configured admin credentials.
"""
from pathlib import Path
import json
from feed_client import upload
DATA=Path(__file__).resolve().parents[1]/"data/reality"
def main():
    for route,filename in [
        ("import-catalog","01-catalog.json"),
        ("import-profiles","02-credits.json"),
        ("import-profiles","03-story.json"),
        ("import-commercial","04-commercial.json"),
        ("import-commercial","05-distributor.json"),
        ("import-published","06-collections.json")]:
        print(filename,upload(route,json.loads((DATA/filename).read_text(encoding="utf-8"))))
if __name__=="__main__":main()
