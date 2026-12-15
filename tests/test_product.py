"""Invariants for the merged product. python -m unittest discover -s tests"""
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
        cls.recs = [triage.decide(f) for f in sorted(config.SAMPLE.glob("*.pdf"))]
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
            for f in sorted(config.SAMPLE.glob("*.pdf")):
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
        self.assertEqual(html.count('class="doc"'), 8)


if __name__ == "__main__":
    unittest.main()
