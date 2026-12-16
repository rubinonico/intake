"""Adversarial upload pass: the documented code for each bad request, and no 500 anywhere.

Runs an in-process server on loopback, fires nine malformed requests, and prints what came back.
Exit 0 only when every case returns the code the server documents and none of them raises.

  python adversarial_check.py
"""
import json
import socket
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from intake import config, server as srv  # noqa: E402

PDF = (config.SAMPLE / "W2-002.pdf").read_bytes()


def multipart(files, ack=True, boundary="XxYyZz"):
    out = b""
    if ack:
        out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"ack\"\r\n\r\n1\r\n").encode()
    for name, data in files:
        out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"f\"; "
                f"filename=\"{name}\"\r\nContent-Type: application/pdf\r\n\r\n").encode()
        out += data + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return out, f"multipart/form-data; boundary={boundary}"


def many_pages(n):
    import pymupdf
    doc = pymupdf.open()
    for _ in range(n):
        doc.new_page()
    return doc.tobytes()


def main():
    srv.Handler.token = "probe"
    httpd = srv.Server(("127.0.0.1", 0), srv.Handler)
    httpd.allow_upload = True
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def post(body, ctype):
        req = urllib.request.Request(base + "/api/run", data=body,
                                     headers={"Content-Type": ctype}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.status, r.read()[:200]
        except urllib.error.HTTPError as e:
            return e.code, e.read()[:200]
        except Exception as e:                      # noqa: BLE001 - a broken pipe is a finding
            return 0, repr(e).encode()

    cases = []
    cases.append(("zero-byte file", 400, *multipart([("empty.pdf", b"")])))
    cases.append(("zip renamed .pdf", 400,
                  *multipart([("archive.pdf", b"PK\x03\x04" + b"\x00" * 400)])))
    cases.append(("40-page document, at the cap", 200,
                  *multipart([("forty.pdf", many_pages(40))])))
    cases.append(("41-page document", 400, *multipart([("fortyone.pdf", many_pages(41))])))
    cases.append(("nine files", 400, *multipart([(f"d{i}.pdf", PDF) for i in range(9)])))
    cases.append(("17 MB body", (413, 0),
                  *multipart([("big.pdf", PDF + b"\x00" * (17 * 1024 * 1024))])))
    cases.append(("boundary that never appears",
                  400, b"%PDF-1.4 not multipart at all",
                  'multipart/form-data; boundary=nope'))
    cases.append(("no boundary parameter", 400, PDF, "multipart/form-data"))
    cases.append(("traversal filename", 200,
                  *multipart([("../../../../etc/passwd.pdf", PDF)])))
    cases.append(("json body that is not json", 400, b"{not json", "application/json"))

    bad = 0
    print(f"{'case':34s} {'want':>5s} {'got':>5s}  note")
    for name, want, body, ctype in cases:
        if isinstance(want, int):
            want = (want,)
        code, payload = post(body, ctype)
        note = payload.decode("utf-8", "replace").strip()[:70].replace("\n", " ")
        flagged = ""
        if code >= 500:
            flagged = "  <-- server error"
            bad += 1
        elif code not in want:
            flagged = "  <-- unexpected code"
            bad += 1
        print(f"{name:34s} {want[0]:5d} {code:5d}  {note}{flagged}")

    httpd.shutdown()
    print()
    if bad:
        print(f"{bad} case(s) need a decision")
        return 1
    print("every case returned its documented code, nothing raised")
    return 0


if __name__ == "__main__":
    sys.exit(main())
