# Intake — handover goal

**Paste this session's instruction as:** *"Read GOAL.md in C:\Users\rubin\projects\Software\Intake and
work it to completion. Report every measured number, including the bad ones."*

Intake reads a folder of tax documents, says what each one is, files each one, and writes the list of
questions a preparer still has to ask. A field Intake cannot read comes back empty and the document
goes to the review pile. It is a portfolio project, not a product, and it accepts no real client data.

---

## Your goal

Finish Intake to the standard a hiring manager can check, not the standard that looks finished.

Every gate below is binary. When you believe you are done, you should be able to point at the
artefact that proves each one.

| Gate | Passes when |
|---|---|
| G1 Stranger test | Three people who did not build Intake open the page for 90 seconds and can state "documents in, questions out" unprompted. Recorded in `docs/stranger-test.md`. |
| G2 Own-documents test | A fresh clone on a clean machine installs and processes a stranger's PDFs with two commands, on Windows and one other OS. |
| G3 Reproducibility test | `python verify.py` rebuilds every artefact from source and exits 0; changing one digit in a `build/*.json` makes it exit non-zero and name the file. |
| G4 Honesty test | Every figure on `docs/index.html` equals a value in a `build/*.json` artefact, and the page prints all three corpora with their sample sizes. |
| G5 Engineering test | The 0-of-30 field result is fixed by box geometry and re-measured with before, after, n, and the failure modes that survive. |

G1 and G2 are the two that cannot be faked. G1 needs a human, so schedule it with Nico rather than
writing around it.

---

## Start here

Perform these in order. Each has a completion criterion; do not start the next until it is met.

1. **Read `README.md`, `RESULTS.md`, `TECHNICAL.md`.** Done when you can state, without re-reading, the
   product sentence, the three measured corpora with their numbers, and the non-goals.
2. **Run the thing.** `\.venv\Scripts\python.exe run_demo.py` then
   `PYTHONPATH=src .venv\Scripts\python.exe -m unittest discover -s tests`. Done when you see `PASS`,
   `8 documents · 7 filed · 1 needs a human`, and `Ran 23 tests ... OK`.
3. **Read the ticket ladder** in `.tools/plans/2026-12-16_031122-intake-completion.md`. Done when you
   can name the ticket you are claiming and what blocks it.
4. **Claim one ticket.** One agent per ticket; write your ticket ID in the commit message. Done when
   the ticket is claimed and no other agent is touching those files.
5. **Work to the exit condition, then record the number** in the ticket's result column. Done when the
   exit condition is observable in a command's output, not in prose.

---

## Environment facts worth not rediscovering

- Project root: `C:\Users\rubin\projects\Software\Intake`. Repo: `rubinonico/intake` (private).
- Python 3.13 in `.venv`. Use `.venv/Scripts/python.exe`; the system python lacks `pymupdf`.
- `PYTHONPATH=src` for any import of the `intake` package. `run_demo.py` and `serve.py` set it up.
- Shell is git-bash, not PowerShell. `taskkill //F` is rejected here; kill by port with
  `powershell.exe -NoProfile -Command "Get-NetTCPConnection -LocalPort 8765 -State Listen |
  Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force }"`.
- Native Windows python cannot see MSYS `/tmp`. Write scratch files under `build/`.
- Inline heredocs over roughly 4 KB are blocked by the command guard. Write a script file, run it,
  delete it.
- The 2.1 GB Kaggle archive was deleted after use. `data/external/eval_kaggle.py` prints the
  re-download commands; the Kaggle token lives at `~/.kaggle/access_token`, outside the repo.
- The synthetic corpus is generated, not committed: `python data/synthetic/gen_corpus.py`.

---

## Measured state at handover

| Corpus | Size | Result |
|---|---|---|
| Own synthetic corpus, text layer | 132 docs, 484 fields | 93.2% field match, 24 of 24 unreadable refused, 0 false alarms, 0 of 12 transpositions caught |
| Own synthetic corpus, OCR | 132 docs | 70.9% field match, 97.7% whitespace-insensitive |
| IRS forms and publications (external) | 2,885 docs | 226 of 2,876 non-forms wrongly given a type (7.86%) |
| Kaggle noisy W-2 photographs (external) | 30 docs, up to 9 augmentations | 15 of 30 typed correctly, 5 of 30 with all four fields exact, ceiling 10 of 30 |

The last row was the open engineering problem and is now measured to its limit: `layout.py` reads
the OCR boxes instead of the lines, which took all-four from 0 to 5 of 30 against a target of 12. A
ceiling measurement taken before any code changed found the correct value present in the OCR text
for only 10 of 30 documents, so 12 was unreachable on this sample. The surviving failure modes are
listed in `RESULTS.md`.

## Gates at 2026-12-16

| Gate | State | Evidence |
|---|---|---|
| G1 Stranger test | **open, needs a human** | `docs/stranger-test.md` does not exist yet |
| G2 Own-documents test | half | `python fresh_clone_check.py` on Windows; the other OS is CI, not yet run |
| G3 Reproducibility test | **passes** | `python verify.py` exits 0; one changed digit makes it exit 1 naming the file |
| G4 Honesty test | **passes** | every figure in the results section traces to a `build/*.json`; all three corpora named with n |
| G5 Engineering test | measured, target missed | 0 to 5 of 30, ceiling 10 of 30, failure modes recorded |

---

## Invariants

- Every number that reaches a page comes from a `build/*.json` artefact. Numbers are read, never typed.
- Prose names the product: "Intake", not "it". The reader page carries no em dashes and no marketing
  adjectives.
- A measured number is published even when it is bad. Report the delta and the n beside it.
- Uploads stay behind `--allow-upload`; the server binds `127.0.0.1` unless a flag says otherwise, and
  the flag prints a warning.
- Repo visibility and publishing change only on Nico's explicit instruction.
- The strategy database is cited source material: titles, citations, figures and deadlines only. The
  author's prose is not republished.

## Non-goals

No hosted service that accepts uploads. No login system. No tax computation, no brackets, no
phase-outs. No handwriting, no rotated scans. No LLM in any measured path. No claim of production
readiness.

## Traps already paid for

Each of these cost a debugging session. Re-read before touching the same code.

- **Windows `SO_REUSEADDR` steals the port.** A second server silently shadowed the first and served
  stale code. `Server.allow_reuse_address = False` now makes a duplicate start fail loudly.
- **`requestAnimationFrame` is paused in a background tab.** Counters sat at zero for anyone who
  opened the page and switched away. The counter is wall-clock based now.
- **A JPEG was read as UTF-8 text.** A photograph arrived as 591,422 characters of binary and the
  classifier answered "unknown" with no error. `ocr.read` routes images through pymupdf into
  RapidOCR, and unknown binary returns `unsupported`.
- **`classify()` read only the first 400 characters.** A photographed form does not print its title
  at the top. It now also accepts printed box labels, two at a time, on documents short enough to be
  forms.
- **A generated page reverts.** Edit `src/intake/render_demo.py`, then re-run `run_demo.py`. Never
  hand-edit `docs/index.html`.
- **The first push included a 58 MB parquet.** Rewriting the commit cost a force-push. Check
  `git ls-files | grep -E "parquet|zip|jpg"` before pushing.

## Handoff artefacts to keep current

`README.md` (reader first), `RESULTS.md` (every figure with its reproducing command), `TECHNICAL.md`
(module map and known limits), `.tools/plans/` (ticket ladder and results column),
`docs/index.html` (generated), `build/*.json` (the numbers of record).
