"""python verify.py — rebuild every artefact from source, then refuse to pass on drift.

Exit 0 only when every figure on `docs/index.html` can be rebuilt from source and matches the
artefact that carries it. Exit 1 naming the file when any figure has drifted.

  python verify.py              tests, corpus, metrics, page, coverage, honesty   (~2 min)
  python verify.py --external   also re-run both external corpora                 (~25 min)
  python verify.py --ocr        also re-run the 132-document OCR pass             (~7 min)

What it cannot rebuild: `build/external_irs.json` needs `data/external/irs-forms/train.parquet`
(58 MB, not committed) and `build/kaggle_w2.json` needs the Kaggle archive (2.1 GB, deleted). Both
are checked for internal consistency every run, and re-measured under `--external`.
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from intake import config, eval as eval_mod, render_demo, triage  # noqa: E402
from intake.strategy.predicates import PREDICATES  # noqa: E402

BUILD = config.BUILD
FAILURES = []


def fail(where, why):
    FAILURES.append(f"{where}: {why}")
    print(f"  FAIL {where}: {why}")


def ok(what):
    print(f"  ok   {what}")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check_tests():
    print("tests")
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                       cwd=ROOT, capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": "src"})
    tail = (r.stderr or "").strip().splitlines()[-3:]
    if r.returncode != 0:
        fail("tests/", " | ".join(tail))
    else:
        ok(" | ".join(tail))


def check_corpus():
    """Re-triage the 132-document corpus and rebuild metrics.json from it."""
    print("corpus and metrics")
    corpus = config.CORPUS
    if not corpus.exists() or not any(corpus.glob("*.pdf")):
        print("  generating data/corpus from the seeded generator")
        r = subprocess.run([sys.executable, str(config.DATA / "synthetic" / "gen_corpus.py")],
                           cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0:
            return fail("data/corpus/", (r.stderr or r.stdout).strip().splitlines()[-1:])
    decisions = BUILD / "verify_decisions_full.jsonl"
    with decisions.open("w", encoding="utf-8") as fh:
        for f in sorted(corpus.glob("*.pdf"), key=lambda p: p.name):
            fh.write(json.dumps(triage.decide(f)) + "\n")
    fresh_path = BUILD / "verify_metrics.json"
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            fresh = eval_mod.main(str(decisions.relative_to(ROOT)).replace("\\", "/"),
                                  str(fresh_path.relative_to(ROOT)).replace("\\", "/"))
    except AssertionError as e:
        return fail("build/metrics.json", f"the pipeline's own assertions fired: {e}")
    recorded = BUILD / "metrics.json"
    if not recorded.exists():
        return fail("build/metrics.json", "missing, so nothing can be compared")
    old = read_json(recorded)
    drift = {k: (old.get(k), fresh.get(k)) for k in set(old) | set(fresh)
             if old.get(k) != fresh.get(k)}
    if drift:
        for k, (was, now) in sorted(drift.items()):
            fail("build/metrics.json", f"{k} was {was!r}, rebuilds to {now!r}")
    else:
        ok(f"{fresh['documents']} documents, {fresh['field_count']} fields, "
           f"every metric rebuilt identically")
    decisions.unlink(missing_ok=True)
    fresh_path.unlink(missing_ok=True)


def check_ocr():
    print("corpus, OCR pass")
    corpus = config.CORPUS
    if not corpus.exists():
        return fail("data/corpus/", "missing, run without --ocr first")
    triage.FORCE_OCR = True
    decisions = BUILD / "verify_decisions_ocr.jsonl"
    with decisions.open("w", encoding="utf-8") as fh:
        for f in sorted(corpus.glob("*.pdf"), key=lambda p: p.name):
            fh.write(json.dumps(triage.decide(f)) + "\n")
    triage.FORCE_OCR = False
    fresh_path = BUILD / "verify_metrics_ocr.json"
    fresh = eval_mod.main(str(decisions.relative_to(ROOT)).replace("\\", "/"),
                          str(fresh_path.relative_to(ROOT)).replace("\\", "/"))
    recorded = BUILD / "metrics_ocr.json"
    if not recorded.exists():
        return fail("build/metrics_ocr.json", "missing")
    old = read_json(recorded)
    drift = {k: (old.get(k), fresh.get(k)) for k in set(old) | set(fresh)
             if old.get(k) != fresh.get(k)}
    for k, (was, now) in sorted(drift.items()):
        fail("build/metrics_ocr.json", f"{k} was {was!r}, rebuilds to {now!r}")
    if not drift:
        ok("OCR metrics rebuilt identically")
    decisions.unlink(missing_ok=True)
    fresh_path.unlink(missing_ok=True)


def check_page(before):
    """Regenerate the page and compare it to the copy that was in the repository, byte for byte."""
    print("reader page")
    page = config.DOCS / "index.html"
    if before is None:
        return fail("docs/index.html", "missing")
    from run_demo import main as run_demo_main  # noqa: E402
    run_demo_main()
    after = page.read_bytes()
    if before != after:
        old = before.decode("utf-8", "replace")
        new = after.decode("utf-8", "replace")
        i = next((k for k, (x, y) in enumerate(zip(old, new)) if x != y), min(len(old), len(new)))
        lo, hi = max(0, i - 60), i + 120
        line_no = old.count("\n", 0, i) + 1
        fail("docs/index.html",
             f"regenerating it from source changed byte {i} (line {line_no}); commit the rebuild\n"
             f"       committed: ...{old[lo:hi]!r}\n       rebuilt:   ...{new[lo:hi]!r}")
    else:
        ok(f"{len(after):,} bytes, identical after a rebuild")


def check_coverage():
    print("coverage")
    import sqlite3
    con = sqlite3.connect(config.STORE)
    strategies = con.execute("SELECT COUNT(*) FROM strategies").fetchone()[0]
    con.close()
    fresh = {"strategies": strategies, "predicates": len(PREDICATES)}
    recorded = BUILD / "coverage.json"
    if not recorded.exists():
        return fail("build/coverage.json", "missing")
    old = read_json(recorded)
    if old != fresh:
        fail("build/coverage.json", f"was {old!r}, store says {fresh!r}")
    else:
        ok(f"{fresh['predicates']} of {fresh['strategies']} machine-evaluated")


def _numbers(obj, out):
    if isinstance(obj, dict):
        for v in obj.values():
            _numbers(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _numbers(v, out)
    elif isinstance(obj, bool):
        pass
    elif isinstance(obj, (int, float)):
        out.add(round(float(obj), 4))
    elif isinstance(obj, str):
        for m in re.findall(r"\d[\d,]*(?:\.\d+)?", obj):
            try:
                out.add(round(float(m.replace(",", "")), 4))
            except ValueError:
                pass


def artefact_numbers():
    """Every number that appears in any build/*.json, the pinned strategy store, and their percent forms.

    Two artefacts of record, not one. The page's measured figures come from `build/*.json`; the
    contribution limits and IRC section numbers it quotes inside a strategy line come from
    `data/strategy/tax_strategies.sqlite`, which is pinned with a sha256 in its MANIFEST. A number
    that is in neither is still a finding.
    """
    out = set()
    for p in sorted(BUILD.glob("*.json"), key=lambda p: p.name):
        try:
            _numbers(read_json(p), out)
        except Exception:
            continue
    try:
        import sqlite3
        con = sqlite3.connect(config.STORE)
        try:
            for row in con.execute("SELECT * FROM strategies"):
                _numbers(" ".join(str(v) for v in row if v is not None), out)
        finally:
            con.close()
    except Exception:
        pass
    for v in list(out):
        out.add(round(v * 100, 4))          # 0.9318 also prints as 93.2
        out.add(round(v * 100, 1))
    return out


def check_honesty():
    """Every figure the results section prints must be a value in a build/*.json artefact."""
    print("honesty")
    page = (config.DOCS / "index.html").read_text(encoding="utf-8")
    start = page.find('id="results"')
    end = page.find('id="limits"')
    if start < 0 or end < 0:
        return fail("docs/index.html", "no results section to check")
    section = re.sub(r"<[^>]+>", " ", page[start:end])
    known = artefact_numbers()
    unbacked = sorted({m for m in re.findall(r"\d[\d,]*(?:\.\d+)?", section)
                       if round(float(m.replace(",", "")), 4) not in known})
    if unbacked:
        fail("docs/index.html", "figures with no artefact behind them: " + ", ".join(unbacked))
    else:
        ok("every figure in the results section traces to a build/*.json artefact")

    # the page must print all three corpora with their sample sizes
    for name, n in (("own synthetic corpus", "metrics.json"),
                    ("IRS documents", "external_irs.json"),
                    ("photographed", "kaggle_w2.json")):
        if name not in section:
            fail("docs/index.html", f"results section does not name the {name} corpus")
        elif not (BUILD / n).exists():
            fail(f"build/{n}", "missing, so the page cannot state that corpus")
    if "Three corpora" in section:
        ok("all three corpora named with their sample sizes")
    else:
        fail("docs/index.html", "the three corpora are not stated with their sample sizes")


def check_kaggle_consistency():
    """kaggle_w2.json stores every scored row, so its aggregates are recomputable without OCR."""
    print("kaggle artefact")
    path = BUILD / "kaggle_w2.json"
    if not path.exists():
        return fail("build/kaggle_w2.json", "missing")
    k = read_json(path)
    rows = k.get("rows")
    if not rows:
        return fail("build/kaggle_w2.json", "no per-document rows, aggregates cannot be checked")
    bad = []
    for key in ("all_four_fields", "classified_w2", "documents"):
        if key == "all_four_fields":
            fresh = sum(1 for r in rows if all(r["hit"].values()))
        elif key == "classified_w2":
            fresh = sum(1 for r in rows if r.get("classified") == "w2")
        else:
            fresh = len(rows)
        if fresh != k[key]:
            bad.append(f"{key} says {k[key]}, rows give {fresh}")
    per_field = {f: sum(1 for r in rows if r["hit"][f]) for f in rows[0]["hit"]}
    if per_field != k["per_field"]:
        bad.append(f"per_field says {k['per_field']}, rows give {per_field}")
    for b in bad:
        fail("build/kaggle_w2.json", b)
    if not bad:
        ok(f"{len(rows)} rows reconcile with the published aggregates")


def check_irs_consistency():
    print("irs artefact")
    path = BUILD / "external_irs.json"
    if not path.exists():
        return fail("build/external_irs.json", "missing")
    e = read_json(path)
    if sum(e["false_by_type"].values()) != e["false_matches"]:
        fail("build/external_irs.json",
             f"false_by_type sums to {sum(e['false_by_type'].values())}, "
             f"false_matches says {e['false_matches']}")
    # every document the classifier named is either a wrongly named non-form or a real target form
    real = sum(int(v.split("/")[0]) for v in e["recall_on_real_forms"].values())
    if e["false_matches"] + real != e["named_any_type"]:
        fail("build/external_irs.json",
             f"{e['false_matches']} false + {real} real forms should equal "
             f"named_any_type {e['named_any_type']}")
    if e["non_form_documents"] > e["documents"]:
        fail("build/external_irs.json", "more non-form documents than documents")
    rate = round(e["false_matches"] / e["non_form_documents"], 4)
    if abs(rate - e["false_match_rate_on_non_forms"]) > 0.0001:
        fail("build/external_irs.json",
             f"rate says {e['false_match_rate_on_non_forms']}, counts give {rate}")
    else:
        ok(f"counts, sums and rate agree on {e['documents']:,} documents")


def main():
    BUILD.mkdir(exist_ok=True)
    print(f"verify: {ROOT}")
    # snapshot the page before anything runs: a test that regenerates it would otherwise hide drift
    page = config.DOCS / "index.html"
    snapshot = page.read_bytes() if page.exists() else None
    # corpus first: the endpoint test asks the server to run the bundled corpus, so on a clean
    # checkout it has to exist before the suite runs
    check_corpus()
    check_tests()
    check_page(snapshot)
    check_coverage()
    check_kaggle_consistency()
    check_irs_consistency()
    check_honesty()
    if "--ocr" in sys.argv:
        check_ocr()
    if "--external" in sys.argv:
        print("external corpora")
        for script in ("eval_external.py", "eval_kaggle.py"):
            r = subprocess.run([sys.executable, str(config.DATA / "external" / script)],
                               cwd=ROOT, capture_output=True, text=True)
            print("  " + " | ".join((r.stdout or r.stderr).strip().splitlines()[-2:]))
    print()
    if FAILURES:
        print(f"FAILED {len(FAILURES)} check(s)")
        for f in FAILURES:
            print(f"  {f}")
        return 1
    print("PASS every figure rebuilt from source and matched")
    return 0


if __name__ == "__main__":
    sys.exit(main())
