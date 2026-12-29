from datetime import datetime,timedelta,timezone
from pathlib import Path
from uuid import uuid4
import copy
import json
import os
import unittest

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.ingestion import ImportBatch
from app.main import create_app

EXAMPLE=Path(__file__).resolve().parents[3]/"examples/authorized-report.example.json"

class ImportValidationTests(unittest.TestCase):
    def test_inventory_and_money_validation(self):
        raw=json.loads(EXAMPLE.read_text())
        self.assertEqual(len(ImportBatch.model_validate(raw).observations),1)
        bad=copy.deepcopy(raw)
        bad["observations"][0]["tiers"][0]["booked_seats"]=1000
        with self.assertRaises(ValidationError):
            ImportBatch.model_validate(bad)
        bad=copy.deepcopy(raw)
        bad["observations"][0]["inventory_seats"]=99
        with self.assertRaises(ValidationError):
            ImportBatch.model_validate(bad)

@unittest.skipUnless(os.getenv("BOXOFFICE_RUN_INTEGRATION")=="1","disposable database test not enabled")
class ImportIntegrationTests(unittest.TestCase):
    def test_import_replay_conflict_and_status(self):
        nonce=uuid4().hex
        data=json.loads(EXAMPLE.read_text())
        data["source"]["code"]="import-"+nonce
        ob=data["observations"][0]
        ob["movie"]["slug"]="import-"+nonce
        ob["market"]["venue_slug"]="import-"+nonce
        now=datetime.now(timezone.utc)
        ob["starts_at"]=(now+timedelta(hours=1)).isoformat()
        ob["observed_at"]=(now-timedelta(seconds=1)).isoformat()
        secret="test-secret-"+nonce
        cfg=Settings(os.getenv("TEST_DB_HOST","127.0.0.1"),int(os.getenv("TEST_DB_PORT","5432")),
            os.getenv("TEST_DB_NAME","boxoffice"),"boxoffice_api",os.environ["TEST_APP_PASSWORD"],
            os.getenv("TEST_REDIS_URL","redis://127.0.0.1:6399/0"),secret,"test-operator",(),4,15,
            "boxoffice_ingest",os.environ["TEST_INGEST_PASSWORD"])
        with TestClient(create_app(cfg)) as c:
            hdr={"X-Admin-Token":secret}
            self.assertEqual(c.post("/v1/admin/import",json=data).status_code,401)
            r=c.post("/v1/admin/import",json=data,headers=hdr)
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()["inserted_snapshots"],1)
            show_id=int(r.json()["show_ids"][0])
            r=c.post("/v1/admin/import",json=data,headers=hdr)
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()["replayed_snapshots"],1)
            bad=copy.deepcopy(data)
            bad["observations"][0]["tiers"][0]["booked_seats"]=29
            self.assertEqual(c.post("/v1/admin/import",json=bad,headers=hdr).status_code,409)
            r=c.get(f"/v1/shows/{show_id}/snapshot",params={"as_of":datetime.now(timezone.utc).isoformat()})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()["data"]["tiers"][1]["tier_key"],"standard")
            body={"request_id":str(uuid4()),"show_id":show_id,"status":"cancelled","reason":"Synthetic cancellation"}
            r=c.post("/v1/admin/show-status",json=body,headers=hdr)
            self.assertEqual(r.status_code,200,r.text)
            replay=c.post("/v1/admin/show-status",json=body,headers=hdr)
            self.assertEqual(replay.json()["id"],r.json()["id"])
            r=c.get(f"/v1/shows/{show_id}/snapshot",params={"as_of":datetime.now(timezone.utc).isoformat()})
            self.assertEqual(r.json()["data"]["status"],"cancelled")
            r=c.get("/v1/admin/show-status",params={"show_id":show_id},headers=hdr)
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(len(r.json()["data"]),1)
            self.assertTrue(c.get("/health/ready").json()["ingestion_enabled"])
