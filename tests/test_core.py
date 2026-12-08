"""Unit tests for the parts where a mistake costs money: rounding, midnight spans, invoice numbers, tax lines,
formula injection, the request guard, the updater's safety checks.

Run from the project folder:   python -m unittest discover -s tests -v
(The API tests need `pip install httpx`; without it they are skipped.)
"""
import io
import os
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

TMP = tempfile.mkdtemp(prefix="tt_test_")
os.environ["TT_DB_PATH"] = str(Path(TMP) / "test.db")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app" / "backend"))

import invoice as inv  # noqa: E402
import main  # noqa: E402
import updater  # noqa: E402

main.INVOICE_DIR = Path(TMP) / "invoices"   # tests never write into the real data/ folder
main.EXPORT_DIR = Path(TMP) / "exports"
main.reveal = lambda path: None             # and never open Finder / Explorer


class Rounding(unittest.TestCase):
    def test_up(self):
        r = lambda s: main.round_minutes(s, "up")
        self.assertEqual([r(0), r(1), r(900), r(901), r(1800)], [0, 15, 15, 30, 30])

    def test_nearest(self):
        r = lambda s: main.round_minutes(s, "nearest")
        self.assertEqual([r(1), r(449), r(450), r(900), r(1349), r(1350)], [15, 15, 15, 15, 15, 30])

    def test_midnight_span(self):
        self.assertEqual(main.span_seconds("2026-01-01", "23:00:00", "01:00:00"), 7200)
        self.assertEqual(main.span_seconds("2026-01-01", "09:00:00", "10:30:00"), 5400)


class Numbers(unittest.TestCase):
    def test_money_half_up(self):
        self.assertEqual(main.money2(main.Decimal("0.125")), 0.13)
        self.assertEqual(main.money2(main.Decimal("2.675")), 2.68)

    def test_rate_validation(self):
        self.assertEqual(main.clean_rate(None), None)
        self.assertEqual(main.clean_rate(45), 45.0)
        for bad in (-1, float("nan"), float("inf"), 1e9, "x"):
            with self.assertRaises(main.HTTPException):
                main.clean_rate(bad)


class InvoiceTexts(unittest.TestCase):
    base = {"language": "en", "taxes": []}

    def test_total_labels(self):
        self.assertEqual(inv.total_label({"language": "en", "taxes": []}), "TOTAL")
        self.assertEqual(inv.total_label({"language": "fr"}), "TOTAL")
        self.assertEqual(inv.total_label({"language": "en", "taxes": [{"label": "TPS"}]}), "SUB-TOTAL")
        self.assertEqual(inv.total_label({"language": "fr", "taxes": [{"label": "TPS"}]}), "SOUS-TOTAL")
        self.assertEqual(inv.labels("en")["grand"], "TOTAL")
        self.assertEqual(inv.labels("fr")["grand"], "TOTAL")

    def test_tax_label(self):
        t = {"label": "TPS", "rate": 5.0, "amount": 3.0, "number": "123456789123456"}
        self.assertEqual(inv.tax_label(t, "en"), "TPS 5% (123456789123456)")
        self.assertIsNone(inv.tax_label({**t, "number": ""}, "en"))
        self.assertIsNone(inv.tax_label({"label": "TVQ", "rate": 9.975, "amount": 1}, "fr"))

    def snap(self, lang="en", taxes=True, desc="Work"):
        return {"number": "1", "language": lang, "invoice_date": "2026-12-06", "currency": "CAD",
                "from": {"name": "A", "tagline": "", "address": "", "website": "", "email": "", "phone": ""},
                "to": {"person": "", "company": "Acme", "address": ""}, "texts": {},
                "lines": [{"date": "2026-12-01", "description": desc, "hours": 2.0, "rate": 30.0, "total": 60.0}],
                "total_hours": 2.0, "total_amount": 60.0, "grand_total": 68.99,
                "taxes": [{"label": "TPS", "rate": 5.0, "amount": 3.0, "number": "123"},
                          {"label": "TVQ", "rate": 9.975, "amount": 5.99, "number": ""}] if taxes else []}

    def test_excel_labels_and_formulas(self):
        from openpyxl import load_workbook
        for lang, sub_word in (("en", "SUB-TOTAL"), ("fr", "SOUS-TOTAL")):
            p = Path(TMP) / f"t_{lang}.xlsx"
            inv.build_xlsx(self.snap(lang), str(p))
            ws = load_workbook(p).active
            col_b = [c.value for c in ws["B"] if c.value]
            self.assertIn(sub_word, col_b)
            self.assertEqual(col_b.count("TOTAL"), 1)           # the grand total row
            self.assertTrue(any(str(v).startswith("TPS") and "(123)" in str(v) for v in col_b))
        p = Path(TMP) / "t_plain.xlsx"
        inv.build_xlsx(self.snap(taxes=False), str(p))
        col_b = [c.value for c in load_workbook(p).active["B"] if c.value]
        self.assertIn("TOTAL", col_b)
        self.assertNotIn("SUB-TOTAL", col_b)

    def test_excel_formula_injection(self):
        from openpyxl import load_workbook
        p = Path(TMP) / "inj.xlsx"
        inv.build_xlsx(self.snap(desc='=HYPERLINK("http://evil","x")'), str(p))
        ws = load_workbook(p).active
        cells = [c for row in ws.iter_rows() for c in row if c.value and "HYPERLINK" in str(c.value)]
        self.assertTrue(cells and all(c.data_type == "s" for c in cells))
        sums = [c for row in ws.iter_rows() for c in row if str(c.value).startswith("=SUM")]
        self.assertTrue(sums and all(c.data_type == "f" for c in sums))   # our own formulas still work

    def test_pdf_builds(self):
        for lang in ("en", "fr"):
            p = Path(TMP) / f"t_{lang}.pdf"
            inv.build_pdf(self.snap(lang), str(p))
            self.assertGreater(p.stat().st_size, 1000)

    def test_csv_safe(self):
        self.assertEqual(main.csv_safe("=1+1"), "'=1+1")
        self.assertEqual(main.csv_safe("@SUM(A1)"), "'@SUM(A1)")
        self.assertEqual(main.csv_safe("normal"), "normal")
        self.assertEqual(main.csv_safe(None), "")


class RequestGuard(unittest.TestCase):
    def test_hosts(self):
        ok = ["localhost:8432", "127.0.0.1:8432", "127.0.0.1", "[::1]:8432", "192.168.1.20:8432", "LOCALHOST"]
        bad = ["evil.example:8432", "evil.example", "localhost.evil.example", ""]
        for h in ok:
            self.assertTrue(main.host_allowed(h), h)
        for h in bad:
            self.assertFalse(main.host_allowed(h), h)

    def test_origin(self):
        mk = lambda **hd: SimpleNamespace(headers={k.replace("_", "-"): v for k, v in hd.items()})
        self.assertTrue(main.origin_allowed(mk(origin="http://127.0.0.1:8432", host="127.0.0.1:8432")))
        self.assertFalse(main.origin_allowed(mk(origin="https://evil.example", host="127.0.0.1:8432")))
        self.assertFalse(main.origin_allowed(mk(origin="null", host="127.0.0.1:8432")))
        self.assertTrue(main.origin_allowed(mk(host="127.0.0.1:8432")))                      # curl / launcher
        self.assertFalse(main.origin_allowed(mk(host="127.0.0.1:8432", sec_fetch_site="cross-site")))


class UpdaterSafety(unittest.TestCase):
    def test_unsafe_zip(self):
        def z(name):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as f:
                f.writestr(name, "x")
            return zipfile.ZipFile(b)
        for bad in ("a/../../x", "/etc/passwd", "C:/x"):
            with self.assertRaises(RuntimeError):
                updater._safe_members(z(bad))
        updater._safe_members(z("Time-Tracker-main/app/main.py"))

    def test_db_backup(self):
        db = Path(TMP) / "b.db"
        c = sqlite3.connect(db); c.execute("create table t(x)"); c.execute("insert into t values (1)"); c.commit(); c.close()
        old = updater.DB_PATH, updater.ROOT
        updater.DB_PATH, updater.ROOT = db, Path(TMP)
        try:
            p = updater._backup_db()
            self.assertEqual(sqlite3.connect(p).execute("select x from t").fetchone(), (1,))
        finally:
            updater.DB_PATH, updater.ROOT = old


try:
    from fastapi.testclient import TestClient
except Exception:  # httpx missing
    TestClient = None


@unittest.skipIf(TestClient is None, "needs httpx")
class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = TestClient(main.app, base_url="http://127.0.0.1:8432")

    def test_guard(self):
        self.assertEqual(self.c.get("/api/state").status_code, 200)
        self.assertEqual(self.c.get("/api/state", headers={"host": "evil.example"}).status_code, 403)
        r = self.c.post("/api/companies", json={"name": "X"}, headers={"origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403)
        self.assertIn("frame-ancestors 'none'", self.c.get("/api/state").headers["content-security-policy"])

    def test_flow(self):
        cid = self.c.post("/api/companies", json={"name": "Acme"}).json()["id"]
        self.assertEqual(self.c.post("/api/projects", json={"company_id": cid, "name": "P", "hourly_rate": -5}).status_code, 422)
        pid = self.c.post("/api/projects", json={"company_id": cid, "name": "P", "hourly_rate": 60}).json()["id"]
        self.c.put("/api/invoices/profile", json={"from_name": "Me", "quebec_tax": True, "tps_number": "111", "tvq_number": "222",
                                                  "default_language": "en", "texts": {}})
        self.c.put("/api/invoices/numbering", json={"prefix": "T-", "pad": 3, "next": 1, "unlock": True})
        e = self.c.post("/api/entries", json={"project_id": pid, "date": "2026-12-01", "start_time": "09:00",
                                              "end_time": "10:10", "comment": "=1+1"}).json()
        self.assertEqual(e["rounded_minutes"], 75)
        i = self.c.post("/api/invoices", json={"entry_ids": [e["id"]], "formats": ["xlsx"]})
        self.assertEqual(i.status_code, 200, i.text)
        # the entry is now frozen
        self.assertEqual(self.c.patch(f"/api/entries/{e['id']}", json={"end_time": "11:00"}).status_code, 409)
        self.assertEqual(self.c.delete(f"/api/entries/{e['id']}").status_code, 409)
        self.assertEqual(self.c.patch(f"/api/entries/{e['id']}", json={"comment": "ok"}).status_code, 200)
        # timer: start, second start replaces the first, stop
        self.assertEqual(self.c.post("/api/timer/start", json={"project_id": pid}).status_code, 200)
        self.assertEqual(self.c.post("/api/timer/start", json={"project_id": pid}).status_code, 200)
        self.assertEqual(self.c.post("/api/timer/stop").status_code, 200)
        self.assertEqual(self.c.post("/api/timer/stop").status_code, 409)


if __name__ == "__main__":
    unittest.main()
