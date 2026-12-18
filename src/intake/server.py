"""The optional local endpoint. Off by default; the static page never needs it.

    python -m intake.server                 # http://127.0.0.1:8765, sample corpus only
    python -m intake.server --allow-upload   # also accept PDFs dropped on the page
    python -m intake.server --host 0.0.0.0 --port 8765   # read the warning it prints

Why uploads are a separate switch: this process parses third-party documents. On loopback the only
person exposed is the operator. On a public address it becomes a document-handling service with no
login, no retention policy and no audit trail, which is a different product with different
obligations. The default refuses to be that.
"""
import argparse
import io
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import config, plan, telemetry, triage

MAX_FILES = 8
MAX_BODY = 16 * 1024 * 1024
MAX_PAGES = 40
RUNS_PER_MINUTE = 12
TYPE_NAMES = {"w2": "W-2", "1099int": "1099-INT", "1099nec": "1099-NEC",
              "1099div": "1099-DIV", "k1": "K-1", "charity": "Receipt"}

_state = {"corpus": None}
_lock = threading.Lock()
_hits = defaultdict(deque)


# ---------------------------------------------------------------- running documents

def _records(paths):
    out = []
    for p in paths:
        try:
            out.append(triage.decide(p))
        except Exception as exc:                                  # a broken file must not 500
            out.append({"doc_id": Path(p).stem, "doctype": None, "slot": None, "p": 0.0,
                        "review": True, "nulls": [], "fields": {}, "input": "error",
                        "error": str(exc)[:120]})
    return out


def _run(paths, mode):
    started = time.time()
    recs = _records(paths)
    with tempfile.TemporaryDirectory(prefix="intake-") as tmp:
        dec = Path(tmp) / "decisions.jsonl"
        dec.write_text("\n".join(json.dumps(r) for r in recs), encoding="utf-8")
        memo_path = Path(tmp) / "memo.md"
        _text, buckets, _facts, _n = plan.build(dec, memo_path)
    docs = []
    for r in recs:
        missing = r.get("nulls") or []
        docs.append({
            "id": r["doc_id"],
            "type": TYPE_NAMES.get(r.get("doctype"), "Unknown"),
            "status": "review" if r["review"] else "filed",
            "p": round(float(r.get("p") or 0) * 100),
            "note": ("could not read " + missing[0].replace("_", " ")
                     if missing else "filed"),
        })
    review = sum(1 for d in docs if d["status"] == "review")
    return {"mode": mode, "docs": docs, "filed": len(docs) - review, "review": review,
            "applies": len(buckets["applies"]), "needs": len(buckets["unknown"]),
            "ruled": len(buckets["ruled_out"]),
            "top_applies": [[x[0], x[1]] for x in buckets["applies"][:4]],
            "top_needs": [[x[0], x[1]] for x in buckets["unknown"][:6]],
            "ms": int((time.time() - started) * 1000)}


def run_corpus():
    with _lock:
        if _state["corpus"] is None:
            paths = sorted(config.CORPUS.glob("*.pdf"), key=lambda p: p.name)
            if not paths:
                raise RuntimeError("no corpus on disk; run data/synthetic/gen_corpus.py")
            _state["corpus"] = _run(paths, "corpus")
        return _state["corpus"]


def run_uploads(blobs):
    """blobs: list of (filename, bytes). Files live only in a temp dir that is removed."""
    tmp = Path(tempfile.mkdtemp(prefix="intake-up-"))
    try:
        paths = []
        for i, (name, data) in enumerate(blobs[:MAX_FILES]):
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", Path(name).name)[:40] or f"doc{i}"
            p = tmp / f"{i:02d}-{safe}"
            p.write_bytes(data)
            paths.append(p)
        return _run(paths, "upload")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- request parsing

def parse_multipart(body, boundary):
    delim = b"--" + boundary
    out = []
    for chunk in body.split(delim)[1:]:
        if chunk.startswith(b"--"):
            break
        chunk = chunk[2:] if chunk.startswith(b"\r\n") else chunk
        head, sep, data = chunk.partition(b"\r\n\r\n")
        if not sep:
            continue
        field = "file"
        f = re.search(rb'name="([^"]*)"', head)
        if f:
            field = f.group(1).decode("utf-8", "replace")
        filename = ""
        m = re.search(rb'filename="([^"]*)"', head)
        if m:
            filename = m.group(1).decode("utf-8", "replace")
        payload = data[:-2] if data.endswith(b"\r\n") else data
        out.append((field, filename, payload))
    return out


def looks_like_pdf(data):
    return data[:5] == b"%PDF-" and len(data) > 200


def page_count(data):
    try:
        import pymupdf
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            return doc.page_count
    except Exception:
        return 0


# ---------------------------------------------------------------- http

class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_upload = False
    # Windows treats SO_REUSEADDR as "steal the port", which lets a second server shadow the
    # first and serve stale code. Fail loudly instead.
    allow_reuse_address = False


class Handler(BaseHTTPRequestHandler):
    server_version = "intake"
    sys_version = ""
    token = ""

    def log_message(self, format, *args):      # the access log is the telemetry table
        pass

    # -- helpers
    def _send(self, code, body, ctype="text/html; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                         "script-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj), "application/json; charset=utf-8")

    def _ip(self):
        return self.client_address[0] if self.client_address else ""

    def _limited(self):
        ip = self._ip()
        now = time.time()
        with _lock:
            q = _hits[ip]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= RUNS_PER_MINUTE:
                return True
            q.append(now)
        return False

    def _authed(self, qs):
        given = (qs.get("token") or [""])[0] or self.headers.get("X-KPI-Token", "")
        return bool(self.token) and secrets.compare_digest(given, self.token)

    # -- routes
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlparse(self.path)
        qs = parse_qs(url.query)
        if url.path in ("/", "/index.html"):
            page = config.DOCS / "index.html"
            if not page.exists():
                return self._send(500, "run python run_demo.py first")
            telemetry.log("view", ua=self.headers.get("User-Agent", ""),
                          ref=self.headers.get("Referer", ""), ip=self._ip())
            return self._send(200, page.read_bytes())
        if url.path == "/api/health":
            return self._json(200, {"ok": True, "uploads": bool(self.server.allow_upload),
                                    "corpus": bool(config.CORPUS.exists())})
        if url.path in ("/kpi", "/api/kpi"):
            if not self._authed(qs):
                return self._send(401, "token required")
            data = telemetry.summary()
            if url.path == "/api/kpi":
                return self._json(200, data)
            from . import kpi
            return self._send(200, kpi.render(data, self.token))
        if url.path == "/favicon.ico":
            return self._send(204, b"")
        return self._send(404, "not found")

    def do_POST(self):
        url = urlparse(self.path)
        if url.path != "/api/run":
            return self._send(404, "not found")
        if self._limited():
            return self._send(429, "slow down", extra={"Retry-After": "30"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._send(400, "bad length")
        if length > MAX_BODY:
            return self._send(413, "too large")
        body = self.rfile.read(length) if length else b""
        ctype = self.headers.get("Content-Type", "")

        try:
            if ctype.startswith("multipart/form-data"):
                if not self.server.allow_upload:
                    return self._json(403, {"error": "uploads are off on this instance"})
                m = re.search(r"boundary=([^;]+)", ctype)
                if not m:
                    return self._send(400, "no boundary")
                parts = parse_multipart(body, m.group(1).strip('"').encode())
                if not any(f == "ack" and d.strip() == b"1" for f, _n, d in parts):
                    return self._json(400, {"error": "acknowledge the terms first"})
                files = [(n or f"doc{i}.pdf", d) for i, (f, n, d) in enumerate(parts)
                         if looks_like_pdf(d)]
                if not files:
                    return self._json(400, {"error": "no PDF in the request"})
                if len(files) > MAX_FILES:
                    return self._json(400, {"error": f"at most {MAX_FILES} documents"})
                for name, data in files:
                    if page_count(data) > MAX_PAGES:
                        return self._json(400, {"error": "a document has too many pages"})
                result = run_uploads(files)
            else:
                try:
                    payload = json.loads(body or b"{}")
                except ValueError:
                    return self._json(400, {"error": "body is not json"})
                if payload.get("source", "corpus") != "corpus":
                    return self._json(400, {"error": "unknown source"})
                result = run_corpus()
        except Exception as exc:
            telemetry.log("error", ua=self.headers.get("User-Agent", ""), ip=self._ip())
            return self._json(500, {"error": str(exc)[:160]})

        telemetry.log("run", source=result["mode"], n_docs=len(result["docs"]),
                      n_review=result["review"], ms=result["ms"],
                      ua=self.headers.get("User-Agent", ""),
                      ref=self.headers.get("Referer", ""), ip=self._ip())
        return self._json(200, result)


def serve(host="127.0.0.1", port=8765, allow_upload=False, token=None):
    token = token or os.environ.get("INTAKE_KPI_TOKEN") or secrets.token_urlsafe(18)
    token_file = config.BUILD / "kpi-token.txt"
    token_file.parent.mkdir(parents=True, exist_ok=True)
    token_file.write_text(token, encoding="utf-8")
    Handler.token = token
    httpd = Server((host, port), Handler)
    httpd.allow_upload = allow_upload
    shown = "127.0.0.1" if host in ("127.0.0.1", "localhost") else host
    print(f"Intake serving on http://{shown}:{port}")
    print(f"  uploads: {'ON' if allow_upload else 'off (sample corpus only)'}")
    print(f"  kpi:     http://{shown}:{port}/kpi?token={token}")
    print(f"  token:   {token_file}")
    if host not in ("127.0.0.1", "localhost"):
        print("  WARNING: bound beyond loopback. Anyone who can reach this port can spend your CPU.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Intake local endpoint")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--allow-upload", action="store_true",
                    help="accept PDFs dropped on the page (loopback only by default)")
    ap.add_argument("--kpi-token", default=None)
    a = ap.parse_args(argv)
    serve(a.host, a.port, a.allow_upload, a.kpi_token)


if __name__ == "__main__":
    main()
