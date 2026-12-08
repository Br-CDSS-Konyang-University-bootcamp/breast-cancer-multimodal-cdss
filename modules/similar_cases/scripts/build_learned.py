"""Add the learned H&E embedding to a DB (run on the GPU server; needs numpy.linalg).

Usage:  python scripts/build_learned.py --db db/hoptimus_v5 --out db/hoptimus_v6

Writes a copy of the DB with:
  vec_learned            each patient embedded by a model that never saw that patient's hospital
                         (hospital-grouped 5-fold cross-fitting) -> used for the same-hospital check
  vec_learned__fold{f}   all patients embedded by the model trained without fold f's hospitals
                         -> the evaluation uses this for queries in fold f, so the query's own
                            targets never reach the model (no leakage into histology / proliferation)
  learned_model.npz      model fitted on every DB patient (for new patients in the app)
and prints how well each target is predicted on held-out hospitals.
"""
import argparse
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "scripts"))
from retrieval import db as dbm  # noqa: E402
from retrieval.learned import TARGETS, Model, embed, target_table  # noqa: E402
from sample_cohort import split_by_tss  # noqa: E402


def spearman(a, b):
    a, b = pd.Series(a).rank(), pd.Series(b).rank()
    return float(a.corr(b))


def auc(s, y):
    pos, neg = s[y == 1], s[y == 0]
    return float(((pos[:, None] > neg[None, :]).sum() + 0.5 * (pos[:, None] == neg[None, :]).sum())
                 / (len(pos) * len(neg)))


ap = argparse.ArgumentParser()
ap.add_argument("--db", type=Path, default=HERE / "db" / "hoptimus_v5")
ap.add_argument("--out", type=Path, default=HERE / "db" / "hoptimus_v6")
ap.add_argument("--seed", type=int, default=42)
a = ap.parse_args()

pts, emb = dbm.load(a.db)
rna = pd.read_csv(HERE / "cohort" / "rna_scores.csv").set_index("pid")
T = target_table(pts, rna)
X = emb["vec_matched"].astype(np.float64)
folds = split_by_tss(pts, a.seed, {str(i): 0.2 for i in range(5)}).astype(int).to_numpy()
groups = pts.tss.to_numpy()

cross = np.zeros((len(pts), len(TARGETS)))
for f in range(5):
    tr = folds != f
    m = Model().fit(X[tr], T[tr].reset_index(drop=True), groups[tr], a.seed)
    allz = m.predict_z(X)
    emb[f"vec_learned__fold{f}"] = embed(allz)
    cross[~tr] = allz[~tr]
    print(f"fold {f}: alphas {m.alpha}", flush=True)
emb["vec_learned"] = embed(cross)

print("\nheld-out hospital prediction (cross-fitted):")
for j, c in enumerate(TARGETS):
    ok = T[c].notna().to_numpy()
    y, p = T[c].to_numpy()[ok], cross[ok, j]
    val = auc(p, y.astype(int)) if c in ("lobular", "luminal_b") else spearman(p, y)
    print(f"  {c:17s} {'AUC' if c in ('lobular', 'luminal_b') else 'rho'} {val:.3f}  (n={ok.sum()})")

if a.out.exists():
    shutil.rmtree(a.out)
dbm.save(a.out, pts, emb)
Model().fit(X, T.reset_index(drop=True), groups, a.seed).save(a.out / "learned_model.npz")
print(f"wrote {a.out}")
