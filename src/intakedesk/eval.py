"""Score the pipeline against ground truth. Reports field-level, not vibes-level.

  python eval.py
"""
import argparse
import json
from pathlib import Path

from . import config
ROOT = config.ROOT



def brier(ps, ys):
    return sum((p - y) ** 2 for p, y in zip(ps, ys)) / len(ps)


def main(src="build/decisions.jsonl", dst="build/metrics.json"):
    truth = {d["doc_id"]: d for d in json.loads(config.GROUND_TRUTH.read_text(encoding="utf-8"))}
    recs = [json.loads(l) for l in (ROOT / src).read_text(encoding="utf-8").splitlines()]
    assert len(recs) == len(truth) == 132, (len(recs), len(truth))

    type_ok = slot_ok = 0
    field_total = field_ok = 0
    field_total_all = field_ok_all = 0
    undamaged_total = undamaged_ok = 0
    ws_total = ws_ok = 0
    miss_by_field = {}
    for r in recs:
        t = truth[r["doc_id"]]
        type_ok += r["doctype"] == t["doctype"]
        slot_ok += bool(r["slot"])
        for k, v in t["fields"].items():
            got = r["fields"].get(k)
            field_total_all += 1
            field_ok_all += got == v
            if t["degraded_field"]:
                continue
            field_total += 1
            field_ok += got == v
            if got == v:
                ws_total += 1; ws_ok += 1
            else:
                ws_total += 1
                ws_ok += int((got or "").replace(" ", "") == v.replace(" ", ""))
                miss_by_field[k] = miss_by_field.get(k, 0) + 1
            if not t.get("corrupted_field"):
                undamaged_total += 1
                undamaged_ok += got == v

    degraded = {d for d, t in truth.items() if t["degraded_field"]}
    corrupted_all = {d for d, t in truth.items() if t.get("corrupted_field")}
    clean = set(truth) - degraded - corrupted_all
    flagged = {r["doc_id"] for r in recs if r["review"]}
    tp = len(flagged & degraded)
    fp = len(flagged & clean)

    corrupted = {d for d, t in truth.items() if t.get("corrupted_field")}
    caught = {r["doc_id"] for r in recs if r["review"]} & corrupted
    silent = 0
    noted = 0
    for r in recs:
        t = truth[r["doc_id"]]
        cf = t.get("corrupted_field")
        if not cf:
            continue
        if r["fields"].get(cf) is not None and r["fields"].get(cf) != t["fields"][cf]:
            silent += 1
            noted += "not numeric" in r["reason"] or "exceed" in r["reason"]

    ps = [r["belongs_p"] for r in recs]
    ys = [0 if truth[r["doc_id"]].get("foreign") else 1 for r in recs]
    base = sum(ys) / len(ys)
    b_model, b_base = brier(ps, ys), brier([base] * len(ys), ys)
    skill = 1 - b_model / b_base

    m = {
        "documents": len(recs),
        "doctype_accuracy": round(type_ok / len(recs), 4),
        "slot_assigned_accuracy": round(slot_ok / len(recs), 4),
        "field_exact_match_undamaged": round(undamaged_ok / undamaged_total, 4),
        "field_exact_match_damaged_included": round(field_ok / field_total, 4),
        "field_exact_match_all": round(field_ok_all / field_total_all, 4),
        "field_count": field_total_all,
        "field_exact_match_whitespace_insensitive": round(ws_ok / ws_total, 4),
        "misses_by_field": dict(sorted(miss_by_field.items(), key=lambda kv: -kv[1])),
        "degraded_docs": len(degraded),
        "review_queue_recall": round(tp / len(degraded), 4),
        "review_queue_false_flags": fp,
        "review_queue_precision": round(tp / max(len(flagged), 1), 4),
        "corrupted_docs": len(corrupted),
        "corrupted_flagged_by_confidence": len(caught),
        "corrupted_silently_wrong": silent,
        "corrupted_with_crosscheck_note": noted,
        "belongs_brier_model": round(b_model, 4),
        "belongs_brier_base": round(b_base, 4),
        "belongs_brier_skill": round(skill, 4),
        "base_rate": round(base, 4),
    }
    (ROOT / dst).write_text(json.dumps(m, indent=1), encoding="utf-8")
    for k, v in m.items():
        print(f"{k:44} {v}")

    # the failures must be visible, not averaged away
    wrong = [(r["doc_id"], t["degraded_field"], r["fields"].get(t["degraded_field"]))
             for r in recs
             for t in [truth[r["doc_id"]]] if t["degraded_field"]
             and r["fields"].get(t["degraded_field"]) is not None][:5]
    print("degraded-field leakage (must be empty):", wrong)
    assert not wrong, "an unreadable field was filled in anyway"
    assert fp == 0, f"{fp} clean documents were queued for review"
    return m


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--decisions", default="out/decisions.jsonl")
    ap.add_argument("--metrics", default="out/metrics.json")
    a = ap.parse_args()
    main(a.decisions, a.metrics)
