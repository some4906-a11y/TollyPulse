import copy,json,os,unittest
from datetime import datetime,timezone,date
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.archive import CatalogBatch,PublishedBatch
from app.config import Settings
from app.main import create_app
from app.profiles import ProfileBatch,CommercialBatch
DATA=Path(__file__).resolve().parents[3]/"data/reality"
def read(name):return json.loads((DATA/name).read_text())
class ProfileTests(unittest.TestCase):
    def test_pilot_source_files_validate(self):
        self.assertEqual(CatalogBatch.model_validate(read("01-catalog.json")).movies[0].slug,"reality-2026")
        for name in ["02-credits.json","03-story.json"]:ProfileBatch.model_validate(read(name))
        for name in ["04-commercial.json","05-distributor.json"]:CommercialBatch.model_validate(read(name))
        PublishedBatch.model_validate(read("06-collections.json"))

    def test_invalid_commercial_assertions(self):
        raw=read("04-commercial.json")
        for edits in [{"scope":"india"},{"metric":"verdict","verdict":"hit"},{"amount_high_minor":1},{"rights_type":"sale_price"},{"amount_minor":-1}]:
            bad=copy.deepcopy(raw);bad["reports"][0].update(edits)
            with self.assertRaises(ValidationError):CommercialBatch.model_validate(bad)
        bad=read("02-credits.json");bad["profiles"][0]["cast_names"]=["Actor","actor"]
        with self.assertRaises(ValidationError):ProfileBatch.model_validate(bad)

@unittest.skipUnless(os.getenv("BOXOFFICE_RUN_INTEGRATION")=="1","disposable database test not enabled")
class ProfileIntegrationTests(unittest.TestCase):
    def test_profile_commercial_and_gross_separate(self):
        nonce=uuid4().hex;slug="profile-test-"+nonce;secret="test-secret-"+nonce
        cfg=Settings(os.getenv("TEST_DB_HOST","127.0.0.1"),int(os.getenv("TEST_DB_PORT","5432")),os.getenv("TEST_DB_NAME","boxoffice"),"boxoffice_api",os.environ["TEST_APP_PASSWORD"],
            os.getenv("TEST_REDIS_URL","redis://127.0.0.1:6399/0"),secret,"test",(),4,15,"boxoffice_ingest",os.environ["TEST_INGEST_PASSWORD"])
        header={"X-Admin-Token":secret}
        cutoff=lambda:{"as_of":datetime.now(timezone.utc).isoformat()}
        catalog=read("01-catalog.json");catalog["movies"][0]["slug"]=slug;catalog["movies"][0]["title"]="Synthetic profile"
        profile=read("02-credits.json");profile["source"]["code"]="profile-"+nonce;profile["profiles"][0]["movie_slug"]=slug
        commercial=read("04-commercial.json");commercial["source"]["code"]="commercial-"+nonce
        published=read("06-collections.json");published["source"]["code"]="published-"+nonce
        for batch in [commercial,published]:
            for report in batch["reports"]:
                report["movie_slug"]=slug
                report["published_on"]=None
        with TestClient(create_app(cfg)) as c:
            self.assertEqual(c.post("/v1/admin/import-catalog",json=catalog,headers=header).status_code,200)
            self.assertEqual(c.post("/v1/admin/import-profiles",json=profile).status_code,401)
            r=c.post("/v1/admin/import-profiles",json=profile,headers=header);self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(c.post("/v1/admin/import-profiles",json=profile,headers=header).json()["replayed"],1)
            r=c.get(f"/v1/movies/{slug}/profile",params=cutoff());self.assertEqual(r.status_code,200,r.text)
            self.assertIn("Kiran Abbavaram",r.json()["data"][0]["cast_names"])
            r=c.post("/v1/admin/import-commercial",json=commercial,headers=header);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["inserted"],6)
            self.assertEqual(c.post("/v1/admin/import-commercial",json=commercial,headers=header).json()["replayed"],6)
            bad=copy.deepcopy(commercial);bad["reports"][0]["amount_minor"]+=1
            self.assertEqual(c.post("/v1/admin/import-commercial",json=bad,headers=header).status_code,409)
            r=c.get(f"/v1/movies/{slug}/commercial",params={**cutoff(),"metric":"total_budget"});self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["data"][0]["amount_minor"],"35000000000")
            r=c.get(f"/v1/movies/{slug}/commercial",params={**cutoff(),"metric":"theatrical_rights"})
            self.assertEqual(len(r.json()["data"]),4);self.assertIn("17500000000",[x["amount_high_minor"] for x in r.json()["data"]])
            r=c.post("/v1/admin/import-published",json=published,headers=header);self.assertEqual(r.status_code,200,r.text)
            r=c.get(f"/v1/movies/{slug}/worldwide-gross-reports",params=cutoff());self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["data"][0]["amount_minor"],"28150000000")
            r=c.get(f"/v1/movies/{slug}/commercial",params={**cutoff(),"metric":"verdict"});self.assertEqual(r.json()["data"],[])
            verdict=copy.deepcopy(commercial);verdict["reports"]=[{"movie_slug":slug,"report_key":"test-verdict","source_url":"https://example.org/test-verdict","metric":"verdict","scope":"worldwide","verdict":"hit","quality":"trade_estimate"}]
            r=c.post("/v1/admin/import-commercial",json=verdict,headers=header);self.assertEqual(r.status_code,200,r.text)
            r=c.get(f"/v1/movies/{slug}/commercial",params={**cutoff(),"metric":"verdict"});self.assertEqual(r.json()["data"][0]["verdict"],"hit")
