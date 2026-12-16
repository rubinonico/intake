"""Out-of-domain test: 2,885 real IRS documents, none of them written by this project.

Source: huggingface.co/datasets/TrevorJS/irs-forms (IRS forms, instructions and publications,
text layer only, downloaded 2026-12-16). Public domain US government works.

Why this matters: every number in RESULTS.md comes from a corpus this project generated, so those
figures measure plumbing, not reality. This corpus was produced by someone else, from real IRS
PDFs, and carries no labels for our fields. What it can measure honestly:

  1. False-match rate. A publication is not a W-2. If the classifier names one, that is a wrong
     answer a preparer would act on.
  2. Whether form-versus-instructions is distinguishable at all, which it is not by design: the
     classifier matches labels, and the instructions for Form W-2 are full of the words "Form W-2".

Ground truth here is the filename convention, which is reliable for f*/p*/i* and is stated.
Run: python data/external/eval_external.py
"""
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from intake import triage  # noqa: E402

PARQUET = ROOT / "data" / "external" / "irs-forms" / "train.parquet"

# which filenames are the forms this project claims to read
FORM_TRUTH = {
    "fw2": "w2", "fw2c": "w2", "fw2gu": "w2", "fw2vi": "w2", "fw2as": "w2", "fw2g": "w2",
    "f1099int": "1099int", "f1099div": "1099div", "f1099nec": "1099nec",
}


def truth_for(name):
    stem = name.lower().replace(".pdf", "")
    stem = re.sub(r"_\d+$", "", stem)
    if stem in FORM_TRUTH:
        return FORM_TRUTH[stem]
    if stem.startswith(("p", "i", "n", "fss", "iss", "fct", "pcir", "ict", "it")):
        return "other"
    return "other"


def kind_for(name):
    stem = name.lower()
    if re.match(r"i[a-z0-9]", stem):
        return "instructions"
    if stem.startswith("p"):
        return "publication"
    if re.match(r"f[a-z0-9]", stem):
        return "form"
    return "other"


def main():
    import pyarrow.parquet as pq
    table = pq.read_table(PARQUET)
    cols = table.to_pydict()

    rows = []
    for name, pages in zip(cols["file_name"], cols["text"]):
        text = "\n".join(pages or [])
        doctype = triage.classify(text)
        rows.append({"file": name, "truth": truth_for(name), "kind": kind_for(name),
                     "got": doctype, "chars": len(text)})

    total = len(rows)
    by_kind = collections.Counter(r["kind"] for r in rows)
    named = [r for r in rows if r["got"]]
    false_hits = [r for r in rows if r["got"] and r["truth"] == "other"]
    other_total = sum(1 for r in rows if r["truth"] == "other")

    recall = {}
    for t in set(FORM_TRUTH.values()):
        want = [r for r in rows if r["truth"] == t]
        hit = [r for r in want if r["got"] == t]
        recall[t] = (len(hit), len(want))

    instr_named = collections.Counter(r["got"] for r in rows
                                      if r["kind"] == "instructions" and r["got"])
    pub_named = collections.Counter(r["got"] for r in rows
                                    if r["kind"] == "publication" and r["got"])
    false_by_type = collections.Counter(r["got"] for r in false_hits)
    examples = [(r["file"], r["got"], r["chars"]) for r in false_hits[:12]]

    out = {
        "corpus": "TrevorJS/irs-forms",
        "documents": total,
        "by_kind": dict(by_kind),
        "named_any_type": len(named),
        "false_matches": len(false_hits),
        "false_match_rate_on_non_forms": round(len(false_hits) / other_total, 4) if other_total else None,
        "non_form_documents": other_total,
        "false_by_type": dict(false_by_type),
        "instructions_named": dict(instr_named),
        "publications_named": dict(pub_named),
        "recall_on_real_forms": {k: f"{v[0]}/{v[1]}" for k, v in recall.items()},
        "examples": examples,
    }
    dest = ROOT / "build" / "external_irs.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(out, indent=1), encoding="utf-8")

    print(f"documents               {total}")
    print(f"  forms / instructions / publications / other  "
          f"{by_kind['form']} / {by_kind['instructions']} / {by_kind['publication']} / {by_kind['other']}")
    print(f"named as a known type   {len(named)}")
    print(f"false matches           {len(false_hits)} of {other_total} non-form documents "
          f"({out['false_match_rate_on_non_forms']:.2%})")
    print(f"  by assigned type      {dict(false_by_type)}")
    print(f"  instructions named    {dict(instr_named)}")
    print(f"  publications named    {dict(pub_named)}")
    print("recall on the forms this project claims to read:")
    for k, v in sorted(recall.items()):
        print(f"  {k:9s} {v[0]}/{v[1]}")
    print(f"-> {dest.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
