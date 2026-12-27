import tempfile
import unittest
from datetime import date
from pathlib import Path

from rescue import agent
from rescue.service import Store, Service
from rescue.tms import TmsError


class FakeTms:
    writes = {}
    lose_response = False

    def __init__(self, key):
        self.key = key

    def request(self, path, payload=None, key=None):
        if path.startswith("/v1/pincodes/"):
            return {"serviceable": not path.endswith("999999")}
        if key not in self.writes:
            self.writes[key] = (path, payload)
            if self.lose_response:
                type(self).lose_response = False
                raise TmsError("Response lost after commit")
        return {"ok": True}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.tmp.name) / "test.db"))
        self.svc = Service(self.store, FakeTms)
        FakeTms.writes = {}
        FakeTms.lose_response = False

    def tearDown(self):
        self.tmp.cleanup()

    def session(self, reason="CUSTOMER_NOT_REACHABLE", ndr="N1"):
        row, _ = self.store.create({"ndr_id": ndr, "awb": "A" + ndr, "brand": "Test",
                                    "reason_code": reason, "address": {"city": "Mumbai"},
                                    "customer": {"phone": "9000000000"}}, "test-key")
        return row["id"]

    def test_lost_response_reuses_exact_operation(self):
        sid = self.session("COD_NOT_READY")
        self.svc.message(sid, "Please switch to prepaid")
        FakeTms.lose_response = True
        self.svc.message(sid, "Yes, correct")
        self.assertEqual(len(FakeTms.writes), 1)
        self.assertIsNotNone(self.store.get(sid)["state"]["operation"])
        self.svc.tick(0)
        self.assertEqual(len(FakeTms.writes), 1)
        self.assertEqual(self.store.get(sid)["state"]["outcome"], "prepaid")

    def test_stop_suppresses_other_sessions(self):
        first, second = self.session(), self.session(ndr="N2")
        self.svc.message(first, "STOP")
        self.assertEqual(self.svc.message(second, "tomorrow evening"), [])
        self.assertEqual(len(FakeTms.writes), 1)

    def test_address_serviceability_and_confirmation(self):
        sid = self.session("ADDRESS_ISSUE")
        self.svc.message(sid, "Flat 302, Shanti Apartments, near SBI ATM, pincode 999999")
        self.assertFalse(FakeTms.writes)
        self.svc.message(sid, "Sorry, 560038")
        self.svc.message(sid, "Yes, correct")
        self.assertEqual(len(FakeTms.writes), 1)
        path, payload = next(iter(FakeTms.writes.values()))
        self.assertTrue(path.endswith("/address"))
        self.assertEqual(payload["pincode"], "560038")
        self.assertEqual(payload["landmark"], "SBI ATM")
        self.assertNotIn("Shanti", str(self.store.timeline(sid)))

    def test_multilingual_and_sunday(self):
        self.assertEqual(agent.language("कल शाम भेज दीजिए"), "hi")
        self.assertEqual(agent.language("நாளை மாலை வாருங்கள்"), "ta")
        self.assertEqual(agent.language("parso subah bhej do"), "hinglish")
        monday = date(2026, 12, 21)
        self.assertIsNone(agent.slot_from("today morning", date(2026, 12, 27)))
        self.assertEqual(agent.slot_from("parso shaam", monday)["date"], "2026-12-23")

    def test_tomorrow_variants(self):
        monday = date(2026, 12, 21)
        for text in ("tomorrow morning", "tommorow morning", "next day and morning", "tmrw morning"):
            with self.subTest(text=text):
                result = agent.slot_from(text, monday)
                self.assertEqual((result["date"], result["slot"]), ("2026-12-22", "morning"))

    def test_no_promises_or_implicit_writes(self):
        sid = self.session("CUSTOMER_REFUSED")
        self.svc.message(sid, "Give me a discount")
        self.svc.message(sid, "I never ordered this")
        self.assertFalse(FakeTms.writes)
        self.svc.message(sid, "Yes, correct")
        self.assertEqual(self.store.get(sid)["state"]["outcome"], "rto")

    def test_reminder_once_then_handoff(self):
        sid = self.session()
        self.svc.tick(0)
        self.svc.tick(0)
        self.svc.tick(0)
        self.assertEqual(self.store.get(sid)["state"]["status"], "handoff")
        self.assertEqual(sum(t["kind"] == "agent" for t in self.store.timeline(sid)), 3)

    def test_desk_can_resolve_handoff(self):
        sid = self.session()
        self.svc.tick(0)
        self.svc.tick(0)
        row = self.store.get(sid)
        row["state"].update(status="active", human=True)
        self.store.save(row)
        self.svc.manual(sid, "prepaid", {})
        self.assertEqual(self.store.get(sid)["state"]["outcome"], "prepaid")

    def test_refusal_requires_confirmation(self):
        sid = self.session("CUSTOMER_REFUSED")
        self.svc.message(sid, "Yes")
        self.assertFalse(FakeTms.writes)
        self.svc.message(sid, "Yes, correct")
        self.assertEqual(self.store.get(sid)["state"]["outcome"], "rto")


if __name__ == "__main__":
    unittest.main()
