"""Generate a synthetic tax-document corpus (PDFs with a text layer + .txt variants).

Nothing real: fictional client, fictional payers, seeded RNG. Ground truth is written beside it.
"""
import json
import random
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "corpus"
RNG = random.Random(20261214)

CLIENT = ("SAMPLE TAXPAYER", "100 EXAMPLE WAY, NAPLES FL 00000", "***-**-0000")
YEAR = 2026

MONEY_FIELDS = {"box1_wages", "box2_fed_withholding", "box1_interest", "box1_nonemployee_comp",
                "box1a_ordinary_div", "box2a_qualified_div", "box1_ordinary_income",
                "box19_distributions", "gift_amount"}
TYPES = {"w2": 20, "1099int": 20, "1099nec": 20, "1099div": 20, "k1": 20, "charity": 20}


def money(lo, hi):
    return f"{RNG.randint(lo, hi):,}.{RNG.randint(0,99):02d}"


def per_type(doc_id, doctype, client, year):
    name, addr, ssn = client
    payer = RNG.choice(["MERIDIAN HEALTH GROUP", "COASTLINE PROPERTIES LLC", "BAYCARE INC",
                        "GULFCOAST IMAGING PA", "FIFTH THIRD BANK", "VANGUARD BROKERAGE",
                        "NAPLES COMMUNITY FOUNDATION", "SUNSHINE HOLDINGS LP"])
    tin = f"{RNG.randint(10,99)}-{RNG.randint(1000000,9999999)}"
    if doctype == "w2":
        return {"employer_name": payer, "employer_ein": tin, "box1_wages": money(48000, 140000),
                "box2_fed_withholding": money(3000, 22000)}
    if doctype == "1099int":
        return {"payer_name": payer, "payer_tin": tin, "box1_interest": money(120, 9000)}
    if doctype == "1099nec":
        return {"payer_name": payer, "payer_tin": tin, "box1_nonemployee_comp": money(600, 48000)}
    if doctype == "1099div":
        ordv = RNG.randint(5000, 1200000)     # cents; qualified must be a subset of ordinary
        return {"payer_name": payer, "payer_tin": tin,
                "box1a_ordinary_div": f"{ordv//100:,}.{ordv%100:02d}",
                "box2a_qualified_div": f"{int(ordv*RNG.uniform(0.35,1.0))//100:,}."
                                       f"{int(ordv*RNG.uniform(0.35,1.0))%100:02d}"}
    if doctype == "k1":
        return {"partnership_name": payer, "partner_name": name,
                "box1_ordinary_income": money(-9000, 60000),
                "box19_distributions": money(0, 30000)}
    return {"org_name": payer, "org_ein": tin, "gift_amount": money(25, 5000),
            "gift_date": f"{RNG.randint(1,12):02d}/{RNG.randint(1,28):02d}/{year}"}


LABELS = {
    "w2": [("Employee", None), ("Employer", "employer_name"), ("Employer EIN", "employer_ein"),
           ("Box 1 Wages, tips, other comp", "box1_wages"),
           ("Box 2 Federal income tax withheld", "box2_fed_withholding")],
    "1099int": [("Payer", "payer_name"), ("Payer TIN", "payer_tin"),
                ("Box 1 Interest income", "box1_interest")],
    "1099nec": [("Payer", "payer_name"), ("Payer TIN", "payer_tin"),
                ("Box 1 Nonemployee compensation", "box1_nonemployee_comp")],
    "1099div": [("Payer", "payer_name"), ("Payer TIN", "payer_tin"),
                ("Box 1a Total ordinary dividends", "box1a_ordinary_div"),
                ("Box 2a Qualified dividends", "box2a_qualified_div")],
    "k1": [("Partnership", "partnership_name"), ("Partner", "partner_name"),
           ("Box 1 Ordinary business income", "box1_ordinary_income"),
           ("Box 19 Distributions", "box19_distributions")],
    "charity": [("Organization", "org_name"), ("EIN", "org_ein"),
                ("Gift amount", "gift_amount"), ("Gift date", "gift_date")],
}

TITLES = {"w2": "FORM W-2 WAGE AND TAX STATEMENT", "1099int": "FORM 1099-INT INTEREST INCOME",
          "1099nec": "FORM 1099-NEC NONEMPLOYEE COMPENSATION",
          "1099div": "FORM 1099-DIV DIVIDENDS AND DISTRIBUTIONS",
          "k1": "SCHEDULE K-1 (FORM 1065)", "charity": "CHARITABLE CONTRIBUTION RECEIPT"}


def swap_digits(s):
    """OCR-style transposition: two digits in the middle come back in the wrong order."""
    d = [c for c in s if c.isdigit()]
    if len(d) < 4:
        return s
    i = 1
    d[i], d[i + 1] = d[i + 1], d[i]
    out, k = [], 0
    for c in s:
        if c.isdigit():
            out.append(d[k]); k += 1
        else:
            out.append(c)
    return "".join(out)


def lines(doc_id, doctype, client, year, fields, degrade=None, transpose=None):
    name, addr, ssn = client
    out = [TITLES[doctype], f"Tax year {year}", "", f"Recipient: {name}", addr,
           f"Recipient TIN: {ssn}", ""]
    for label, key in LABELS[doctype]:
        if key is None:
            out.append(f"{label}: {name}")
        elif degrade and key == degrade:
            out.append(f"{label}: XXXX.XX")          # unreadable on the page
        elif transpose and key == transpose:
            out.append(f"{label}: {swap_digits(fields[key])}")   # plausible, wrong
        else:
            out.append(f"{label}: {fields[key]}")
    out += ["", f"Document ID {doc_id}"]
    return out


def write_pdf(path, text_lines):
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for ln in text_lines:
        page.insert_text((72, y), ln, fontsize=10, fontname="helv")
        y += 18
    doc.save(path)
    doc.close()


def main():
    OUT.mkdir(exist_ok=True)
    truth, degraded, foreign, corrupted = [], [], [], []
    n = 0
    for doctype, count in TYPES.items():
        for i in range(count):
            n += 1
            doc_id = f"{doctype.upper()}-{i+1:03d}"
            fields = per_type(doc_id, doctype, CLIENT, YEAR)
            deg, trans = None, None
            if i % 5 == 0:                            # every 5th doc has one unreadable field
                numeric = [k for k in fields if any(ch.isdigit() for ch in fields[k])
                           and k not in ("payer_tin", "employer_ein", "org_ein")]
                deg = numeric[-1] if numeric else None
                if deg:
                    degraded.append(doc_id)
            elif i in (2, 7):                         # two per type carry a transposed digit
                numeric = [k for k in fields if k in MONEY_FIELDS]
                trans = numeric[0] if numeric else None
                if trans:
                    corrupted.append(doc_id)
            body = lines(doc_id, doctype, CLIENT, YEAR, fields, deg, trans)
            write_pdf(OUT / f"{doc_id}.pdf", body)
            (OUT / f"{doc_id}.txt").write_text("\n".join(body), encoding="utf-8")
            truth.append({"doc_id": doc_id, "doctype": doctype, "client": CLIENT[0],
                          "year": YEAR, "fields": fields, "degraded_field": deg,
                          "corrupted_field": trans})

    # 12 documents for a different client/year: the "does this even belong here?" set
    other = ("OTHER TAXPAYER", "200 EXAMPLE WAY, NAPLES FL 00000", "***-**-9999")
    for doctype in TYPES:
        for i in range(2):
            doc_id = f"FOREIGN-{doctype.upper()}-{i+1}"
            fields = per_type(doc_id, doctype, other, YEAR - 1)
            body = lines(doc_id, doctype, other, YEAR - 1, fields)
            write_pdf(OUT / f"{doc_id}.pdf", body)
            (OUT / f"{doc_id}.txt").write_text("\n".join(body), encoding="utf-8")
            truth.append({"doc_id": doc_id, "doctype": doctype, "client": other[0],
                          "year": YEAR - 1, "fields": fields, "degraded_field": None,
                          "foreign": True})
            foreign.append(doc_id)

    (ROOT / "data" / "synthetic" / "ground_truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
    print(f"documents {len(truth)}  pdf+txt in {OUT}")
    print(f"degraded {len(degraded)}  corrupted {len(corrupted)}  foreign {len(foreign)}")


if __name__ == "__main__":
    main()
