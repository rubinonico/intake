"""Geometry extraction: match the printed label box, then take the value box beside or below it.

`triage.extract` reads text lines and needs `label: value` on one physical line. A generated PDF
prints that. A photographed form does not: it prints the label small inside a box and the value
underneath it, with no colon anywhere, so the line split finds nothing and every field comes back
null. This module reads the OCR boxes instead of the text.

Only W-2 labels are listed. The other five schemas are measured on documents this project draws,
where the line path already reads every undamaged field, so adding labels there would be code with
no measurement behind it.
"""
import re

# doctype -> field -> (label printed on the form, what a value for it looks like)
LABELS = {
    "w2": {
        "employer_name": ("Employer's name, address, and ZIP code", "name"),
        "employer_ein": ("Employer identification number", "ein"),
        "box1_wages": ("Wages, tips, other compensation", "money"),
        "box2_fed_withholding": ("Federal income tax withheld", "money"),
    },
}

MONEY = re.compile(r"-?\d{1,3}(?:,\d{3})*\.\d{2}")
EIN = re.compile(r"\d{2}-?\d{7}")
LABEL_MIN = 0.70          # fuzzy score a box must reach to count as the label
REACH = 4.0               # how far to look, in multiples of the label's own height


def _norm(s):
    return re.sub(r"[^A-Z0-9]", "", str(s).upper())


def _fuzzy(a, b):
    """Character overlap score that tolerates OCR spacing and case loss."""
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio()


def kind_ok(text, kind):
    t = str(text).strip()
    if kind == "money":
        return bool(MONEY.search(t.replace("$", "")))
    if kind == "ein":
        return bool(EIN.search(t))
    if kind == "name":
        return bool(re.search(r"[A-Za-z]{2}", t)) and not MONEY.search(t)
    return True


def find_label(boxes, label):
    """The box that best matches a printed label, or None."""
    best = (0.0, None)
    for i, b in enumerate(boxes):
        s = _fuzzy(b["text"], label)
        if s > best[0]:
            best = (s, i)
    return boxes[best[1]] if best[0] >= LABEL_MIN else None


def value_box(boxes, lab, kind):
    """Nearest box to the right of the label on its line, else the nearest box below it.

    Distance is measured in label heights so the two directions are comparable, and the search
    stops at REACH so a label at the bottom of the page cannot grab a value from another box.
    """
    h = max(lab["y1"] - lab["y0"], 1.0)
    pick = (float("inf"), None)
    for b in boxes:
        if b is lab or not kind_ok(b["text"], kind):
            continue
        overlap = min(b["y1"], lab["y1"]) - max(b["y0"], lab["y0"])
        right = b["x0"] - lab["x1"]
        if overlap > 0.5 * min(h, b["y1"] - b["y0"]) and -2 <= right <= REACH * h:
            pick = min(pick, (right / h, b))
            continue
        across = min(b["x1"], lab["x1"]) - max(b["x0"], lab["x0"])
        below = b["y0"] - lab["y1"]
        if across > 0.3 * (lab["x1"] - lab["x0"]) and -2 <= below <= REACH * h:
            pick = min(pick, (below / h, b))
    return pick[1]


def clean(text):
    v = str(text).replace("$", "").strip().rstrip(".;:")
    if re.fullmatch(r"[\d\s,.\-]+", v):
        v = v.replace(" ", "")
    return v or None


def fill(fields, boxes, doctype):
    """Fill only the fields the line path left empty. Returns (fields, nulls)."""
    labels = LABELS.get(doctype)
    if not labels or not boxes:
        return fields, [k for k, v in fields.items() if v is None]
    for key, (label, kind) in labels.items():
        if fields.get(key):
            continue
        lab = find_label(boxes, label)
        if not lab:
            continue
        val = value_box(boxes, lab, kind)
        if not val:
            continue
        v = clean(val["text"])
        if v and kind_ok(v, kind):
            fields[key] = v
    return fields, [k for k, v in fields.items() if v is None]
