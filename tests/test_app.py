"""Basic checks. Run with: python -m unittest discover tests

Uses a temporary database, so your data in data/egov.db is not touched. Ollama is not needed.
"""
import os
import sys
import tempfile
import unittest
from datetime import date

_tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DB_PATH"] = os.path.join(_tmp.name, "test.db")
os.environ["DEV_USER"] = "developer"
os.environ["DEV_PASSWORD"] = "test-only"
os.environ["DEV_USE_AI"] = "off"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from app.db import ex  # noqa: E402
from app.main import app  # noqa: E402
from app.services import doc_status  # noqa: E402


class StatusTests(unittest.TestCase):
    def test_document_status(self):
        today = date(2026, 1, 1)
        self.assertEqual(doc_status("2025-12-31", today), ("expired", -1))
        self.assertEqual(doc_status("2026-01-01", today), ("expiring_soon", 0))
        self.assertEqual(doc_status("2026-06-30", today), ("expiring_soon", 180))
        self.assertEqual(doc_status("2026-07-01", today), ("valid", 181))
        self.assertEqual(doc_status(None, today), ("valid", None))


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.api = cls.ctx.__enter__()
        cls.addClassCleanup(cls.ctx.__exit__, None, None, None)

    def citizen(self, number):
        r = self.api.post("/api/login", json={"national_no": number, "pin": "1234"})
        self.assertEqual(r.status_code, 200)
        return {"X-Token": r.json()["token"]}

    def developer(self):
        r = self.api.post("/api/dev/login", json={"username": "developer", "password": "test-only"})
        self.assertEqual(r.status_code, 200)
        return {"X-Token": r.json()["token"]}

    def test_wrong_pin_is_rejected(self):
        r = self.api.post("/api/login", json={"national_no": "1001", "pin": "0000"})
        self.assertEqual(r.status_code, 401)

    def test_citizen_cannot_open_developer_pages(self):
        head = self.citizen("1001")
        for page in ("overview", "documents", "citizens", "appointments", "activity"):
            self.assertEqual(self.api.get(f"/api/dev/{page}", headers=head).status_code, 403, page)

    def test_book_and_cancel(self):
        head = self.citizen("1003")
        slots = self.api.get("/api/slots?service=license_renew", headers=head).json()
        self.assertTrue(slots)
        body = {"slot_id": slots[0]["id"], "service": "license_renew"}
        booked = self.api.post("/api/appointments", json=body, headers=head)
        self.assertEqual(booked.status_code, 200)
        self.assertEqual(self.api.post("/api/appointments", json=body, headers=head).status_code, 409)

        url = f"/api/appointments/{booked.json()['id']}"
        self.assertEqual(self.api.delete(url, headers=self.citizen("1001")).status_code, 404)
        self.assertEqual(self.api.delete(url, headers=head).status_code, 200)

    def test_overview_ignores_past_free_slots(self):
        head = self.developer()
        free = lambda: self.api.get("/api/dev/overview", headers=head).json()["totals"]["free_slots"]
        before = free()
        self.assertGreater(before, 0)
        _, past = ex("INSERT INTO slots(office_id,starts_at) VALUES(1,'2020-01-01 09:00')")
        self.addCleanup(ex, "DELETE FROM slots WHERE id=?", (past,))
        self.assertEqual(free(), before)

    def test_developer_request_without_ai(self):
        r = self.api.post("/api/dev/ask", json={"message": "Show expired licenses"}, headers=self.developer())
        self.assertEqual(r.status_code, 200)
        self.assertIn("Omar Ibrahim Hassan", r.text)


if __name__ == "__main__":
    unittest.main()
