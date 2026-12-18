"""Invariants for the merged product. python -m unittest discover -s tests"""
# the server writes telemetry to a throwaway file, never the operator's real one
import os, tempfile
os.environ["INTAKE_TELEMETRY"] = os.path.join(tempfile.gettempdir(), "intake-test-telemetry.sqlite")

import json
import re
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from intake import config, plan, render_demo, triage  # noqa: E402
from intake.strategy.predicates import PREDICATES  # noqa: E402


class Store(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(config.STORE)
        self.con.row_factory = sqlite3.Row

    def test_shape(self):
        one = lambda q: self.con.execute(q).fetchone()[0]
        self.assertEqual(one("SELECT COUNT(*) FROM strategies"), 405)
        self.assertEqual(one("SELECT COUNT(DISTINCT section) FROM strategies"), 11)
        self.assertEqual(one("SELECT COUNT(*) FROM strategies WHERE irc != ''"), 405)
        self.assertEqual(one("SELECT COUNT(*) FROM strategies WHERE is_promoted=1"), 50)

    def test_predicates_resolve(self):
        titles = {t for (t,) in self.con.execute("SELECT title FROM strategies")}
        self.assertEqual(len(PREDICATES), 15)
        self.assertEqual([k for k in PREDICATES if k not in titles], [])

    def test_refusal_beats_guessing(self):
        out = {"applies": [], "unknown": [], "ruled_out": []}
        for title, fn in PREDICATES.items():
            verdict, why = fn({})
            self.assertIsNone(verdict, f"{title} decided on empty facts")
            self.assertTrue(why)
        self.assertEqual(len(out["applies"]), 0)


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config.BUILD.mkdir(exist_ok=True)
        cls.recs = [triage.decide(f) for f in sorted(config.SAMPLE.glob("*.pdf"), key=lambda p: p.name)]
        cls.decisions = config.BUILD / "test_decisions.jsonl"
        with open(cls.decisions, "w", encoding="utf-8") as fh:
            for r in cls.recs:
                fh.write(json.dumps(r) + "\n")
        cls.memo_path = config.BUILD / "test_memo.md"
        cls.text, cls.buckets, cls.facts, cls.n = plan.build(cls.decisions, cls.memo_path)

    def test_sample_shape(self):
        self.assertEqual(len(self.recs), 8)
        self.assertEqual(sum(1 for r in self.recs if r["review"]), 1)

    def test_no_invented_value(self):
        for r in self.recs:
            for k, v in (r.get("fields") or {}).items():
                self.assertNotIn("XXXX", str(v), f"{r['doc_id']}.{k} kept an unreadable value")
            if r["review"]:
                self.assertTrue(r["nulls"] or "exceed" in r["reason"])

    def test_ocr_path_used(self):
        scanned = [r for r in self.recs if r["doc_id"].startswith("scanned")]
        self.assertEqual(scanned[0]["input"], "ocr")

    def test_magi_is_never_derived(self):
        self.assertNotIn("magi", self.facts)
        self.assertIn("gross_receipts", self.facts)

    def test_coverage_is_stated(self):
        self.assertIn("Coverage:** 15 of 405", self.text)

    def test_three_outcomes_all_present(self):
        self.assertGreater(len(self.buckets["applies"]), 0)
        self.assertGreater(len(self.buckets["unknown"]), 0)
        self.assertGreater(len(self.buckets["ruled_out"]), 0,
                           "the exclusion path must fire or it is untested")

    def test_withholding_is_bridged(self):
        self.assertIn("fed_withholding", self.facts)
        titles = [t for t, _b, _i, _w in self.buckets["ruled_out"]]
        self.assertIn("Estimated tax safe harbor", titles)


class FrontEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # self-contained: unittest runs this class before Pipeline alphabetically
        config.BUILD.mkdir(exist_ok=True)
        cls.dec = config.BUILD / "fe_decisions.jsonl"
        with open(cls.dec, "w", encoding="utf-8") as fh:
            for f in sorted(config.SAMPLE.glob("*.pdf"), key=lambda p: p.name):
                fh.write(json.dumps(triage.decide(f)) + "\n")
        cls.memo = config.BUILD / "fe_memo.md"
        plan.build(cls.dec, cls.memo)

    def test_page_renders_and_states_limits(self):
        page = render_demo.build(self.dec, self.memo, config.BUILD / "test_index.html")
        html = page.read_text(encoding="utf-8")
        self.assertIn(config.PRODUCT, html)
        self.assertIn("cannot do", html)
        self.assertIn("Two-digit errors caught", html)
        self.assertIn("0 of 12", html)
        self.assertNotIn("NICO", html)
        self.assertNotIn("C:\\Users", html)
        self.assertGreater(len(html), 4000)
        # the animated page: a replay control, no em dashes (stop-slop), and no cards-by-numbers
        self.assertIn('id="replay"', html)
        self.assertEqual(html.count("—"), 0, "em dash on the reader page")
        import json as _json, re as _re
        payload = _json.loads(_re.search(r"window\.__intake = (\{.*?\});", html, _re.S).group(1))
        self.assertEqual(len(payload["docs"]), 8)
        self.assertEqual(payload["filed"] + payload["review"], 8)


class Endpoint(unittest.TestCase):
    """The optional local server: caps, gates and what it refuses."""

    @classmethod
    def setUpClass(cls):
        import threading
        from intake import server as srv
        cls.srv = srv
        cls.token = "test-token-xyz"
        srv.Handler.token = cls.token
        cls.httpd = srv.Server(("127.0.0.1", 0), srv.Handler)
        cls.httpd.allow_upload = True
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def _get(self, path, headers=None):
        import urllib.request, urllib.error
        req = urllib.request.Request(self.base + path, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def _post(self, path, body, ctype):
        import urllib.request, urllib.error
        req = urllib.request.Request(self.base + path, data=body,
                                     headers={"Content-Type": ctype}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_page_and_health(self):
        code, body, headers = self._get("/")
        self.assertEqual(code, 200)
        self.assertIn(b"Drop documents here", body)
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("frame-ancestors", headers.get("Content-Security-Policy", ""))
        code, body, _ = self._get("/api/health")
        self.assertEqual(code, 200)
        self.assertIn(b'"ok": true', body)

    def test_dashboard_requires_the_token(self):
        self.assertEqual(self._get("/kpi")[0], 401)
        self.assertEqual(self._get("/kpi?token=wrong")[0], 401)
        code, body, _ = self._get(f"/kpi?token={self.token}")
        self.assertEqual(code, 200)
        self.assertIn(b"page views", body)

    def test_corpus_run_is_real(self):
        import json
        code, body = self._post("/api/run", b'{"source":"corpus"}', "application/json")
        self.assertEqual(code, 200)
        d = json.loads(body)
        self.assertEqual(len(d["docs"]), 132)
        self.assertEqual(d["filed"] + d["review"], 132)
        self.assertTrue(d["top_applies"])

    def test_unknown_source_is_refused(self):
        code, _ = self._post("/api/run", b'{"source":"/etc/passwd"}', "application/json")
        self.assertEqual(code, 400)

    def _multipart(self, files, ack=True):
        import uuid
        boundary = uuid.uuid4().hex
        out = b""
        if ack:
            out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"ack\"\r\n\r\n1\r\n").encode()
        for name, data in files:
            out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"f\"; "
                    f"filename=\"{name}\"\r\nContent-Type: application/pdf\r\n\r\n").encode()
            out += data + b"\r\n"
        out += f"--{boundary}--\r\n".encode()
        return out, f"multipart/form-data; boundary={boundary}"

    def test_upload_two_pdfs(self):
        import json
        pdf = (config.SAMPLE / "W2-002.pdf").read_bytes()
        body, ctype = self._multipart([("W2-002.pdf", pdf), ("copy.pdf", pdf)])
        code, raw = self._post("/api/run", body, ctype)
        self.assertEqual(code, 200)
        d = json.loads(raw)
        self.assertEqual(d["mode"], "upload")
        self.assertEqual(len(d["docs"]), 2)

    def test_upload_without_acknowledgement_is_refused(self):
        pdf = (config.SAMPLE / "W2-002.pdf").read_bytes()
        body, ctype = self._multipart([("W2-002.pdf", pdf)], ack=False)
        code, raw = self._post("/api/run", body, ctype)
        self.assertEqual(code, 400)
        self.assertIn(b"acknowledge", raw)

    def test_non_pdf_is_refused(self):
        body, ctype = self._multipart([("payload.txt", b"not a pdf at all")])
        code, raw = self._post("/api/run", body, ctype)
        self.assertEqual(code, 400)
        self.assertIn(b"no PDF", raw)

    def test_oversize_is_refused_before_reading(self):
        import socket
        s = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        s.sendall(b"POST /api/run HTTP/1.0\r\nContent-Type: application/json\r\n"
                  b"Content-Length: 99999999\r\n\r\n")
        head = s.recv(200)
        s.close()
        self.assertIn(b"413", head)

    def test_uploads_off_is_the_default(self):
        import json
        self.assertFalse(self.srv.Server.allow_upload)
        self.httpd.allow_upload = False
        try:
            body, ctype = self._multipart([("a.pdf", (config.SAMPLE / "W2-002.pdf").read_bytes())])
            code, raw = self._post("/api/run", body, ctype)
            self.assertEqual(code, 403)
            self.assertIn(b"uploads are off", raw)
        finally:
            self.httpd.allow_upload = True

    def test_telemetry_holds_counts_not_identifiers(self):
        from intake import telemetry
        s = telemetry.summary()
        self.assertGreaterEqual(s["views"], 1)
        self.assertGreaterEqual(s["runs"], 1)
        con = telemetry._connect()
        try:
            cols = [r[1] for r in con.execute("PRAGMA table_info(events)")]
        finally:
            con.close()
        self.assertNotIn("ip", cols)
        self.assertNotIn("filename", cols)
        self.assertNotIn("path", cols)


class Media(unittest.TestCase):
    """A picture is OCR'd, and an unknown binary file is refused, not read as text."""

    def test_binary_that_is_not_a_picture_is_unsupported(self):
        from intake import ocr
        bad = config.BUILD / "not-a-doc.txt"
        bad.write_bytes(b"\x00\x01\xff\xfe binary junk \x00" * 40)
        text, source = ocr.read(bad)
        self.assertEqual(source, "unsupported")
        self.assertEqual(text, "")

    def test_a_picture_goes_through_ocr(self):
        import pymupdf
        from intake import ocr
        pdf = config.SAMPLE / "W2-002.pdf"
        with pymupdf.open(pdf) as doc:
            pix = doc[0].get_pixmap(dpi=150)
            image = config.BUILD / "page.jpg"
            pix.pil_save(str(image), format="JPEG", quality=80)
        text, source = ocr.read(image)
        self.assertEqual(source, "ocr")
        self.assertGreater(len(text), 80, "OCR returned almost nothing for a rendered page")


class Geometry(unittest.TestCase):
    """Box geometry, on hand-built boxes so the rule is tested without an OCR run."""

    def _box(self, text, x0, y0, x1, y1):
        return {"text": text, "score": 0.9, "x0": x0, "y0": y0, "x1": x1, "y1": y1}

    def test_value_below_the_label(self):
        from intake import layout
        boxes = [
            self._box("1 Wages, tips, other compensation", 600, 100, 760, 120),
            self._box("42,000.00", 620, 122, 700, 140),
        ]
        fields = {"box1_wages": None, "employer_name": None, "employer_ein": None,
                  "box2_fed_withholding": None}
        fields, nulls = layout.fill(fields, boxes, "w2")
        self.assertEqual(fields["box1_wages"], "42,000.00")
        self.assertIn("employer_name", nulls)

    def test_value_to_the_right_of_the_label(self):
        from intake import layout
        boxes = [
            self._box("Employer identification number", 100, 200, 260, 218),
            self._box("12-3456789", 270, 200, 340, 218),
        ]
        fields = {k: None for k in layout.LABELS["w2"]}
        fields, _nulls = layout.fill(fields, boxes, "w2")
        self.assertEqual(fields["employer_ein"], "12-3456789")

    def test_no_label_means_no_guess(self):
        from intake import layout
        boxes = [self._box("42,000.00", 620, 122, 700, 140)]
        fields = {k: None for k in layout.LABELS["w2"]}
        fields, nulls = layout.fill(fields, boxes, "w2")
        self.assertEqual(set(nulls), set(layout.LABELS["w2"]))
        self.assertTrue(all(v is None for v in fields.values()))

    def test_a_name_is_not_taken_as_money(self):
        from intake import layout
        boxes = [
            self._box("Federal income tax withheld", 600, 100, 760, 120),
            self._box("SUNSHINE HOLDINGS LP", 620, 122, 900, 140),
        ]
        fields = {k: None for k in layout.LABELS["w2"]}
        fields, _nulls = layout.fill(fields, boxes, "w2")
        self.assertIsNone(fields["box2_fed_withholding"])

    def test_a_doctype_without_labels_is_untouched(self):
        from intake import layout
        fields = {"box1_interest": None}
        out, nulls = layout.fill(fields, [self._box("anything", 0, 0, 10, 10)], "1099int")
        self.assertEqual(out, {"box1_interest": None})
        self.assertEqual(nulls, ["box1_interest"])


class Honesty(unittest.TestCase):
    """Every figure the page prints must exist in a build/*.json artefact (gate G4)."""

    def test_page_figures_trace_to_artefacts(self):
        import verify
        config.BUILD.mkdir(exist_ok=True)
        # the honesty check needs the artefacts the page reads, so build them first
        import subprocess
        subprocess.run([sys.executable, str(ROOT / "run_demo.py")], cwd=ROOT,
                       capture_output=True, text=True, check=True)
        page = (config.DOCS / "index.html").read_text(encoding="utf-8")
        start, end = page.find('id="results"'), page.find('id="limits"')
        self.assertGreater(start, 0)
        self.assertGreater(end, start)
        section = re.sub(r"<[^>]+>", " ", page[start:end])
        known = verify.artefact_numbers()
        unbacked = sorted({m for m in re.findall(r"\d[\d,]*(?:\.\d+)?", section)
                           if round(float(m.replace(",", "")), 4) not in known})
        self.assertEqual(unbacked, [], f"figures with no artefact: {unbacked}")

    def test_page_prints_all_three_corpora_with_sizes(self):
        page = (config.DOCS / "index.html").read_text(encoding="utf-8")
        section = re.sub(r"<[^>]+>", " ", page[page.find('id="results"'):page.find('id="limits"')])
        self.assertIn("Three corpora", section)
        self.assertIn("own synthetic corpus", section)
        self.assertIn("IRS documents", section)
        self.assertIn("photographed", section)
        self.assertIn("484 field values", section)
        self.assertIn("30 documents", section)


class SuppliedFacts(unittest.TestCase):
    """The door: a human answers the workplan's questions and the pipeline carries on."""

    ANSWERS = {"filing_status": "mfj", "magi": 142000, "children_under_17": 1,
               "traditional_ira_balance": 0, "plan_at_work": True,
               "has_hsa_eligible_plan": False, "employees": 0,
               "has_exclusive_use_space": False, "has_unrealized_losses": True,
               "rental_count": 0, "real_estate_hours": 0}

    @classmethod
    def setUpClass(cls):
        config.BUILD.mkdir(exist_ok=True)
        cls.dec = config.BUILD / "sf_decisions.jsonl"
        with open(cls.dec, "w", encoding="utf-8") as fh:
            for f in sorted(config.SAMPLE.glob("*.pdf"), key=lambda p: p.name):
                fh.write(json.dumps(triage.decide(f)) + "\n")
        cls.memo = config.BUILD / "sf_memo.md"
        cls.before = plan.build(cls.dec, cls.memo)[1]
        cls.text, cls.after, cls.facts, _n = plan.build(cls.dec, cls.memo, cls.ANSWERS)

    def test_questions_exist_before_the_answers(self):
        self.assertGreater(len(self.before["unknown"]), 0,
                           "with no answers there is nothing for a person to do")

    def test_every_question_resolves_once_answered(self):
        self.assertEqual(len(self.after["unknown"]), 0,
                         "an answered fact left a strategy undecided")

    def test_answers_are_labelled_supplied_not_read(self):
        self.assertIn("_(supplied)_", self.text)
        self.assertIn("typed by a human", self.text)

    def test_a_typed_answer_overrides_a_read_value(self):
        _t, _b, facts, _n = plan.build(self.dec, self.memo, {"earned_income": 1})
        self.assertEqual(facts["earned_income"], 1)

    def test_a_note_key_is_not_a_fact(self):
        _t, _b, facts, _n = plan.build(self.dec, self.memo, {"_note": "ignore me", "magi": 5})
        self.assertNotIn("_note", facts)
        self.assertEqual(facts["magi"], 5)

    def test_the_workplan_prints_the_form_to_fill(self):
        _t, buckets, _f, _n = plan.build(self.dec, config.BUILD / "sf_memo2.md")
        self.assertIn("Ask the client for", (config.BUILD / "sf_memo2.md").read_text(encoding="utf-8"))
        self.assertGreater(len(buckets["unknown"]), 0)


if __name__ == "__main__":
    unittest.main()
