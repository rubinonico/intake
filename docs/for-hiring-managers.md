# Intake, for a hiring manager

**A folder of client tax documents goes in. Intake identifies each one (W-2, 1099-INT, 1099-NEC,
1099-DIV, K-1, charitable receipt), files it into a workpaper slot, and refuses to guess any number
it cannot read: that document goes to a person instead. What the documents prove becomes a workplan
of which tax positions apply, which need one more fact from the client, and which are ruled out.**

Synthetic documents only. No real taxpayer data anywhere in this repository.

## What it does, in five steps

1. Reads a PDF, including a scan with no text in it.
2. Works out which of six forms it is: W-2, 1099-INT, 1099-NEC, 1099-DIV, K-1, charitable receipt.
3. Pulls the numbers. A field it cannot read comes back **empty** and the document goes to the
   review pile. It never fills in a guess.
4. Files the document into a workpaper slot.
5. Checks the facts the documents prove against 405 stored tax strategies and produces three lists:
   applies, needs one fact, ruled out.

## What it refuses

- No tax computation. No brackets, no phase-outs, no state conformity, no filing.
- No MAGI. Every strategy that needs MAGI stops and names the missing fact, because documents carry
  gross receipts and MAGI needs adjustments only a person can supply.
- No claim to check all 405 strategies. **15 are machine-evaluated**, the other 390 are stored and
  browsable, and every output states that number.
- No handwriting, no rotated scans, no multi-column layouts.

## Three corpora, three different kinds of evidence

| Corpus | Size | Result |
|---|---|---|
| Own synthetic corpus, text layer | 132 documents, 484 field values | 93.2% of values read exactly; 24 of 24 unreadable fields refused, not guessed; 0 false alarms |
| Own synthetic corpus, OCR | 132 documents | 70.9% of values read exactly, 97.7% whitespace-insensitive |
| Real IRS forms and publications, written by someone else | 2,885 documents | 226 of 2,876 documents that are not forms were still given a form type (7.86%) |
| Photographed noisy W-2s, another generator | 30 documents | 15 typed correctly; 5 with all four fields exact |

The last two rows are the ones worth reading, because they are the only corpora this project did
not draw. On both, the failure is the same shape: the classifier answers from words on the page and
cannot tell a form from its instructions, and a photographed form prints its value under a small
label rather than after a colon.

**The honest limit:** a number that is wrong but looks normal, with two digits swapped, is not
detected. All 12 test documents built that way passed every check. The document agrees with itself,
and catching that needs an independent source: the payroll register, the quarterly return, an IRS
transcript, or last year's return. That control is designed and not built.

## How to run it

```bash
python -m venv .venv && .venv/Scripts/activate     # or: source .venv/bin/activate
pip install -r requirements.txt
python run_demo.py
```

Ten seconds, offline, no key, no account. It writes a workplan and regenerates `docs/index.html`,
the page you can open in a browser.

```bash
python verify.py              # rebuild every artefact and fail if a figure has drifted
python serve.py --allow-upload # optional local endpoint, accepts your own PDFs
python adversarial_check.py   # ten malformed uploads, each returns its documented code
```

## What is not built

`verify.py` covers everything that can be rebuilt offline. The two outside corpora need a 58 MB
parquet and a 2.1 GB Kaggle download that are not committed; their artefacts are checked for
internal consistency on every run and re-measured with `verify.py --external`.

MIT licensed. Education, not tax advice.
