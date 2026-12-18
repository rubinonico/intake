"""python run_demo.py

One command, offline, ~10 seconds. Runs the sample documents through the pipeline, builds the
workplan, and regenerates docs/index.html. Writes only into build/ and docs/.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

try:
    from intake import config, plan, render_demo, triage  # noqa: E402
except ImportError as exc:
    # the preflight below cannot run if the import itself fails, and this is the first wall a
    # stranger hits: `python run_demo.py` with the system interpreter instead of the venv.
    win = sys.platform == "win32"
    exe = ".venv\\Scripts\\python.exe" if win else ".venv/bin/python"
    act = "  .venv\\Scripts\\activate" if win else "  source .venv/bin/activate"
    # built outside the f-strings: a backslash inside an f-string expression is a syntax error
    # before Python 3.12, and this file has to parse on 3.10+
    sys.exit(f"{exc.name} is not installed for this interpreter ({sys.executable}).\n\n"
             f"Run it with the project's own:\n  {exe} run_demo.py\n"
             f"or activate the venv first and it will be on PATH:\n{act}\n"
             "If there is no .venv yet: python -m venv .venv, then pip install -r requirements.txt")


def main():
    if not config.STORE.exists():
        sys.exit(f"missing strategy store: {config.STORE}")
    config.BUILD.mkdir(exist_ok=True)
    # a git clone always has docs/ because index.html is committed; a downloaded copy does not
    config.DOCS.mkdir(exist_ok=True)

    src = Path(sys.argv[sys.argv.index("--input") + 1]) if "--input" in sys.argv else config.SAMPLE
    supplied = None
    if "--facts" in sys.argv:
        facts_path = Path(sys.argv[sys.argv.index("--facts") + 1])
        supplied = json.loads(facts_path.read_text(encoding="utf-8"))
    files = sorted(src.glob("*.pdf"), key=lambda p: p.name)
    if not files:
        sys.exit(f"no PDF documents in {src}")

    decisions = config.BUILD / "decisions.jsonl"
    recs = []
    with open(decisions, "w", encoding="utf-8") as fh:
        for f in files:
            rec = triage.decide(f)
            recs.append(rec)
            fh.write(json.dumps(rec) + "\n")

    review = [r for r in recs if r["review"]]
    # an unreadable field must come back empty; the corpus writes XXXX.XX on the page
    invented = [f"{r['doc_id']}.{k}" for r in recs
                for k, v in (r.get("fields") or {}).items()
                if v is not None and "XXXX" in str(v)]
    print(f"source: {src}")
    print(f"{len(recs)} documents · {len(recs) - len(review)} filed · {len(review)} needs a human")
    assert not invented, f"a value was invented on {invented}"

    memo_path = config.BUILD / "client_memo.md"
    text, buckets, facts, n = plan.build(decisions, memo_path, supplied)
    print(f"facts {len(facts)} · applies {len(buckets['applies'])} · "
          f"needs a fact {len(buckets['unknown'])} · ruled out {len(buckets['ruled_out'])}")

    page = render_demo.build(decisions, memo_path, config.DOCS / "index.html")
    print(f"page: {page.relative_to(ROOT)}")
    print("PASS")


if __name__ == "__main__":
    main()
