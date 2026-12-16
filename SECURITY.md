# Intake — security and abuse notes

Written from this repository, by running it. Every row below is a request that was actually sent to
the local endpoint. Reproduce with:

```bash
python adversarial_check.py
```

## What the endpoint is

A loopback-only HTTP server that parses PDFs. It is not a service. There is no login, no retention
policy, no audit trail and no security review. It has one author and no penetration test. Assume
defects.

## Adversarial pass, 10 cases, last run 2026-12-16

| Request | Documented | Observed | Note |
|---|---|---|---|
| zero-byte file | 400 | 400 | `no PDF in the request` |
| zip renamed `.pdf` | 400 | 400 | magic bytes checked before parsing |
| 40-page document | 200 | 200 | at the cap, processed |
| 41-page document | 400 | 400 | `a document has too many pages` |
| nine files | 400 | 400 | `at most 8 documents` |
| 17 MB body | 413 | connection reset | see below |
| multipart boundary that never appears | 400 | 400 | no part carries a PDF, so `acknowledge the terms first` |
| multipart with no boundary parameter | 400 | 400 | `no boundary` |
| traversal filename `../../../../etc/passwd.pdf` | 200 | 200 | the name is reduced by `Path(name).name` and stored as `00-passwd` in a temp dir; nothing outside it is touched |
| JSON body that is not JSON | 400 | 400 | was a 500 before this pass; fixed |

**The 17 MB case is a reset, not a 413.** The server checks `Content-Length` and refuses before
reading the body, which is the right order, but closing the socket while the client is still
uploading means the client sees `ConnectionAbortedError` rather than the status line. Nothing is
written to disk. If a client needs the code, it has to send `Expect: 100-continue`.

## What this pass found and changed

- **A malformed JSON body returned 500 with the parser's message.** Now 400 `body is not json`.
  A 500 on input the caller controls is a defect even when the message leaks nothing.

## What this pass did not cover

- No fuzzing of the PDF parser. `pymupdf` is a large C library reading attacker-supplied bytes, and
  that is the actual attack surface. A document that crashes it stays untested.
- No concurrency testing beyond the 12-runs-a-minute limiter per client address.
- No TLS, no authentication on `/api/run`, and none planned. The default bind is `127.0.0.1`;
  `--host 0.0.0.0` prints a warning and should be treated as a live decision.
- Memory use is not capped: 8 files of 16 MB, each up to 40 pages, is bounded by the request body
  and not by what OCR allocates per page.

## Risk posture

1. **Uploads touch disk in the clear.** `server.run_uploads` writes into
   `tempfile.mkdtemp(prefix="intake-up-")` and removes the tree in `finally`. A hard kill between
   those two points leaves files in the temp directory. Check it after a crash.
2. **No outbound traffic.** Nothing in `src/` opens an outbound connection. No analytics, no
   telemetry service.
3. **Telemetry holds counts, not identifiers.** Timestamp, kind, source, document count, review
   count, duration, browser family, referrer host and a date-salted visitor hash. No IP, no
   filename, no document text, no extracted value. The hash resets at midnight.
4. **Not a compliance control.** No retention policy, no third-party access log, no agreement. Do
   not put real client documents through this.
5. **MIT licence, no warranty.** You own the consequences.
