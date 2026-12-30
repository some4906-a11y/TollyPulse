import copy,json,os,unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.config import Settings
from app.main import create_app
from app.profiles import CommercialBatch
from app.service import IST
ROOT=Path(__file__).resolve().parents[3]
def read(path):return json.loads((ROOT/path).read_text())
class FinalVerdictValidationTests(unittest.TestCase):
    def test_final_needs_run_end_and_source(self):
        raw=read("examples/final-verdict.example.json")
        self.assertTrue(CommercialBatch.model_validate(raw).reports[0].is_final)
        for change in [{"run_ended_on":None},{"verdict":"pending"},{"scope":"territory","scope_code":"NIZAM"},{"quality":"published_unverified"},{"published_on":None}]:
            x=copy.deepcopy(raw);x["reports"][0].update(change)
            with self.assertRaises(ValidationError):CommercialBatch.model_validate(x)
@unittest.skipUnless(os.getenv("BOXOFFICE_RUN_INTEGRATION")=="1","disposable database test not enabled")
class AutomaticLifecycleTests(unittest.TestCase):
    def test_discovery_multiple_films_periods_archive_and_reopen(self):
        nonce=uuid4().hex;slug="auto-"+nonce;other="auto-other-"+nonce;secret="test-secret-"+nonce
        cfg=Settings(os.getenv("TEST_DB_HOST","127.0.0.1"),int(os.getenv("TEST_DB_PORT","5432")),os.getenv("TEST_DB_NAME","boxoffice"),"boxoffice_api",os.environ["TEST_APP_PASSWORD"],os.getenv("TEST_REDIS_URL","redis://127.0.0.1:6399/0"),secret,"test",(),4,15,"boxoffice_ingest",os.environ["TEST_INGEST_PASSWORD"])
        hdr={"X-Admin-Token":secret}
        now=datetime.now(timezone.utc);today=now.astimezone(IST).date()
        release=today-timedelta(days=20)
        data=read("examples/discovery.example.json");data["source"]["code"]="discovery-"+nonce
        origin=data["films"][0];origin.update(slug=slug,title="Automatic Test Film",release_year=release.year,india_release_date=None,external_movie_id="auto-film",discovery_key="auto-film-1")
        second={**origin,"slug":other,"title":"Second Auto Test","external_movie_id":"second","discovery_key":"second-1","release_year":(today+timedelta(days=2)).year,"india_release_date":(today+timedelta(days=2)).isoformat()}
        data["films"].append(second)
        cutoff=lambda:{"as_of":datetime.now(timezone.utc).isoformat()}
        with TestClient(create_app(cfg)) as c:
            self.assertEqual(c.post("/v1/admin/discover",json=data).status_code,401)
            r=c.post("/v1/admin/discover",json=data,headers=hdr);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["inserted_movies"],2)
            self.assertEqual(c.post("/v1/admin/discover",json=data,headers=hdr).json()["inserted_movies"],0)
            r=c.get("/v1/movies",params={**cutoff(),"search":other,"tracking_status":"upcoming"});self.assertEqual(len(r.json()["data"]),1)
            raw=read("examples/authorized-report.example.json");raw["source"]["code"]="shows-"+nonce
            a=raw["observations"][0];a["movie"].update(slug=slug,title="Automatic Test Film",version_title="Automatic Test Film",india_release_date=release.isoformat(),version_release_date=release.isoformat(),external_movie_id="film-1")
            a["market"]["venue_slug"]="venue-"+nonce
            start=datetime.combine(release,datetime.min.time(),tzinfo=IST)+timedelta(hours=12)
            a.update(starts_at=start.isoformat(),observed_at=(start-timedelta(minutes=15)).isoformat())
            b=copy.deepcopy(a);b["external_show_id"]+="2";b["external_snapshot_key"]+="2";start2=start+timedelta(days=7)
            b.update(starts_at=start2.isoformat(),observed_at=(start2-timedelta(minutes=15)).isoformat())
            raw["observations"].append(b)
            r=c.post("/v1/admin/import",json=raw,headers=hdr);self.assertEqual(r.status_code,200,r.text)
            duplicate=copy.deepcopy(raw);duplicate["source"]["code"]="secondary-"+nonce
            r=c.post("/v1/admin/import",json=duplicate,headers=hdr);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["secondary_source_skipped"],2)
            r=c.get(f"/v1/movies/{slug}",params=cutoff());self.assertEqual(r.json()["data"]["india_release_date"],release.isoformat());self.assertEqual(r.json()["data"]["tracking_status"],"awaiting_verdict")
            par={**cutoff(),"date_from":release.isoformat(),"date_to":today.isoformat()}
            r=c.get(f"/v1/movies/{slug}/periods",params={**par,"group_by":"week"});self.assertEqual(r.status_code,200,r.text)
            weeks=r.json()["data"];self.assertEqual([x["period_number"] for x in weeks],[1,2]);self.assertEqual(weeks[-1]["cumulative_gross_paise"],"1400000")
            for group in ["day","month"]:
                r=c.get(f"/v1/movies/{slug}/periods",params={**par,"group_by":group});self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["data"][-1]["cumulative_gross_paise"],"1400000")
            r=c.get(f"/v1/movies/{slug}/lifetime",params=cutoff());self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["data"][0]["gross_paise"],"1400000")
            # Separately sourced daily historical claims; same-source revision replaces prior
            # value for period sums, not the raw append-only claims.
            pub={"source":{"code":"trade-"+nonce,"name":"Synthetic trade","kind":"public_report","authorization_reference":"test"},
                 "reports":[]}
            for i in range(2):
                day=(release+timedelta(days=i)).isoformat()
                pub["reports"].append({"movie_slug":slug,"report_key":f"daily-{i}","source_url":"https://example.org/test","scope":"india","metric":"gross","currency_code":"INR","amount_minor":1000000,"period_kind":"daily","period_start":day,"period_end":day,"quality":"trade_estimate","published_on":today.isoformat()})
            revised={**pub["reports"][0],"report_key":"daily-revision","amount_minor":1500000}
            pub["reports"].append(revised)
            r=c.post("/v1/admin/import-published",json=pub,headers=hdr);self.assertEqual(r.status_code,200,r.text)
            r=c.get(f"/v1/movies/{slug}/reported-periods",params={**cutoff(),"group_by":"day"});self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(sum(int(x["amount_minor"]) for x in r.json()["data"]),2500000)
            r=c.get(f"/v1/movies/{slug}/reported-periods",params={**cutoff(),"group_by":"week"});self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(sum(int(x["amount_minor"]) for x in r.json()["data"]),2500000)
            verdict=read("examples/final-verdict.example.json");verdict["source"]["code"]="final-"+nonce
            verdict["reports"][0].update(movie_slug=slug,run_ended_on=(release+timedelta(days=7)).isoformat(),published_on=today.isoformat())
            r=c.post("/v1/admin/import-commercial",json=verdict,headers=hdr);self.assertEqual(r.status_code,200,r.text)
            m=c.get(f"/v1/movies/{slug}",params=cutoff()).json()["data"];self.assertEqual(m["tracking_status"],"archived");self.assertEqual(m["final_verdict"],"hit")
            r=c.get("/v1/movies",params={**cutoff(),"search":slug,"tracking_status":"archived"});self.assertEqual(len(r.json()["data"]),1)
            r=c.get(f"/v1/movies/{slug}/lifetime",params=cutoff());self.assertEqual(r.json()["data"][0]["gross_paise"],"1400000")
            # A later registered screening reopens the film without deleting past data.
            rr=copy.deepcopy(raw);x=rr["observations"][0];rr["observations"]=[x]
            x["external_show_id"]+="-rerelease";x["external_snapshot_key"]+="-rerelease"
            x.update(starts_at=(now+timedelta(hours=2)).isoformat(),observed_at=(now-timedelta(seconds=1)).isoformat())
            r=c.post("/v1/admin/import",json=rr,headers=hdr);self.assertEqual(r.status_code,200,r.text)
            m=c.get(f"/v1/movies/{slug}",params=cutoff()).json()["data"];self.assertEqual(m["tracking_status"],"tracking")
