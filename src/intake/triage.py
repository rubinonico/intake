"""Intake -> classify -> extract -> typed routing decision, one document at a time.

Every document gets a persisted decision record: chosen slot, probability, the criteria that
produced it, the fields that came back null, and whether it belongs in the review queue.

  python triage.py <dir|file> [--out decisions.jsonl]
"""
import argparse
import json
import re
from pathlib import Path

import difflib
import re as _re

from . import ocr
from . import config
from . import layout

REVIEW_THRESHOLD = config.REVIEW_THRESHOLD
CLIENT = config.CLIENT[0]
YEAR = str(config.YEAR)

MONEY = re.compile(r"-?\d{1,3}(?:,\d{3})*\.\d{2}")

# doctype -> (title keywords, workpaper slot, fields: our key -> label printed on the page)
SCHEMAS = {
    "w2": (("FORM W-2", "WAGE AND TAX STATEMENT"), "Income:Wages",
           {"employer_name": "Employer", "employer_ein": "Employer EIN",
            "box1_wages": "Box 1 Wages, tips, other comp",
            "box2_fed_withholding": "Box 2 Federal income tax withheld"}),
    "1099int": (("FORM 1099-INT",), "Income:Interest",
                {"payer_name": "Payer", "payer_tin": "Payer TIN",
                 "box1_interest": "Box 1 Interest income"}),
    "1099nec": (("FORM 1099-NEC",), "Income:SelfEmployment",
                {"payer_name": "Payer", "payer_tin": "Payer TIN",
                 "box1_nonemployee_comp": "Box 1 Nonemployee compensation"}),
    "1099div": (("FORM 1099-DIV",), "Income:Dividends",
                {"payer_name": "Payer", "payer_tin": "Payer TIN",
                 "box1a_ordinary_div": "Box 1a Total ordinary dividends",
                 "box2a_qualified_div": "Box 2a Qualified dividends"}),
    "k1": (("SCHEDULE K-1",), "Income:Partnership",
           {"partnership_name": "Partnership", "partner_name": "Partner",
            "box1_ordinary_income": "Box 1 Ordinary business income",
            "box19_distributions": "Box 19 Distributions"}),
    "charity": (("CHARITABLE CONTRIBUTION",), "Schedule A:Gifts",
                {"org_name": "Organization", "org_ein": "EIN",
                 "gift_amount": "Gift amount", "gift_date": "Gift date"}),
}
MONEY_FIELDS = {k for s in SCHEMAS.values() for k in s[2] if k != "gift_date"
                and not k.endswith(("_ein", "_tin")) and not k.endswith("_name")}


FORCE_OCR = False


def read_text(path):
    """Text layer when present, local OCR when not (.txt = an already-OCR'd stream)."""
    text, _source = ocr.read(path, force_ocr=FORCE_OCR)
    return text


def _norm(s):
    return _re.sub(r"[^A-Z0-9]", "", s.upper())


def _best_match(hay, needle, step=2):
    """OCR mangles characters ("1099-DV", "DVIDENDS"), so match fuzzily, not by substring."""
    n = len(needle)
    best = 0.0
    for i in range(0, max(1, len(hay) - n + 1), step):
        best = max(best, difflib.SequenceMatcher(None, hay[i:i + n], needle).ratio())
        if best > 0.95:
            break
    return best


# A photographed form does not carry its title where a generated one does. These anchors are the
# box labels, which survive OCR because they are printed large and never abbreviated. They only
# count on a document short enough to be a form: publications and instructions run to dozens of
# pages and quote the same words, which is where the false matches came from.
ANCHORS = {
    "w2": ("Wages, tips, other compensation", "Federal income tax withheld"),
    "1099int": ("Interest income", "Early withdrawal penalty"),
    "1099div": ("Total ordinary dividends", "Qualified dividends"),
    "1099nec": ("Nonemployee compensation",),
    "k1": ("Partner's share of income", "Partner's distributive share"),
}
FORM_MAX_CHARS = 6000


def classify(text):
    head = _norm(text[:400])
    whole = _norm(text) if len(text) <= FORM_MAX_CHARS else ""
    scores = {}
    for doctype, (keywords, _slot, _f) in SCHEMAS.items():
        score = max(_best_match(head, _norm(k)) for k in keywords)
        if whole:
            # one phrase proves nothing: a publication mentions it. Two printed box labels
            # side by side is a form.
            hits = sum(1 for a in ANCHORS.get(doctype, ()) if _norm(a) in whole)
            if hits >= 2:
                score = 1.0
            elif hits == 1:
                score = max(score, 0.6)
        scores[doctype] = score
    doctype, score = max(scores.items(), key=lambda kv: kv[1])
    return doctype if score >= 0.82 else None


def _clean_value(v):
    """Strip dollars and stray spacing — but only collapse spaces inside numeric values,
    because a name with its spaces removed is a different name."""
    v = v.replace("$", "").strip().rstrip(".;")
    if v and re.fullmatch(r"[\d\s,.\-]+", v):
        v = v.replace(" ", "")
    return v or None


def _label_score(line_label, label):
    return difflib.SequenceMatcher(None, _norm(line_label), _norm(label)).ratio()


def extract(text, doctype):
    """Fuzzy label match, one line to at most one field.

    OCR mangles the label and the spacing around the colon, so labels are compared by
    similarity and assigned greedily — a line can never satisfy two fields, which is what
    otherwise lets "Recipient TIN" masquerade as "Payer TIN".
    """
    labels = SCHEMAS[doctype][2]
    lines = [l.strip() for l in text.splitlines() if ":" in l]
    pairs = []
    for key, label in labels.items():
        for idx, line in enumerate(lines):
            head, _, tail = line.partition(":")
            score = _label_score(head, label)
            if score >= 0.82:
                pairs.append((score, key, idx, _clean_value(tail)))
    pairs.sort(reverse=True)

    fields, nulls = {}, []
    used_lines, used_keys = set(), set()
    for score, key, idx, value in pairs:
        if key in used_keys or idx in used_lines or value is None:
            continue
        used_keys.add(key); used_lines.add(idx); fields[key] = value
    for key in labels:
        if key not in fields:
            fields[key] = None
            nulls.append(key)
    for key in list(fields):
        v = fields[key]
        if v and key in MONEY_FIELDS and not MONEY.search(v):
            fields[key] = None; nulls.append(key)
        elif v and key == "gift_date" and not re.fullmatch(r"\d{2}/\d{2}/\d{4}", v):
            fields[key] = None; nulls.append(key)
    return fields, nulls


def plausibility(doctype, fields):
    """Cheap cross-field checks. Returns (score 0..1, notes[])."""
    notes, ok, total = [], 0, 0
    vals = {}
    for k, v in fields.items():
        if k in MONEY_FIELDS and v:
            total += 1
            try:
                vals[k] = float(v.replace(",", ""))
                ok += 1
            except ValueError:
                notes.append(f"{k} not numeric")
    if doctype == "w2" and {"box1_wages", "box2_fed_withholding"} <= vals.keys():
        total += 1
        if 0 <= vals["box2_fed_withholding"] <= vals["box1_wages"]:
            ok += 1
        else:
            notes.append("withholding exceeds wages")
    if doctype == "1099div" and {"box1a_ordinary_div", "box2a_qualified_div"} <= vals.keys():
        total += 1
        if vals["box2a_qualified_div"] <= vals["box1a_ordinary_div"]:
            ok += 1
        else:
            notes.append("qualified dividends exceed ordinary")
    return (ok / total if total else 0.0), notes


def belongs(text, client=CLIENT, year=YEAR):
    """Hand-set likelihoods, not calibrated: name match dominates. Normalised for OCR spacing."""
    hay = _norm(text)
    name_hit = _norm(client) in hay
    year_hit = _norm(f"tax year {year}") in hay
    return (0.97 if name_hit and year_hit else 0.60 if year_hit else 0.03,
            {"client_name_match": name_hit, "year_match": year_hit})


def decide(path):
    text, source, boxes = ocr.read_boxes(path, force_ocr=FORCE_OCR)
    doctype = classify(text)
    rec = {"doc_id": path.stem, "source": str(path), "doctype": doctype, "input": source}
    if doctype is None:
        rec.update(slot=None, p=0.0, review=True, reason="unclassified",
                   criteria={"type_match": 0.0}, fields={}, nulls=[])
        return rec

    slot = SCHEMAS[doctype][1]
    fields, nulls = extract(text, doctype)
    # a form prints its label small and its value under it, with no colon: the line path cannot see
    # that, so the boxes fill in whatever it left empty
    if boxes:
        fields, nulls = layout.fill(fields, boxes, doctype)
    required = len(fields)
    found = required - len(nulls)
    plaus, notes = plausibility(doctype, fields)

    # weighted, transparent: type certainty is high once classified by form title,
    # but a missing required field is a hard cap — that document cannot be filed blind.
    p = 0.45 * 1.0 + 0.40 * (found / required) + 0.15 * plaus
    if nulls:
        p = min(p, 0.60)
    p = round(min(p, 0.99), 3)
    bp, bnotes = belongs(text)

    # a plausibility note is a failed cross-field check: it queues for review even when p is high,
    # because a present-but-wrong number is the failure that actually reaches a return.
    rec.update(slot=slot, p=p, review=p < REVIEW_THRESHOLD or bool(notes),
               reason="missing " + ",".join(nulls) if nulls else
                      ("; ".join(notes) or "all required fields read"),
               criteria={"type_match": 1.0, "fields_found": round(found / required, 3),
                         "plausibility": round(plaus, 3)},
               fields=fields, nulls=nulls, belongs_p=bp, belongs_notes=bnotes)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--out", default="out/decisions.jsonl")
    ap.add_argument("--ocr", action="store_true", help="ignore text layers, OCR every page")
    ap.add_argument("--force", action="store_true", help="overwrite an existing --out file")
    a = ap.parse_args()
    global FORCE_OCR
    FORCE_OCR = a.ocr
    t = Path(a.target)
    files = sorted(t.glob("*.pdf"), key=lambda p: p.name) if t.is_dir() else [t]
    out = Path(a.out)
    # two concurrent runs share one path and the loser silently wins: refuse rather than clobber
    if out.exists() and not a.force:
        raise SystemExit(f"{out} already exists — pass --force to overwrite")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for f in files:
            fh.write(json.dumps(decide(f)) + "\n")
    recs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    flagged = [r for r in recs if r["review"]]
    print(f"documents {len(recs)}  queued for review {len(flagged)}  -> {out}")
    for r in flagged[:6]:
        print(f"  {r['doc_id']:22} p={r['p']:.2f}  {r['reason']}")


if __name__ == "__main__":
    main()
