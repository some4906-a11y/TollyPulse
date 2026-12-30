"""Offline source normalization and ingestion regression tests."""
import copy,json,sys,unittest
from pathlib import Path
from contextlib import asynccontextmanager
from pydantic import ValidationError
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from wikidata_finance import normalize_entity,minor,provider_ids
from app.historical_finance import Batch,import_batch,movie_claims
from app.ingestion import Conflict

Q="Q12345"
def snak(prop,value,datatype="wikibase-item"):
    return {"snaktype":"value","property":prop,"datatype":datatype,"datavalue":{"value":value}}
def sample():
    budget={"id":Q+"$12345678-1234-1234-1234-123456789abc","rank":"normal",
        "mainsnak":snak("P2130",{"amount":"+300000000","unit":"http://www.wikidata.org/entity/Q80524"},"quantity"),
        "references":[{"snaks":{"P854":[snak("P854","https://example.org/report","url")]}}]}
    gross=copy.deepcopy(budget);gross["id"]=Q+"$22345678-1234-1234-1234-123456789abc"
    gross["mainsnak"]["property"]="P2142";gross["mainsnak"]["datavalue"]["value"]["amount"]="+900000000"
    return {"id":Q,"lastrevid":100,"claims":{"P2130":[budget],"P2142":[gross]}}

class Normalize(unittest.TestCase):
    def test_claims_and_units(self):
        f=normalize_entity(sample(),Q)
        self.assertEqual(f["claims"][0]["amount_minor"],30000000000)
        self.assertEqual(f["claims"][1]["amount_minor"],90000000000)
        self.assertEqual(f["claims"][1]["market"],"unspecified")
        Batch.model_validate({"films":[f]})
    def test_market_and_rank(self):
        e=sample();gross=e["claims"]["P2142"][0]
        gross["qualifiers"]={"P1001":[snak("P1001",{"id":"Q2"})]}
        self.assertEqual(normalize_entity(e,Q)["claims"][1]["market"],"worldwide")
        gross["qualifiers"]["P276"]=[snak("P276",{"id":"Q668"})]
        self.assertEqual(normalize_entity(e,Q)["claims"][1]["market"],"unspecified")
        gross["rank"]="deprecated"
        self.assertEqual(len(normalize_entity(e,Q)["claims"]),1)
    def test_references_and_bounds(self):
        e=sample();e["claims"]["P2130"][0]["references"]=[{"snaks":{"P143":[snak("P143",{"id":"Q328"})]}}]
        value=e["claims"]["P2142"][0]["mainsnak"]["datavalue"]["value"]
        value["lowerBound"]="+800000000";value["upperBound"]="+1000000000"
        rows=normalize_entity(e,Q)["claims"]
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["lower_minor"],80000000000)
        self.assertEqual(rows[0]["upper_minor"],100000000000)
        value["unit"]="http://www.wikidata.org/entity/Q9999999"
        self.assertEqual(normalize_entity(e,Q)["claims"],[])
    def test_no_partial_entity(self):
        e=sample();del e["claims"]
        with self.assertRaises(ValueError):normalize_entity(e,Q)
        with self.assertRaises(ValueError):minor("0.001",100)
        self.assertIsNone(normalize_entity({"id":"Q99999","lastrevid":1,"claims":{}},Q))
    def test_model_rejects_mismatch(self):
        f=normalize_entity(sample(),Q);f["claims"][0]["claim_id"]="Q99$12345678-1234-1234-1234-123456789abc"
        with self.assertRaises(ValidationError):Batch.model_validate({"films":[f]})

class FakeConnection:
    def __init__(self):
        self.records={};self.links=[{"movie_id":42}]
    @asynccontextmanager
    async def transaction(self):yield
    async def fetch(self,sql,*args):
        return self.links
    async def fetchval(self,sql,*args):
        if "SELECT EXISTS" in sql:return any(key[0]==args[0] for key in self.records)
        mid,q,rev,payload=args
        if (q,rev) in self.records:return None
        self.records[(q,rev)]={"movie_id":mid,"claims":payload}
        return len(self.records)
    async def fetchrow(self,sql,*args):
        return self.records.get(tuple(args))
class FakePool:
    def __init__(self):self.conn=FakeConnection()
    @asynccontextmanager
    async def acquire(self):yield self.conn

class Ingest(unittest.IsolatedAsyncioTestCase):
    async def test_replay_revision_empty_and_unlinked(self):
        pool=FakePool();f=normalize_entity(sample(),Q)
        batch=Batch.model_validate({"films":[f]})
        self.assertEqual((await import_batch(pool,batch))["new_snapshots"],1)
        self.assertEqual((await import_batch(pool,batch))["replayed"],1)
        changed=copy.deepcopy(f);changed["claims"][0]["amount_minor"]+=1
        with self.assertRaises(Conflict):await import_batch(pool,Batch.model_validate({"films":[changed]}))
        changed["source_revision"]=101
        self.assertEqual((await import_batch(pool,Batch.model_validate({"films":[changed]})))["new_snapshots"],1)
        empty=dict(qid=Q,source_revision=102,claims=[])
        self.assertEqual((await import_batch(pool,Batch.model_validate({"films":[empty]})))["new_snapshots"],1)
        pool.conn.links=[]
        self.assertEqual((await import_batch(pool,batch))["unlinked_movies"],1)
if __name__=="__main__":unittest.main()
