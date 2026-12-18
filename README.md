# Intake

**A folder of client tax documents goes in. Intake identifies each one (W-2, 1099-INT, 1099-NEC,
1099-DIV, K-1, charitable receipt), files it into a workpaper slot, and refuses to guess any number
it cannot read: that document goes to a person instead. What the documents prove becomes a workplan
of which tax positions apply, which need one more fact from the client, and which are ruled out.**

Synthetic documents only. No real taxpayer data, ever.

---

## Start here

| If you are… | Open this | Takes |
|---|---|---|
| HR, recruiting, or screening this as a work sample | [`docs/for-hiring-managers.md`](docs/for-hiring-managers.md), then [`docs/index.html`](docs/index.html): open the file, nothing to install, dark mode included | 60 seconds |
| A client or partner | the next two sections | 2 minutes |
| An engineer | [`TECHNICAL.md`](TECHNICAL.md), then [`RESULTS.md`](RESULTS.md) | 10 minutes |
| Reviewing it as code | [`verify.py`](verify.py) is the single command that rebuilds every figure and fails on drift; [`SECURITY.md`](SECURITY.md) is the abuse pass | 5 minutes |

## What Intake does, in plain words

1. **Reads a document.** A PDF, including a scan with no readable text in it.
2. **Works out what the document is.** W-2, 1099-INT, 1099-NEC, 1099-DIV, K-1, or a charitable
   receipt.
3. **Pulls out the numbers.** If a number cannot be read, the field comes back **empty** and the
   document goes to the review pile. Intake never fills in a guess.
4. **Files the document.** Each one is assigned to a slot in the workpaper.
5. **Plans.** Facts the documents carry are checked against 405 tax strategies, and the run
   produces three lists: what applies, what needs one more fact, and what is ruled out.
6. **Accepts the answers.** The workplan prints the facts it is still waiting for, ranked by how
   many strategies each one unblocks. Type them into a JSON file and re-run with `--facts`; every
   answer is labelled `supplied` on the workplan and the questions close.

## What Intake will not do

- Intake does not file anything and does not give tax advice.
- Intake does not compute your MAGI. Documents carry gross receipts, and MAGI needs adjustments
  only a human can supply, so anything that needs MAGI **refuses** and names the missing fact.
- Intake does not claim to check all 405 strategies. **15 are machine-evaluated**, and the other
  390 are stored and browsable. Every page states that number.

## The result worth knowing

On 132 synthetic documents: every document classified and filed correctly, 93.2% of 484 field
values read exactly, **24 of 24 unreadable fields refused** rather than guessed, and a review
queue that caught all 24 damaged documents with **zero false alarms**.

And the limit, stated on the demo page itself: if a number is wrong but looks normal, with two
digits swapped, Intake cannot tell, because the document agrees with itself. Twelve test documents
were built that way and Intake caught none. Catching that needs an independent source: the payroll
register, the 941, an IRS transcript, the prior-year return. That control is designed and not
built.

## Try it

```bash
python -m venv .venv && .venv/Scripts/activate      # or: source .venv/bin/activate
pip install -r requirements.txt
python run_demo.py                                  # the eight sample documents
python run_demo.py --input "C:\path	o\documents"   # your own folder of PDFs
python verify.py                                    # rebuild every figure, fail on drift
```

Roughly ten seconds, offline, no key. It runs the eight sample documents in `data/sample/`
(including one scan and one unreadable page), writes the workplan, and regenerates
`docs/index.html`, the page you can open in a browser: a drop zone, the recorded run replayed
document by document, and the measured results with no dead links.

```
8 documents · 7 filed · 1 needs a human
facts 11 · applies 2 · needs a fact 12 · ruled out 1
PASS
```

## The live endpoint, and the usage dashboard

The page works two ways. Opened as a file, it replays a recorded run. Served from the optional
local endpoint, the drop zone actually processes documents:

```bash
python serve.py                  # http://127.0.0.1:8765, bundled corpus only
python serve.py --allow-upload   # also accept PDFs dropped on the page
```

With `--allow-upload`, dropped files are written to a fresh temp directory, parsed, and deleted in
a `finally` block. They are never appended to, never named after what you sent, and never leave the
machine. The server prints a token for `/kpi`, a dashboard of page views, runs, documents
processed, median and p95 run time, referrer hosts and browser families.

What the dashboard stores per event: timestamp, kind, source, document count, review count,
duration, browser family, referrer host, and a visitor hash salted with the date. What it does not
store: IP addresses, filenames, document text, extracted values. The hash resets at midnight, so a
returning visitor counts once per day and cannot be followed across days.

## Risk posture

Written from this repository, not from generic advice. Run the greps yourself.

1. **No security review.** One author, no audit, no penetration test. Assume defects.
2. **Uploads touch disk in the clear.** `server.py` writes each upload into
   `tempfile.mkdtemp(prefix="intake-up-")` and removes the tree in `finally`. A crash between those
   two points can leave files behind in your temp directory. Check it after a hard kill.
3. **The run endpoint has no authentication.** The dashboard has a token; `/api/run` does not. The
   default bind is `127.0.0.1`, so only your own machine can reach it. `--host 0.0.0.0` publishes it
   to your network, and anyone who reaches the port can spend your CPU on OCR.
4. **No outbound traffic.** Searching `src/` for an HTTP client returns nothing that leaves the
   process. There is no analytics, no telemetry service, no phone-home.
5. **Not a compliance control.** There is no retention policy, no access log for third parties, no
   audit trail, and no agreement. Do not put real client documents through this.
6. **MIT licence, no warranty.** You own the consequences.

Limits that matter more than the list: 8 files and 16 MB per request, 40 pages per document, 12
runs a minute per client, PDF magic bytes checked before parsing, and CSP, nosniff and frame-deny
headers on every response.

## Hosting decision

**There is no hosted instance, and there will not be one for uploaded documents.** Intake parses
financial records. Putting that behind a public URL makes the operator the custodian of other
people's tax data, with a login system, retention policy and audit trail that this project does not
have. The static page can be published, because the page alone processes nothing: every document it
shows is synthetic.

If you want to run it for someone else, the honest shape is: publish the page, have them clone the
repository, and run the endpoint on their own machine with their own documents. Two commands, no
account, nothing to breach.

## Provenance, stated plainly

- **Documents**: generated by us from a fixed seed (`data/synthetic/gen_corpus.py`). The corpus
  itself is not committed; regenerate it.
- **Strategies**: a pinned snapshot of the public *Tax Strategy Database* by **Ben Stauffer,
  CFP®** (Lindy Wealth, checked December 2026), stored as structure only: titles, citations,
  figures, deadlines, risk ratings. The author's prose is not republished. Credit for the
  inventory is entirely his.
- **No language model** is used. Rules, pattern matching, and a small fitted classifier. The
  claim is determinism and traceability, not "AI".

MIT licensed (code). Education, not tax advice.
