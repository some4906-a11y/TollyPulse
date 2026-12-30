from datetime import datetime,timedelta,timezone
from pathlib import Path
from uuid import uuid4
import copy,json,os,unittest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.archive import PublishedBatch
from app.ingestion import ImportBatch
from app.config import Settings
from app.main import create_app
from app.service import IST

EXAMPLES=Path(__file__).resolve().parents[3]/"examples"
def sample(name):return json.loads((EXAMPLES/name).read_text())

class ArchiveValidationTests(unittest.TestCase):
    def test_report_invalid_territory_period_and_evidence(self):
        raw=sample("published-collections.example.json")
        self.assertEqual(len(PublishedBatch.model_validate(raw).reports),3)
        for edits in [{"scope_code":"NIZAM"},{"source_url":"http://example.org/"},{"period_kind":"daily"},{"amount_minor":-1}]:
            bad=copy.deepcopy(raw);bad["reports"][0].update(edits)
            with self.assertRaises(ValidationError):PublishedBatch.model_validate(bad)

    def test_availability_rejects_paid_claims(self):
        raw=sample("availability-only.example.json")
        self.assertEqual(ImportBatch.model_validate(raw).observations[0].observation_kind,"availability_only")
        raw["observations"][0]["tiers"][0]["booked_seats"]=1
        with self.assertRaises(ValidationError):ImportBatch.model_validate(raw)

@unittest.skipUnless(os.getenv("BOXOFFICE_RUN_INTEGRATION")=="1","disposable database test not enabled")
class HybridDBTests(unittest.TestCase):
    def test_report_and_observation_isolation(self):
        nonce=uuid4().hex
        secret="test-secret-"+nonce
        cfg=Settings(os.getenv("TEST_DB_HOST","127.0.0.1"),int(os.getenv("TEST_DB_PORT","5432")),
            os.getenv("TEST_DB_NAME","boxoffice"),"boxoffice_api",os.environ["TEST_APP_PASSWORD"],
            os.getenv("TEST_REDIS_URL","redis://127.0.0.1:6399/0"),secret,"test-operator",(),4,15,
            "boxoffice_ingest",os.environ["TEST_INGEST_PASSWORD"])
        hdr={"X-Admin-Token":secret}
        slug="historic-"+nonce
        catalog=sample("catalog.example.json");catalog["movies"][0]["slug"]=slug
        reports=sample("published-collections.example.json");reports["source"]["code"]="reports-"+nonce
        for r in reports["reports"]:r["movie_slug"]=slug
        cutoff=lambda:datetime.now(timezone.utc).isoformat()
        with TestClient(create_app(cfg)) as c:
            self.assertEqual(c.post("/v1/admin/import-catalog",json=catalog).status_code,401)
            resp=c.post("/v1/admin/import-catalog",headers=hdr,json=catalog);self.assertEqual(resp.status_code,200,resp.text)
            self.assertEqual(resp.json()["inserted_movies"],1)
            self.assertEqual(c.post("/v1/admin/import-catalog",headers=hdr,json=catalog).json()["replayed_movies"],1)
            resp=c.get("/v1/movies",params={"search":slug,"year":1960,"as_of":cutoff()})
            self.assertEqual(resp.status_code,200,resp.text);self.assertEqual(len(resp.json()["data"]),1)
            self.assertIsNone(resp.json()["data"][0]["india_release_date"])
            resp=c.post("/v1/admin/import-published",headers=hdr,json=reports);self.assertEqual(resp.status_code,200,resp.text)
            self.assertEqual(resp.json()["inserted_reports"],3)
            self.assertEqual(c.post("/v1/admin/import-published",headers=hdr,json=reports).json()["replayed_reports"],3)
            bad=copy.deepcopy(reports);bad["reports"][0]["amount_minor"]+=1
            self.assertEqual(c.post("/v1/admin/import-published",headers=hdr,json=bad).status_code,409)
            resp=c.get("/v1/reported-collections",params={"movie_slug":slug,"scope":"worldwide","as_of":cutoff()})
            self.assertEqual(resp.status_code,200,resp.text);self.assertEqual(resp.json()["data"][0]["amount_minor"],"1500000000")
            self.assertEqual(resp.json()["currency"],"per_record")
            resp=c.get("/v1/reported-collections",params={"movie_slug":slug,"scope":"territory","scope_code":"NIZAM","as_of":cutoff()})
            self.assertEqual(resp.json()["data"][0]["metric"],"distributor_share")
            resp=c.get("/v1/reported-collections",params={"movie_slug":slug,"scope":"country","as_of":cutoff()})
            self.assertEqual(resp.json()["data"][0]["currency_code"],"USD")
            resp=c.get("/v1/movies/"+slug+"/totals",params={"date_from":"1960-01-01","date_to":"1960-12-31","as_of":cutoff()})
            self.assertEqual(resp.status_code,200,resp.text);self.assertIsNone(resp.json()["data"][0]["gross_paise"])
            # Confirmed and availability-only observations may coexist; occupancy is based solely on the known bookings.
            raw=sample("authorized-report.example.json");raw["source"]["code"]="hybrid-"+nonce
            a=raw["observations"][0];a["movie"]["slug"]="hybrid-"+nonce;a["market"]["venue_slug"]="hybrid-"+nonce
            now=datetime.now(timezone.utc);starts=(now+timedelta(days=1)).replace(hour=5)
            day=starts.astimezone(IST).date().isoformat()
            a["starts_at"]=starts.isoformat();a["observed_at"]=(now-timedelta(seconds=1)).isoformat()
            a["movie"]["india_release_date"]=day;a["movie"]["version_release_date"]=day
            b=copy.deepcopy(a);b["external_show_id"]+="x";b["starts_at"]=(starts+timedelta(hours=1)).isoformat()
            b["observation_kind"]="availability_only"
            for t in b["tiers"]:t["booked_seats"]=0;t.pop("actual_gross_paise",None);t.pop("actual_net_paise",None)
            raw["observations"].append(b)
            resp=c.post("/v1/admin/import",headers=hdr,json=raw);self.assertEqual(resp.status_code,200,resp.text)
            p={"as_of":cutoff(),"date_from":day,"date_to":day}
            resp=c.get("/v1/movies/"+a["movie"]["slug"]+"/totals",params=p)
            self.assertEqual(resp.status_code,200,resp.text);total=resp.json()["data"][0]
            self.assertEqual(total["gross_paise"],"700000")
            self.assertEqual(total["availability_only_shows"],1)
            self.assertEqual(total["booking_observed_shows"],1)
            self.assertEqual(total["occupancy_inventory_seats"],a["inventory_seats"])
            resp=c.get("/v1/movies/"+a["movie"]["slug"]+"/shows",params=p)
            unknown=next(row for row in resp.json()["data"] if row["booked_seats"] is None)
            self.assertIsNone(unknown["gross_paise"])
            snap=c.get("/v1/shows/"+unknown["show_id"]+"/snapshot",params={"as_of":cutoff()})
            self.assertEqual(snap.status_code,200,snap.text)
            self.assertEqual(snap.json()["data"]["observation_kind"],"availability_only")
            self.assertTrue(all(t["booked_seats"] is None for t in snap.json()["data"]["tiers"]))
