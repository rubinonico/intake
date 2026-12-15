"""Parse the Lindy Wealth tax-strategy dump into SQLite. Rules only, no model."""
import re
import sqlite3
from pathlib import Path

from .. import config
ROOT = config.ROOT
RAW = ROOT / "raw" / "tax-strategy-database.md"
DB = config.STORE

FIELD_RE = re.compile(r"^- ([A-Za-z0-9 '()/.%&\-]+): (.*)$")
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def clean(s):
    return re.sub(r"\s+", " ", s).strip()


def parse():
    text = RAW.read_text(encoding="utf-8").replace("\r\n", "\n")
    rows, cur, section = [], None, ""

    for line in text.split("\n"):
        if line.startswith("### "):
            if cur:
                rows.append(cur)
            m = LINK_RE.search(line)
            cur = {"title": clean(m.group(1)) if m else clean(line[4:]),
                   "url": m.group(2) if m else "", "summary": "", "fields": {},
                   "section": section}
            continue
        if line.startswith("## ") and not line.startswith("### "):
            section = clean(line[3:])
            continue
        if cur is None:
            continue
        if line.startswith("- "):
            m = FIELD_RE.match(line)
            if m:
                cur["fields"][m.group(1).strip()] = clean(m.group(2))
            continue
        if line.strip() and not cur["summary"]:
            cur["summary"] = clean(line)
    if cur:
        rows.append(cur)
    return rows


def to_rows(parsed):
    out = []
    for r in parsed:
        f = r["fields"]
        law = f.get("The law", "")
        cites = [clean(c) for c, _ in LINK_RE.findall(law)] or [clean(law)]
        cites = [c for c in dict.fromkeys(cites) if c and c.lower() != "none"]
        risk, summary = f.get("Risk rating", ""), r["summary"]
        promoted = ("doesn't work the way it's sold" in summary
                    or risk.lower().startswith(("doesn", "not law", "expired")))
        out.append({
            "title": r["title"], "url": r["url"], "section": r["section"],
            "summary": summary, "benefit": f.get("Benefit", ""),
            "notes": f.get("Notes", ""), "in_2026": f.get("In 2026", ""),
            "in_2027": f.get("In 2027", ""), "who_for": f.get("Who it's for", ""),
            "deadline": f.get("Deadline", ""), "who_does": f.get("Who does it", ""),
            "benefit_type": f.get("Type of benefit", ""), "risk": risk,
            "irc": "; ".join(cites), "is_promoted": int(promoted),
            "field_count": len(f),
        })
    return out


def build(rows):
    DB.parent.mkdir(parents=True, exist_ok=True)
    if DB.exists():
        DB.unlink()
    con = sqlite3.connect(DB)
    cols = list(rows[0])
    con.execute(f"CREATE TABLE strategies ({', '.join(cols)})")
    con.executemany(f"INSERT INTO strategies VALUES ({', '.join('?' * len(cols))})",
                    [[r[c] for c in cols] for r in rows])
    con.execute("CREATE INDEX ix_sec ON strategies(section)")
    con.commit()
    return con


def stats(con):
    one = lambda s, *a: con.execute(s, a).fetchone()[0]
    return {
        "rows": one("SELECT COUNT(*) FROM strategies"),
        "sections": one("SELECT COUNT(DISTINCT section) FROM strategies"),
        "with_irc": one("SELECT COUNT(*) FROM strategies WHERE irc != ''"),
        "with_benefit": one("SELECT COUNT(*) FROM strategies WHERE benefit != ''"),
        "with_deadline": one("SELECT COUNT(*) FROM strategies WHERE deadline != ''"),
        "promoted": one("SELECT COUNT(*) FROM strategies WHERE is_promoted=1"),
        "promoted_in_scheme_section": one(
            "SELECT COUNT(*) FROM strategies WHERE is_promoted=1 AND section='Schemes to avoid'"),
    }


if __name__ == "__main__":
    rows = to_rows(parse())
    assert len(rows) == 405, f"expected 405, got {len(rows)}"
    assert all(r["title"] and r["section"] for r in rows), "missing title/section"
    con = build(rows)
    for k, v in stats(con).items():
        print(f"{k:28} {v}")
    print("by section:", dict(con.execute(
        "SELECT section, COUNT(*) FROM strategies GROUP BY section ORDER BY COUNT(*) DESC")))
    print("db:", DB)
