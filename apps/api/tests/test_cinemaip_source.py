"""Offline synthetic fixture; no licensed provider data or real credentials."""
import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from pydantic import ValidationError
from app.cinemaip import Batch, aggregate, matches, import_reports
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from cinemaip_daily import normalize

def fixtures():
    c={"region":"india","currency":"INR","window_start":"2026-01-01","as_of":"2026-01-03","movies":[
        {"cpid":1,"title":"Example A","release_date":"2026-01-01","daily":[
            {"date":"2026-01-01","shows":2,"theatres":1,"tickets_sold":3,"seats":10,
             "occupancy_pct":30,"gross_revenue":123.45,"net_revenue":None,"net_revenue_coverage_pct":0},
            {"date":"2026-01-02","shows":3,"theatres":2,"tickets_sold":7,"seats":20,
             "occupancy_pct":35,"gross_revenue":0,"net_revenue":0,"net_revenue_coverage_pct":100}
        ]},
        {"cpid":2,"title":"Other","release_date":"2026-01-02","daily":[]}
    ]}
    catalog={"movies":[{"cpid":1,"title":"Example A","release_date":"2026-01-01","languages":["Telugu","Hindi"]},
        {"cpid":2,"title":"Other","release_date":"2026-01-02","languages":["Hindi"]}]}
    return c,catalog

class CinemaIPTests(unittest.TestCase):
    def test_money_and_language_match(self):
        result,bad=normalize(*fixtures(),"test-1")
        b=Batch.model_validate(result)
        self.assertEqual(bad,0)
        self.assertEqual(len(b.movies),1)
        self.assertEqual(b.movies[0].daily[0].gross_paise,12345)
        self.assertIsNone(b.movies[0].daily[0].net_paise)
        self.assertEqual(b.movies[0].daily[1].gross_paise,0)

    def test_catalogue_match_ambiguity(self):
        result,_=normalize(*fixtures(),"test-2")
        m=Batch.model_validate(result).movies[0]
        a={"id":3,"title":"EXAMPLE A","release_year":2026,"india_release_date":None}
        b={**a,"id":4}
        wrong_year={**a,"release_year":2025}
        wrong_date={**a,"india_release_date":date(2026,1,2)}
        self.assertEqual(matches(m,[a]),[a])
        self.assertEqual(len(matches(m,[a,b])),2) # importer must skip ambiguous identities
        self.assertFalse(matches(m,[wrong_year,wrong_date]))

    def test_weighted_and_known_days(self):
        result,_=normalize(*fixtures(),"test-3")
        rows=[d.model_dump() for d in Batch.model_validate(result).movies[0].daily]
        total=aggregate(rows)
        self.assertEqual(total["gross_paise"],12345)
        self.assertEqual(total["net_paise"],0)
        self.assertEqual(total["net_paise_days"],1)
        self.assertEqual(total["occupancy_pct"],Decimal("33.33"))

    def test_bad_seat_count_is_rejected(self):
        c,cat=fixtures()
        c["movies"][0]["daily"][0]["tickets_sold"]=90
        result,bad=normalize(c,cat,"test-4")
        self.assertEqual(bad,1)
        self.assertFalse(result["movies"])

    def test_duplicate_days_invalid(self):
        result,_=normalize(*fixtures(),"test-5")
        result["movies"][0]["daily"].append(result["movies"][0]["daily"][0])
        with self.assertRaises(ValidationError):Batch.model_validate(result)
    def test_region_rejected(self):
        c,cat=fixtures()
        c["region"]="us"
        with self.assertRaises(ValueError):normalize(c,cat,"test-6")


class FakeDB:
    """Exercise application decisions only; not a PostgreSQL execution test."""
    def __init__(self):
        self.links={}; self.runs={}; self.days={}
    def acquire(self):return self
    def transaction(self):return self
    async def __aenter__(self):return self
    async def __aexit__(self,*args):return False
    async def fetchrow(self,sql,*args):
        if "FROM cinemaip.import_runs WHERE run_key" in sql:return self.runs.get(args[0])
        raise AssertionError(sql)
    async def fetchval(self,sql,*args):
        if "max(source_as_of)" in sql:
            return max((v["source_as_of"] for v in self.runs.values()),default=None)
        raise AssertionError(sql)
    async def fetch(self,sql,*args):
        if "FROM boxoffice.movies" in sql:
            return [{"id":77,"title":"Example A","release_year":2026,"india_release_date":None}]
        if "FROM cinemaip.movie_links" in sql:return list(self.links.values())
        if "FROM cinemaip.daily_revisions" in sql:
            return [row for (cpid,day),row in self.days.items() if cpid==args[0] and args[1]<=day<=args[2]]
        raise AssertionError(sql)
    async def execute(self,sql,*args):
        if "pg_advisory_xact_lock" in sql:return
        if "INSERT INTO cinemaip.movie_links" in sql:
            self.links[args[0]]=dict(zip(("cpid","movie_id","source_title","source_release_date"),args));return
        if "INSERT INTO cinemaip.daily_revisions" in sql:
            from app.cinemaip import FIELDS
            self.days[(args[0],args[1])]=dict(zip(("cpid","business_date","source_as_of")+FIELDS,args));return
        if "INSERT INTO cinemaip.import_runs" in sql:
            self.runs[args[0]]=dict(zip(("source_as_of","matched_movies","added_revisions","unlinked_movies"),args[1:]));return
        raise AssertionError(sql)

class ImportTests(unittest.IsolatedAsyncioTestCase):
    async def test_replay_and_revision(self):
        db=FakeDB()
        data,_=normalize(*fixtures(),"run-1")
        result=await import_reports(db,Batch.model_validate(data))
        self.assertEqual(result["matched_movies"],1)
        self.assertEqual(result["added_revisions"],2)
        self.assertTrue((await import_reports(db,Batch.model_validate(data)))["replayed"])
        data["run_key"]="run-2"
        result=await import_reports(db,Batch.model_validate(data))
        self.assertEqual(result["added_revisions"],0)
        data["run_key"]="run-3";data["movies"][0]["daily"][0]["gross_paise"]=12500
        result=await import_reports(db,Batch.model_validate(data))
        self.assertEqual(result["added_revisions"],1)
        self.assertEqual(db.days[(1,date(2026,1,1))]["gross_paise"],12500)

if __name__=="__main__":unittest.main()
