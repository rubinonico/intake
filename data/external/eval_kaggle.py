"""Kaggle noisy W-2 corpus: another generator, image-only JPEGs, real OCR.

Source: kaggle.com/datasets/mcvishnu1/fake-w2-us-tax-form-dataset (CC0). 2,000 synthetic W-2 forms
with a truth sheet, plus noise-augmented versions (shadow, flare, gravel, fog, rain, snow, rotate,
blur, crop). Downloaded 2026-12-16.

What this measures that the other corpora cannot: field extraction from a photographed, noisy,
single-page W-2 that this project did not draw. Four fields, because four is what the W-2 schema
holds: employer name, employer EIN, box 1 wages, box 2 federal withholding.

Scoring runs the shipped path, `triage.decide`, so the measurement cannot drift from the product.

Run: python data/external/eval_kaggle.py [--n 60]
"""
import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from intake import layout, ocr, triage  # noqa: E402

TRUTH_XLSX = ROOT / "data" / "external" / "truth" / "W2_Truth_and_Noise_DataSet_01.xlsx"
INNER_ZIP = ROOT / "data" / "external" / "inner" / "W2_Noisy_DataSet_01.ZIP"
WORK = ROOT / "build" / "kaggle"

FIELDS = {
    "employer_name": "Employer's Name",
    "employer_ein": "EIN",
    "box1_wages": "Wages, Tips & other Comp",
    "box2_fed_withholding": "Federal Income Tax Witheld",
}


def truth_rows():
    import openpyxl
    wb = openpyxl.load_workbook(TRUTH_XLSX, read_only=True)
    ws = wb["TruthData"]
    rows = ws.iter_rows(values_only=True)
    header = [str(c) if c is not None else "" for c in next(rows)]
    idx = {}
    for key, want in FIELDS.items():
        for i, h in enumerate(header):
            if h.startswith(want[:18]):
                idx[key] = i
                break
    out = {}
    for r in rows:
        if not r or not r[0]:
            continue
        out[str(r[0])] = {k: r[i] for k, i in idx.items()}
    return out


def noise_rows():
    import openpyxl
    wb = openpyxl.load_workbook(TRUTH_XLSX, read_only=True)
    ws = wb["NoiseData"]
    rows = ws.iter_rows(values_only=True)
    header = [str(c) for c in next(rows)]
    out = {}
    for r in rows:
        if not r or not r[0]:
            continue
        flags = [h for h, v in zip(header[1:], r[1:]) if str(v).lower() in ("true", "1")]
        out[str(r[0])] = flags
    return out


def norm_name(s):
    s = re.sub(r"[^A-Za-z0-9 ]", " ", str(s or "")).upper()
    return re.sub(r"\s+", " ", s).strip()


def norm_money(s):
    if s is None:
        return None
    t = re.sub(r"[^0-9.\-]", "", str(s))
    try:
        return round(float(t), 2)
    except ValueError:
        return None


def money_eq(a, b):
    na, nb = norm_money(a), norm_money(b)
    return na is not None and nb is not None and abs(na - nb) < 0.01


def source_files(zf, n):
    """The scoring sample: the heaviest noise first, or the copies already unpacked in build/."""
    truth = truth_rows()
    noise = {Path(k).stem: v for k, v in noise_rows().items()}

    def truth_for(stem):
        return truth.get(stem) or truth.get(stem.replace("_noisy_", "_clean_"))

    if zf is not None:
        names = {Path(nm).stem: nm for nm in zf.namelist() if nm.lower().endswith(".jpg")}
        pool = sorted({k for k in names if truth_for(k)},
                      key=lambda k: (-len(noise.get(k, [])), k))
        step = max(1, len(pool) // n)
        picked = pool[::step][:n]
        return [(k, zf.read(names[k])) for k in picked], noise, truth_for

    cached = sorted(WORK.glob("*.jpg"), key=lambda p: p.name)
    if not cached:
        raise SystemExit(
            f"no sample: neither {INNER_ZIP} nor {WORK}/*.jpg exists. Re-download with:\n"
            '  curl -L -H "Authorization: Bearer $(cat ~/.kaggle/access_token)" \\\n'
            "    -o kaggle-w2.zip https://www.kaggle.com/api/v1/datasets/download/"
            "mcvishnu1/fake-w2-us-tax-form-dataset\n"
            "  then extract W2_Noisy_DataSet_01.ZIP into data/external/inner/")
    return [(p.stem, None) for p in cached], noise, truth_for


def geometry_state(path):
    """Which labels the OCR actually returned, per field, before any filling happens."""
    _text, _src, boxes = ocr.read_boxes(path, force_ocr=True)
    out = {}
    for key, (label, kind) in layout.LABELS["w2"].items():
        lab = layout.find_label(boxes, label)
        val = layout.value_box(boxes, lab, kind) if lab else None
        out[key] = {"label_box": bool(lab), "value_box": bool(val)}
    return out, len(boxes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--out", default=str(ROOT / "build" / "kaggle_w2.json"))
    args = ap.parse_args()

    WORK.mkdir(parents=True, exist_ok=True)
    zf = zipfile.ZipFile(INNER_ZIP) if INNER_ZIP.exists() else None
    if zf is None:
        print(f"using the {len(sorted(WORK.glob('*.jpg'), key=lambda p: p.name))} copies already unpacked in {WORK}")
    files, noise, truth_for = source_files(zf, args.n)

    results = []
    for i, (key, blob) in enumerate(files, 1):
        path = WORK / f"{key}.jpg"
        if blob is not None:
            path.write_bytes(blob)
        want = truth_for(key)
        rec = triage.decide(path)
        got = rec.get("fields") or {}
        geo, n_boxes = geometry_state(path)
        hit = {
            "employer_name": norm_name(got.get("employer_name")) == norm_name(want["employer_name"]),
            "employer_ein": re.sub(r"\D", "", str(got.get("employer_ein") or "")) ==
                            re.sub(r"\D", "", str(want["employer_ein"] or "")),
            "box1_wages": money_eq(got.get("box1_wages"), want["box1_wages"]),
            "box2_fed_withholding": money_eq(got.get("box2_fed_withholding"),
                                             want["box2_fed_withholding"]),
        }
        results.append({
            "file": key, "noise": noise.get(key, []), "classified": rec.get("doctype"),
            "hit": hit, "boxes": n_boxes,
            "geometry": geo,
            "read": {k: got.get(k) for k in FIELDS},
            "truth": {k: want[k] for k in FIELDS},
        })
        if i % 10 == 0:
            print(f"  {i}/{len(files)}", flush=True)

    n = len(results)
    per_field = {k: sum(1 for r in results if r["hit"][k]) for k in FIELDS}
    classified = sum(1 for r in results if r["classified"] == "w2")
    all_four = sum(1 for r in results if all(r["hit"].values()))
    by_noise = {}
    for r in results:
        for flag in r["noise"] or ["none"]:
            b = by_noise.setdefault(flag, {"n": 0, "all_four": 0})
            b["n"] += 1
            b["all_four"] += 1 if all(r["hit"].values()) else 0
    # how far the geometry got: a label box found, a value box found, and the value correct
    geom = {k: {"label_box": sum(1 for r in results if r["geometry"][k]["label_box"]),
                "value_box": sum(1 for r in results if r["geometry"][k]["value_box"]),
                "correct": per_field[k]} for k in FIELDS}

    out = {"corpus": "kaggle mcvishnu1/fake-w2-us-tax-form-dataset", "documents": n,
           "classified_w2": classified, "all_four_fields": all_four,
           "per_field": per_field, "by_noise": by_noise, "geometry": geom,
           "rows": results}
    Path(args.out).write_text(json.dumps(out, indent=1), encoding="utf-8")

    print(f"\ndocuments                {n}")
    print(f"classified as W-2        {classified}/{n}")
    print(f"all four fields exact    {all_four}/{n}")
    for k in FIELDS:
        g = geom[k]
        print(f"  {k:22s} {per_field[k]:2d}/{n} exact   "
              f"label box {g['label_box']:2d}   value box {g['value_box']:2d}")
    print(f"-> {args.out}")


if __name__ == "__main__":
    main()
