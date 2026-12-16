"""One place for paths and the one fictional persona. No cwd assumptions, no env vars."""
from pathlib import Path

PRODUCT = "Intake"   # one line; rename here and the page, memo and README follow

PKG = Path(__file__).resolve().parent
ROOT = PKG.parents[1]
DATA = ROOT / "data"
BUILD = ROOT / "build"
DOCS = ROOT / "docs"

STORE = DATA / "strategy" / "tax_strategies.sqlite"
GROUND_TRUTH = DATA / "synthetic" / "ground_truth.json"
SAMPLE = DATA / "sample"
CORPUS = DATA / "corpus"

# Deliberately, visibly fictional: a synthetic corpus must not carry a real person's name and
# address into a public repository.
CLIENT = ("SAMPLE TAXPAYER", "100 EXAMPLE WAY, NAPLES FL 00000", "***-**-0000")
FOREIGN_CLIENT = ("OTHER TAXPAYER", "200 EXAMPLE WAY, NAPLES FL 00000", "***-**-9999")
YEAR = 2026

REVIEW_THRESHOLD = 0.80
