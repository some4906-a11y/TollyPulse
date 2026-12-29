"""Run against a DISPOSABLE, migrated database; inserts permanent synthetic facts.

Set BOXOFFICE_RUN_INTEGRATION=1 and the TEST_* parameters shown in README.
Never run this test against a production database.
"""
import asyncio
from datetime import datetime, timedelta, timezone
import os
import unittest
from uuid import uuid4

import asyncpg
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.service import IST


@unittest.skipUnless(os.getenv("BOXOFFICE_RUN_INTEGRATION") == "1", "disposable database test not enabled")
class APIDatabaseTests(unittest.TestCase):
    def test_full_read_and_admin_flow(self):
        host = os.getenv("TEST_DB_HOST", "127.0.0.1")
        port = int(os.getenv("TEST_DB_PORT", "5432"))
        name = os.getenv("TEST_DB_NAME", "boxoffice")
        nonce = uuid4().hex
        slug = "api-test-" + nonce
        secret = "test-secret-" + nonce
        now = datetime.now(timezone.utc)
        starts = now-timedelta(hours=1)
        day = starts.astimezone(IST).date()
        future = starts+timedelta(days=2)
        future_day = future.astimezone(IST).date()

        async def fixture():
            db = await asyncpg.connect(host=host,port=port,database=name,user="postgres",
                                       password=os.getenv("TEST_OWNER_PASSWORD",""))
            try:
                async with db.transaction():
                    city = await db.fetchval("SELECT id FROM boxoffice.cities WHERE state_code='AP' AND slug='visakhapatnam'")
                    venue = await db.fetchval("""INSERT INTO boxoffice.venues
                      (city_id,state_code,territory_code,name,slug,kind)
                      VALUES($1,'AP','ANDHRA','API Fixture',$2,'single_screen') RETURNING id""",city,slug)
                    screen = await db.fetchval("INSERT INTO boxoffice.screens(venue_id,name) VALUES($1,'Screen 1') RETURNING id",venue)
                    source = await db.fetchval("""INSERT INTO boxoffice.data_sources(code,name,kind,authorization_reference)
                      VALUES($1,'API fixture','manual','synthetic') RETURNING id""",slug)
                    movie = await db.fetchval("""INSERT INTO boxoffice.movies(slug,title,india_release_date)
                      VALUES($1,'API fixture movie',$2) RETURNING id""",slug,day)
                    te = await db.fetchval("""INSERT INTO boxoffice.movie_versions(movie_id,language_code,title)
                      VALUES($1,'te','API fixture Telugu') RETURNING id""",movie)
                    hi = await db.fetchval("""INSERT INTO boxoffice.movie_versions(movie_id,language_code,title)
                      VALUES($1,'hi','API fixture Hindi') RETURNING id""",movie)
                    async def insert_show(version, lang, start, booked):
                        show = await db.fetchval("""INSERT INTO boxoffice.shows
                          (version_id,movie_id,language_code,screen_id,venue_id,city_id,state_code,territory_code,primary_source_id,starts_at)
                          VALUES($1,$2,$3,$4,$5,$6,'AP','ANDHRA',$7,$8) RETURNING id""",
                          version,movie,lang,screen,venue,city,source,start)
                        snap = await db.fetchval("""INSERT INTO boxoffice.show_snapshots
                          (show_id,source_id,external_snapshot_key,observed_at,inventory_seats)
                           VALUES($1,$2,'snapshot-1',$3,100) RETURNING id""",show,source,now)
                        await db.execute("""INSERT INTO boxoffice.snapshot_tiers
                          (snapshot_id,tier_key,tier_name,total_seats,booked_seats,available_seats,quoted_price_paise,gst_bps)
                          VALUES($1,'a','A',100,$2,$3,12345,1800)""",snap,booked,100-booked)
                        return show
                    show = await insert_show(te,"te",starts,20)
                    next_show = await insert_show(hi,"hi",future,10)
                return show,next_show,venue
            finally:
                await db.close()
        show,next_show,venue = asyncio.run(fixture())

        cfg = Settings(host,port,name,"boxoffice_api",os.environ["TEST_APP_PASSWORD"],
                       os.getenv("TEST_REDIS_URL","redis://127.0.0.1:6399/0"),secret,"test-operator",(),4,15)
        with TestClient(create_app(cfg)) as client:
            cutoff = datetime.now(timezone.utc).isoformat()
            params = dict(date_from=str(day),date_to=str(future_day),as_of=cutoff)
            movie = client.get(f"/v1/movies/{slug}",params={"as_of":cutoff})
            self.assertEqual(movie.status_code,200,movie.text)
            self.assertEqual(len(movie.json()["data"]["versions"]),2)
            daily = client.get(f"/v1/movies/{slug}/daily",params=params)
            self.assertEqual(daily.status_code,200,daily.text)
            self.assertEqual([row["gross_paise"] for row in daily.json()["data"]],["246900","123450"])
            breakdown = client.get(f"/v1/movies/{slug}/breakdown",params={**params,"group_by":"language"})
            self.assertEqual(breakdown.status_code,200,breakdown.text)
            self.assertEqual({row["key"] for row in breakdown.json()["data"]},{"te","hi"})
            totals = client.get(f"/v1/movies/{slug}/totals",params=params)
            self.assertEqual(totals.status_code,200,totals.text)
            self.assertEqual(totals.json()["data"][0]["gross_paise"],"370350")
            self.assertEqual(totals.json()["data"][0]["occupancy_pct"],15.0)
            show_rows=client.get(f"/v1/movies/{slug}/shows",params=params)
            self.assertEqual(show_rows.status_code,200,show_rows.text)
            self.assertEqual(len(show_rows.json()["data"]),2)
            raw = client.get(f"/v1/shows/{show}/snapshot",params={"as_of":cutoff})
            self.assertEqual(raw.status_code,200,raw.text)
            self.assertEqual(raw.json()["data"]["tiers"][0]["quoted_price_paise"],"12345")
            movie_advance = client.get(f"/v1/movies/{slug}/advance",params=params)
            self.assertEqual(movie_advance.status_code,200,movie_advance.text)
            self.assertEqual([r["gross_paise"] for r in movie_advance.json()["data"]],["123450"])
            advance = client.get("/v1/leaderboards/advance",params=params)
            self.assertEqual(advance.status_code,200,advance.text)
            entry = next(row for row in advance.json()["data"] if row["movie_slug"]==slug)
            self.assertEqual(entry["gross_paise"],"123450")
            dashboard = client.get("/v1/dashboard",params={"day":str(day),"as_of":cutoff})
            self.assertEqual(dashboard.status_code,200,dashboard.text)
            self.assertEqual(client.get("/v1/coverage",params={"tier":2}).status_code,200)
            self.assertEqual(client.get("/health/ready").status_code,200)
            headers={"X-Admin-Token":secret}
            rule={"request_id":str(uuid4()),"venue_id":venue,"valid_from":str(day),"valid_to":str(day),
                  "multiplier":"1.500","reason":"API fixture walkup"}
            self.assertEqual(client.post("/v1/admin/walkup-rules",json=rule).status_code,401)
            result=client.post("/v1/admin/walkup-rules",json=rule,headers=headers)
            self.assertEqual(result.status_code,200,result.text)
            result2=client.post("/v1/admin/walkup-rules",json=rule,headers=headers)
            self.assertEqual(result.json()["id"],result2.json()["id"])
            self.assertEqual(client.post("/v1/admin/walkup-rules",json={**rule,"multiplier":"2"},headers=headers).status_code,409)
            override={"request_id":str(uuid4()),"show_id":show,"gross_paise":"500000",
                      "net_paise":"450000","reason":"API fixture override"}
            result=client.post("/v1/admin/show-overrides",json=override,headers=headers)
            self.assertEqual(result.status_code,200,result.text)
            denied=client.post("/v1/admin/show-overrides",json={**override,"request_id":str(uuid4()),"show_id":next_show},headers=headers)
            self.assertEqual(denied.status_code,422,denied.text)
            revised=client.get(f"/v1/movies/{slug}/daily",params={**params,"as_of":datetime.now(timezone.utc).isoformat()})
            self.assertEqual(revised.status_code,200,revised.text)
            self.assertEqual(revised.json()["data"][0]["gross_paise"],"500000")
            self.assertEqual(revised.json()["data"][0]["overridden_shows"],1)
            self.assertEqual(client.get("/v1/admin/show-overrides",params={"show_id":show},headers=headers).status_code,200)
            live = client.get("/v1/movies",params={"search":slug})
            self.assertEqual(live.status_code,200,live.text)
            if os.getenv("TEST_REDIS_URL"):
                import hashlib, json
                from redis import Redis
                r = Redis.from_url(os.environ["TEST_REDIS_URL"],decode_responses=True)
                cache_args = dict(as_of=live.json()["as_of"],search=slug,limit=50,offset=0,year=None,tracking_status=None)
                cache_key = "boxoffice:v5:movies:" + hashlib.sha256(
                    json.dumps(cache_args,sort_keys=True,separators=(",",":")).encode()).hexdigest()
                self.assertEqual(json.loads(r.get(cache_key)),live.json())
                self.assertGreater(r.ttl(cache_key),0)
                r.close()


if __name__=="__main__":
    unittest.main()
