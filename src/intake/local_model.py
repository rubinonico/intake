"""A locally hosted, typed decision layer. No GPU, no API, no service.

Three primitives, mirroring the decision-endpoint shape used elsewhere:

  choice(options, state)  -> {option: probability}, argmax
  noul(state)             -> bare probability
  score(buckets, state)   -> bucket distribution + confidence

The model is multinomial-free logistic regression trained on labelled documents, so the numbers
are fitted rather than asserted, and the calibration table ships with it so a reader can check
whether the probability means anything.

  python local_model.py train     # fit + report, writes model.json
  python local_model.py predict --doc W2-001
"""
import hashlib
import json
from pathlib import Path

import numpy as np

from . import config
ROOT = config.ROOT
DOCTYPES = ["w2", "1099int", "1099nec", "1099div", "k1", "charity"]


def features(rec, truth):
    f = rec.get("fields", {}) or {}
    req = len(f)
    nulls = len(rec.get("nulls", []) or [])
    found = req - nulls
    vec = [found / req if req else 0.0, 1.0 if nulls == 0 else 0.0, float(nulls),
           1.0 if rec.get("criteria", {}).get("plausibility", 0) == 1.0 else 0.0,
           1.0 if rec.get("belongs_notes", {}).get("client_name_match") else 0.0,
           1.0 if rec.get("belongs_notes", {}).get("year_match") else 0.0]
    vec += [1.0 if rec.get("doctype") == d else 0.0 for d in DOCTYPES]
    return vec


def label(truth):
    """1 = the document must be reviewed (unreadable or silently wrong field)."""
    return int(bool(truth.get("degraded_field") or truth.get("corrupted_field")))


def load():
    truth = {d["doc_id"]: d for d in json.loads(config.GROUND_TRUTH.read_text())}
    recs = [json.loads(l) for l in
            (ROOT / "build" / "decisions_full.jsonl").read_text(encoding="utf-8").splitlines()]
    X = np.array([features(r, truth[r["doc_id"]]) for r in recs])
    y = np.array([label(truth[r["doc_id"]]) for r in recs])
    kind = np.array([2 if truth[r["doc_id"]].get("corrupted_field") else
                     1 if truth[r["doc_id"]].get("degraded_field") else 0 for r in recs])
    ids = [r["doc_id"] for r in recs]
    return X, y, ids, kind


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def train(X, y, epochs=4000, lr=0.35, l2=1e-4):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = (X - mu) / sd
    w, b = np.zeros(Z.shape[1]), 0.0
    for _ in range(epochs):
        p = sigmoid(Z @ w + b)
        g = p - y
        w -= lr * (Z.T @ g / len(y) + l2 * w)
        b -= lr * g.mean()
    return {"w": w.tolist(), "b": float(b), "mu": mu.tolist(), "sd": sd.tolist()}


def predict_raw(model, X):
    Z = (X - np.array(model["mu"])) / np.array(model["sd"])
    return sigmoid(Z @ np.array(model["w"]) + model["b"])


def brier(p, y):
    return float(np.mean((p - y) ** 2))


def reliability(p, y, bins=5):
    rows = []
    edges = np.linspace(0, 1, bins + 1)
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & (p < hi if hi < 1 else p <= hi)
        if m.sum():
            rows.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": int(m.sum()),
                         "pred": round(float(p[m].mean()), 3),
                         "actual": round(float(y[m].mean()), 3)})
    return rows


# ---- typed primitives -------------------------------------------------------
class LocalJudge:
    def __init__(self, model):
        self.m = model

    def choice(self, options, state):
        p = self._p(state)
        probs = {"review": p, "file": 1 - p}
        assert set(options) == set(probs), f"options {options} not the trained decision"
        best = max(probs, key=probs.get)
        return {"choice": best, "probabilities": {k: round(v, 3) for k, v in probs.items()}}

    def noul(self, state):
        return round(self._p(state), 3)

    def score(self, criteria, state):
        p = self._p(state)
        bucket = 0 if p >= 0.66 else 1 if p >= 0.33 else 2
        rest = 1 - p
        dist = {c: max(0.0, p) if i == bucket else rest / (len(criteria) - 1)
                for i, c in enumerate(criteria)}
        return {"score": bucket, "probabilities": {k: round(v, 3) for k, v in dist.items()},
                "confidence": round(max(dist.values()), 3)}

    def _p(self, state):
        vec = np.array([features(state, None)])
        return float(predict_raw(self.m, vec)[0])


def main():
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else "train"
    X, y, ids, kind = load()

    if cmd == "train":
        # deterministic split by document id so the held-out set is stable and reproducible
        test = np.array([int(hashlib.md5(i.encode()).hexdigest(), 16) % 3 == 0
                         for i in ids])
        model = train(X[~test], y[~test])
        p_te = predict_raw(model, X[test])
        y_te = y[test]
        base = y_te.mean()
        b_model, b_base = brier(p_te, y_te), brier(np.full_like(p_te, base), y_te)
        acc = float(((p_te >= 0.5) == y_te).mean())
        kd, kc = (kind[test] == 1), (kind[test] == 2)
        out = {"model": model,
               "recall_unreadable": round(float((p_te[kd] >= 0.5).mean()), 3),
               "recall_transposed": round(float((p_te[kc] >= 0.5).mean()), 3),
               "n_unreadable_test": int(kd.sum()), "n_transposed_test": int(kc.sum()), "n": len(y), "n_test": int(test.sum()),
               "base_rate": round(float(base), 3),
               "accuracy": round(acc, 3),
               "brier_model": round(b_model, 4), "brier_base": round(b_base, 4),
               "brier_skill": round(1 - b_model / b_base, 4),
               "reliability": reliability(p_te, y_te)}
        (ROOT / "build" / "model.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(json.dumps({k: v for k, v in out.items() if k != "model"}, indent=1))
        return

    if cmd == "predict":
        model = json.loads((ROOT / "build" / "model.json").read_text())["model"]
        judge = LocalJudge(model)
        truth = {d["doc_id"]: d for d in json.loads(config.GROUND_TRUTH.read_text())}
        recs = [json.loads(l) for l in
                (ROOT / "build" / "decisions_full.jsonl").read_text(encoding="utf-8").splitlines()]
        want = sys.argv[3] if len(sys.argv) > 3 else None
        for r in recs:
            if want and r["doc_id"] != want:
                continue
            print(r["doc_id"], judge.choice(["review", "file"], r),
                  "noul:", judge.noul(r), "defect:", bool(label(truth[r["doc_id"]])))
            if want:
                break


if __name__ == "__main__":
    main()
