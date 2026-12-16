"""Documents in, workplan out.

Documents give you facts; they do not give you a plan. This stage assembles only the facts the
documents can actually carry, marks each one as read / inferred / supplied, runs the eligibility
predicates from the strategy layer, and returns three lists: what applies, what needs one more
fact, and what is ruled out.

Nothing here computes a tax figure. Benefit amounts are quoted from the pinned 2026 source and
labelled as such; MAGI is never derived, because it cannot be.
"""
import json
import sqlite3

from . import config
from .strategy.predicates import PREDICATES

READ = "read"
INFERRED = "inferred"
SUPPLIED = "supplied"


def _money(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def facts_from_documents(recs):
    """Returns (facts, provenance, classes). A document proves a field, not a status."""
    facts, prov, kind = {}, {}, {}

    def put(key, value, doc, cls):
        if value is None:
            return
        if cls == READ and key in facts:
            facts[key] += value
        else:
            facts[key] = value
        prov.setdefault(key, []).append(doc)
        kind[key] = cls

    for r in recs:
        if r.get("review"):
            continue                                    # unresolved documents prove nothing
        f, dt, doc = r.get("fields") or {}, r.get("doctype"), r["doc_id"]
        if dt == "w2":
            put("earned_income", _money(f.get("box1_wages")), doc, READ)
            put("fed_withholding", _money(f.get("box2_fed_withholding")), doc, READ)
            put("w2_employee", True, f"{doc} (W-2 present)", INFERRED)
        elif dt == "1099int":
            put("interest", _money(f.get("box1_interest")), doc, READ)
            put("has_taxable_brokerage", True, f"{doc} (brokerage account present)", INFERRED)
        elif dt == "1099div":
            put("dividends", _money(f.get("box1a_ordinary_div")), doc, READ)
            put("has_taxable_brokerage", True, f"{doc} (brokerage account present)", INFERRED)
        elif dt == "1099nec":
            put("net_business_profit", _money(f.get("box1_nonemployee_comp")), doc, READ)
            put("self_employed", True, f"{doc} (1099-NEC present)", INFERRED)
        elif dt == "k1":
            put("net_business_profit", _money(f.get("box1_ordinary_income")), doc, READ)
            put("is_owner", True, f"{doc} (K-1 present)", INFERRED)
        elif dt == "charity":
            put("charitable", _money(f.get("gift_amount")), doc, READ)

    # gross receipts, not MAGI: MAGI needs above-the-line adjustments, retirement and HSA
    # deductions, K-1 box 19 and capital gains, none of which these documents carry.
    if "earned_income" in facts or "net_business_profit" in facts:
        facts["gross_receipts"] = round(
            facts.get("earned_income", 0) + facts.get("net_business_profit", 0)
            + facts.get("interest", 0) + facts.get("dividends", 0))
        prov["gross_receipts"] = ["inferred: wages + business + interest + dividends"]
        kind["gross_receipts"] = INFERRED
    return facts, prov, kind


def evaluate(facts, con):
    buckets = {"applies": [], "unknown": [], "ruled_out": []}
    for row in con.execute("SELECT * FROM strategies"):
        fn = PREDICATES.get(row["title"])
        if not fn:
            continue
        verdict, why = fn(facts)
        item = (row["title"], row["benefit"] or "–", row["irc"], why)
        if verdict is True:
            buckets["applies"].append(item)
        elif verdict is None:
            buckets["unknown"].append(item)
        else:
            buckets["ruled_out"].append(item)
    total = con.execute("SELECT COUNT(*) FROM strategies").fetchone()[0]
    return buckets, total


def render(recs, buckets, total, facts, prov, kind):
    resolved = [r for r in recs if not r.get("review")]
    out = ["# Workplan", "",
           f"Documents supplied: {len(recs)} · resolved: {len(resolved)} · "
           f"in the review pile: {len(recs) - len(resolved)}", "",
           "## What the documents carry", "",
           "_read = taken from a field · inferred = a named rule over a document · "
           "supplied = a human typed it_", ""]
    for k in sorted(facts):
        v = facts[k]
        shown = f"{v:,}" if isinstance(v, (int, float)) else str(v)
        out.append(f"- **{k}** = {shown} _({kind[k]})_")
        out.append(f"  - from {', '.join(sorted(set(prov.get(k, []))))}")
    out += ["", f"**Coverage:** {len(PREDICATES)} of {total} strategies are machine-evaluated "
                f"here ({total - len(PREDICATES)} are stored and browsable, not evaluated).", ""]

    out += [f"## Applies ({len(buckets['applies'])})", ""]
    for t, ben, irc, why in buckets["applies"]:
        out += [f"- **{t}** — {ben} · IRC {irc}", f"  - {why}",
                "  - figure quoted from the 2026 source; confirm currency before relying on it"]
    out += ["", f"## Needs one fact first ({len(buckets['unknown'])})", ""]
    for t, ben, irc, why in buckets["unknown"]:
        out += [f"- **{t}** — {ben} · IRC {irc}", f"  - {why}"]
    out += ["", f"## Ruled out ({len(buckets['ruled_out'])})", ""]
    for t, ben, irc, why in buckets["ruled_out"]:
        out.append(f"- {t} — {why}")

    # the door: this list is the form a person fills in. Each key is one question to the client.
    asked = {}
    for _t, _b, _i, why in buckets["unknown"]:
        if why.startswith("need "):
            for k in why[5:].split(", "):
                asked[k] = asked.get(k, 0) + 1
    if asked:
        ranked = sorted(asked.items(), key=lambda kv: (-kv[1], kv[0]))
        out += ["", "## Ask the client for", "",
                " · ".join(f"`{k}` ({n})" for k, n in ranked), "",
                "Type the answers into a JSON object and re-run with `--facts <file>`. Each answer "
                "is labelled `supplied` on this workplan, and every strategy it unblocks moves out "
                "of the list above."]

    out += ["", "---",
            "Education, not advice. Every 'needs one fact' line is a question for the client, "
            "not a gap for the model to fill."]
    return "\n".join(out)


def build(decisions_path, out_path, supplied=None):
    recs = [json.loads(l) for l in open(decisions_path, encoding="utf-8") if l.strip()]
    foreign = [r["doc_id"] for r in recs
               if not (r.get("belongs_notes") or {}).get("client_name_match")]
    recs = [r for r in recs if r["doc_id"] not in foreign]
    con = sqlite3.connect(config.STORE)
    con.row_factory = sqlite3.Row
    facts, prov, kind = facts_from_documents(recs)
    # The documents ran out. A person is now looking at the paper, so what they type overrides a
    # value the pipeline read, and it is labelled `supplied` rather than `read` on the workplan.
    for key, value in (supplied or {}).items():
        if value is None or key.startswith("_"):     # a "_" key is a note to the reader, not a fact
            continue
        facts[key] = value
        prov[key] = ["typed by a human"]
        kind[key] = SUPPLIED
    buckets, total = evaluate(facts, con)
    text = render(recs, buckets, total, facts, prov, kind)
    with open(out_path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    return text, buckets, facts, len(recs)
