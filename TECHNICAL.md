# Intake — technical notes

**Continuing this project?** Read [`GOAL.md`](GOAL.md) first: the goal, the gates, the current
numbers, the invariants, and the traps already paid for.

Plain-language version: [`README.md`](README.md). Every measured number: [`RESULTS.md`](RESULTS.md).

## One command

```
python run_demo.py [--input <folder>]
```

Preflight (store present, deps importable) → triage the eight sample PDFs into
`build/decisions.jsonl` → assemble facts and evaluate predicates into `build/client_memo.md` →
render `docs/index.html` from that run. Writes only into `build/` and `docs/`.

## Layout

```
src/intake/
  config.py          one place for paths, the fictional persona, the review threshold, PRODUCT
  ocr.py             PDF text layer first, else local RapidOCR (ONNX, CPU); pictures too, with boxes
  layout.py          label box to value box: how a printed form is read without a colon
  triage.py          classify → extract → plausibility → routing decision + review queue
  local_model.py     logistic regression exposing choice / noul / score; calibration in RESULTS
  plan.py            facts from documents (read / inferred / supplied) → predicates → workplan
  render_demo.py     the reader page: theme toggle, drop zone, reveals, numbers from build/*.json
  eval.py            field-level scoring against ground truth
  server.py          optional local endpoint: caps, token gate, temp-dir uploads
  telemetry.py       per-event counts for the dashboard; no IPs, no filenames
  kpi.py             the /kpi dashboard page, one file, no chart library
  strategy/parse.py  Markdown → SQLite, rules only, byte-reproducible
  strategy/predicates.py  15 eligibility predicates → True / False / None + reason
data/sample/         8 committed PDFs: one per form type, one scan, one unreadable
data/fixtures/       10 committed Kaggle W-2 photographs + their truth rows (5.4 MB)
data/synthetic/      corpus generator (seeded) + ground truth
data/strategy/       pinned SQLite store + MANIFEST (source URL, sha256, counts)
tests/test_product.py  30 assertions across store, pipeline, page, geometry and honesty
verify.py            rebuilds corpus artefacts, the page and coverage; exits non-zero on drift
fresh_clone_check.py clones HEAD to a temp dir, builds a venv, installs and runs the demo
adversarial_check.py 10 malformed uploads against an in-process server
.github/workflows/verify.yml  verify.py on Ubuntu and Windows, Python 3.11 and 3.13
```

## The three fact classes

Every fact in a workplan is labelled, because a document proves a field, not a status:

- **read** — taken from a field on a page (`earned_income`, `fed_withholding`, `interest`)
- **inferred** — a named rule over a document (`self_employed` from a 1099-NEC present;
  `is_owner` from a K-1 present; `gross_receipts` from wages + business + interest + dividends)
- **supplied** — typed by a human (filing status, dependants, IRA balances)

A human closes the loop: `run_demo.py --facts <file>` merges a JSON object in as `supplied`, over a
read value if it collides, and the workplan's "Ask the client for" list is the form to fill. On the
eight-document sample eleven answers take the open questions from 12 to 0.

**MAGI is never derived.** The join once computed `magi` as gross receipts and compared it to the
Roth phase-outs; that was wrong and is now `gross_receipts`, with MAGI predicates refusing until
a human supplies the real figure.

## Coverage

15 of 405 strategies have predicates; the other 390 are stored and browsable. The workplan header
and the page both print `Coverage: 15 of 405 … not evaluated`, because a reader who sees fifteen
results will otherwise infer four hundred checks.

## Decision layer

`local_model.py` is a logistic regression over 7 features exposing typed primitives:

```python
judge.choice(["review", "file"], state)   # -> {"choice": ..., "probabilities": {...}}
judge.noul(state)                         # -> bare probability
judge.score(buckets, state)               # -> bucket distribution + confidence
```

Deterministic held-out split by document-id hash. Brier skill 0.68 against the base rate, with
the decomposition that matters: recall 1.00 on unreadable documents, **0.00** on digit
transpositions. The reliability table is in `RESULTS.md`. A hosted decision endpoint is not
wired in — the demo needs no key.

## Endpoint

`python -m intake.server` serves `docs/index.html` and three routes: `/api/health`, `/api/run` (JSON `{"source":"corpus"}` or multipart PDFs when `--allow-upload`), and `/kpi?token=...`. Caps are 8 files, 16 MB, 40 pages, 12 runs a minute per client. The corpus result is computed once and cached in memory; uploads run per request. Both reuse `triage.decide` and `plan.build`, so the endpoint and the CLI cannot disagree.

## Tests

```
PYTHONPATH=src python -m unittest discover -s tests
python verify.py            # the same tests, then every artefact rebuilt and compared
```

30 tests. Endpoint: token gate on the dashboard, corpus run returning 132 documents, multipart upload of two PDFs, non-PDF refused, oversize refused before the body is read, uploads refused by default, telemetry holding counts but no IP or filename column. Store shape (405 / 11 / citation on every row / 50 promoted), all 15 predicates resolving to real
rows, empty facts producing zero decisions, no invented value on any unreadable field, OCR path
actually exercised by the scanned sample, `magi` never derived, withholding bridged, the coverage
line present, all three outcome lists non-empty, and the page containing its own limits while
containing no local paths. Geometry: a value below its label, a value right of its label, no label
means no guess, a name is not taken as money, and a document type without labels is untouched.
Honesty: every figure in the page's results section must exist in a `build/*.json` artefact, and the
page must name all three corpora with their sample sizes.

## Reading a printed form

`layout.py` is the second way into the same schema. `triage.extract` splits text lines and needs
`label: value`; a printed form has no colon, prints the label small and the value underneath it, so
on a photograph every field came back null. `layout.fill` takes the OCR boxes instead: find the box
that matches the printed label, then the nearest box to its right on the same line, else the nearest
box below it in the same column, and validate the value against what that field can look like. It
fills only what the line path left empty, so the generated corpus is unaffected.

Two measurements decided the implementation and both are in `RESULTS.md`: a photographed page has to
be read at native resolution or the small labels never come back at all, and the classifier still
needs the 200 dpi text. Images are therefore read twice. The cost is real and it is stated.

Only the W-2 labels are listed. The other five schemas are measured on documents this project draws,
where the line path already reads every undamaged field, so labels there would be code with no
measurement behind it.

## Known limits

- No tie-out to an independent source, so plausible-but-wrong values stay undetected.
- No handwriting, rotated scans, or multi-column layouts.
- The field-match figures are measured on a synthetic corpus generated by the same project; treat
  them as a plumbing result, not a claim about real-world forms.
- 15 of 405 strategies are machine-evaluated. No tax computation: no brackets, no phase-outs.
