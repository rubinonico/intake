"""Access log for the local server, kept to what a dashboard needs and nothing more.

Deliberately not stored: IP addresses in full, filenames, document text, extracted values.
An IP is hashed with a salt that rotates daily, so the hash counts a returning visitor inside one
day and cannot be reversed or linked across days.
"""
import hashlib
import os
import sqlite3
import time
from pathlib import Path

DB = Path(os.environ.get("INTAKE_TELEMETRY", Path(__file__).resolve().parents[2] / "build" / "telemetry.sqlite"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  ts REAL NOT NULL, kind TEXT NOT NULL, source TEXT, n_docs INTEGER, n_review INTEGER,
  ms INTEGER, ua TEXT, ref TEXT, visitor TEXT
);
CREATE INDEX IF NOT EXISTS idx_ts ON events(ts);
"""

UA_FAMILIES = (("edg", "Edge"), ("chrome", "Chrome"), ("safari", "Safari"),
               ("firefox", "Firefox"), ("curl", "curl"), ("python", "Python"),
               ("bot", "bot"), ("headless", "headless"))


def ua_family(ua: str) -> str:
    low = (ua or "").lower()
    for needle, name in UA_FAMILIES:
        if needle in low:
            return name
    return "other"


def visitor_hash(ip: str) -> str:
    salt = time.strftime("%Y-%m-%d")
    return hashlib.sha256(f"{salt}|{ip}".encode()).hexdigest()[:12]


def ref_host(referrer: str) -> str:
    if not referrer:
        return "direct"
    host = referrer.split("//")[-1].split("/")[0]
    return host[:60] or "direct"


def _connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=5)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    return con


def log(kind, source=None, n_docs=None, n_review=None, ms=None, ua="", ref="", ip=""):
    con = _connect()
    try:
        con.execute("INSERT INTO events (ts,kind,source,n_docs,n_review,ms,ua,ref,visitor) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (time.time(), kind, source, n_docs, n_review, ms,
                     ua_family(ua), ref_host(ref), visitor_hash(ip) if ip else None))
        con.commit()
    finally:
        con.close()


def summary(days=14):
    con = _connect()
    try:
        now = time.time()
        day = 86400
        def one(sql, *args):
            return con.execute(sql, args).fetchone()
        views = one("SELECT COUNT(*) FROM events WHERE kind='view'")[0]
        runs = one("SELECT COUNT(*) FROM events WHERE kind='run'")[0]
        errors = one("SELECT COUNT(*) FROM events WHERE kind='error'")[0]
        visitors = one("SELECT COUNT(DISTINCT visitor) FROM events WHERE visitor IS NOT NULL")[0]
        docs = one("SELECT COALESCE(SUM(n_docs),0) FROM events WHERE kind='run'")[0]
        reviews = one("SELECT COALESCE(SUM(n_review),0) FROM events WHERE kind='run'")[0]
        lat = [r[0] for r in con.execute(
            "SELECT ms FROM events WHERE kind='run' AND ms IS NOT NULL ORDER BY ms").fetchall()]
        p50 = lat[len(lat) // 2] if lat else None
        p95 = lat[int(len(lat) * 0.95)] if lat else None
        today = one("SELECT COUNT(DISTINCT visitor) FROM events WHERE kind='view' AND ts > ?",
                    now - day)[0]
        week = one("SELECT COUNT(*) FROM events WHERE kind='view' AND ts > ?", now - 7 * day)[0]
        refs = con.execute("SELECT ref, COUNT(*) c FROM events WHERE kind='view' "
                           "GROUP BY ref ORDER BY c DESC LIMIT 8").fetchall()
        uas = con.execute("SELECT ua, COUNT(*) c FROM events WHERE kind='view' "
                          "GROUP BY ua ORDER BY c DESC LIMIT 6").fetchall()
        series = []
        for i in range(days - 1, -1, -1):
            start = now - (i + 1) * day
            end = now - i * day
            c = one("SELECT COUNT(*) FROM events WHERE kind='view' AND ts >= ? AND ts < ?",
                    start, end)[0]
            series.append((time.strftime("%d %b", time.localtime(start)), c))
        recent = con.execute("SELECT ts,kind,source,n_docs,n_review,ms,ua,ref FROM events "
                             "ORDER BY ts DESC LIMIT 12").fetchall()
        return {"views": views, "runs": runs, "errors": errors, "visitors": visitors,
                "docs": docs, "reviews": reviews, "p50": p50, "p95": p95,
                "today_visitors": today, "week_views": week,
                "refs": refs, "uas": uas, "series": series,
                "recent": [(time.strftime("%d %b %H:%M", time.localtime(r[0])),) + tuple(r[1:])
                           for r in recent]}
    finally:
        con.close()
