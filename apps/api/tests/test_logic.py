import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError

from app import queries
from app.config import Settings
from app.main import create_app
from app.models import OverrideRequest, WalkupRequest
from app.service import json_safe, knowledge_cutoff, validate_window, ist_date


class LogicTests(unittest.TestCase):
    def test_live_cutoff(self):
        now = datetime(2026, 1, 1, 12, 0, 29, tzinfo=timezone.utc)
        cutoff, live = knowledge_cutoff(None,15,now=now)
        self.assertTrue(live)
        self.assertEqual(cutoff.second,15)
        self.assertEqual(ist_date(datetime(2026,1,1,19,0,tzinfo=timezone.utc)),date(2026,1,2))

    def test_explicit_cutoff_requires_offset_and_past(self):
        now = datetime(2026,1,1,tzinfo=timezone.utc)
        for explicit in (datetime(2025,1,1), datetime(2027,1,1,tzinfo=timezone.utc)):
            with self.assertRaises(HTTPException):
                knowledge_cutoff(explicit,15,now=now)

    def test_window(self):
        validate_window(date(2026,1,1),date(2026,1,31),31)
        with self.assertRaises(HTTPException):
            validate_window(date(2026,1,1),date(2026,2,1),31)
        with self.assertRaises(HTTPException):
            validate_window(date(2026,2,1),date(2026,1,1))

    def test_json_precision(self):
        result = json_safe({"gross_paise":Decimal("9223372036854775807"),"id":2**54,"occupancy_pct":Decimal("12.25"),"total_seats":Decimal(50)})
        self.assertEqual(result,{"gross_paise":"9223372036854775807","id":str(2**54),"occupancy_pct":12.25,"total_seats":50})

    def test_override(self):
        common = dict(request_id=uuid4(),show_id=1,reason="test audit")
        self.assertIsNone(OverrideRequest(**common,gross_paise=None,net_paise=None).gross_paise)
        for gross,net in [("100","110"),("100",None),("9223372036854775808","1"),("-1","0")]:
            with self.assertRaises(ValidationError):
                OverrideRequest(**common,gross_paise=gross,net_paise=net)

    def test_walkup(self):
        common = dict(request_id=uuid4(),venue_id=2,valid_from=date(2026,1,1),valid_to=date(2026,1,4),reason="test audit")
        self.assertEqual(WalkupRequest(**common,multiplier="1.500").multiplier,Decimal("1.500"))
        for multiplier in ("0.8","10.1","1.1234"):
            with self.assertRaises(ValidationError):
                WalkupRequest(**common,multiplier=multiplier)

    def test_query_whitelist(self):
        for group in queries.Breakdown:
            self.assertIn("GROUP BY",queries.breakdown_sql(group))
        for metric in queries.Metric:
            self.assertIn("LIMIT $8",queries.leaderboard_sql(metric))

    def test_openapi_registers_real_routes(self):
        cfg = Settings("localhost",5432,"boxoffice","boxoffice_api","test","redis://localhost:6379/0","a"*32,"owner",(),10,15)
        spec = create_app(cfg).openapi()
        self.assertIn("/v1/dashboard",spec["paths"])
        self.assertIn("/v1/admin/show-overrides",spec["paths"])
        self.assertIn("post",spec["paths"]["/v1/admin/show-overrides"])
        self.assertIn("get",spec["paths"]["/v1/movies/{slug}/breakdown"])


if __name__ == "__main__":
    unittest.main()
