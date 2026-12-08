"""Try to remove the hospital signature from the H&E vector (run on the GPU server; needs numpy.linalg).

Usage:  python scripts/build_debias.py --db db/hoptimus_v6 --out db/hoptimus_v7

Two ways, both on the standardised matched vector (vec_matched):
  vec_center{L}   subtract the patient's own hospital mean, shrunk toward 0 for small hospitals
                  (weight n / (n + L)); needs several slides from the same hospital at use time
  vec_proj{K}     project out the top K directions in which hospital means differ
                  (PCA of hospital means, hospitals with >= 3 patients); a fixed projection,
                  so it also works for a single slide from a new hospital
vec_proj{K}__fold{f}: directions found without fold f's hospitals, used by eval_outcomes.py for
queries in fold f (the query's hospital never shapes its own projection).
debias_proj.npz: mean, sd and directions from all patients, for new slides.
"""
import argparse
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "scripts"))
from retrieval import db as dbm  # noqa: E402
from sample_cohort import split_by_tss  # noqa: E402

LAMBDAS = [5]
KS = [5, 10, 20]


def l2(x):
    n = np.linalg.norm(x, axis=1, keepdims=True)
    return (x / np.where(n == 0, 1, n)).astype(np.float32)


def standardise(X, rows):
    mu, sd = X[rows].mean(0), X[rows].std(0) + 1e-6
    return mu, sd


def hospital_dirs(Z, tss, rows, k):
    """Top-k directions of hospital-mean differences, from the given rows only."""
    names, counts = np.unique(tss[rows], return_counts=True)
    keep = names[counts >= 3]
    M = np.stack([Z[rows & (tss == h)].mean(0) for h in keep])
    M = M - M.mean(0)
    _, _, vt = np.linalg.svd(M, full_matrices=False)
    return vt[:k]


def project_out(Z, D):
    return Z - (Z @ D.T) @ D


def center(Z, tss, lam):
    out = Z.copy()
    for h in np.unique(tss):
        m = tss == h
        n = m.sum()
        out[m] -= Z[m].mean(0) * (n / (n + lam))
    return out


ap = argparse.ArgumentParser()
ap.add_argument("--db", type=Path, default=HERE / "db" / "hoptimus_v6")
ap.add_argument("--out", type=Path, default=HERE / "db" / "hoptimus_v7")
ap.add_argument("--seed", type=int, default=42)
a = ap.parse_args()

pts, emb = dbm.load(a.db)
X = emb["vec_matched"].astype(np.float64)
tss = pts.tss.to_numpy()
folds = split_by_tss(pts, a.seed, {str(i): 0.2 for i in range(5)}).astype(int).to_numpy()
everyone = np.ones(len(pts), bool)

mu, sd = standardise(X, everyone)
Z = (X - mu) / sd
for lam in LAMBDAS:
    emb[f"vec_center{lam}"] = l2(center(Z, tss, lam))
for k in KS:
    emb[f"vec_proj{k}"] = l2(project_out(Z, hospital_dirs(Z, tss, everyone, k)))
    for f in range(5):
        tr = folds != f
        m, s = standardise(X, tr)
        Zf = (X - m) / s
        emb[f"vec_proj{k}__fold{f}"] = l2(project_out(Zf, hospital_dirs(Zf, tss, tr, k)))
    print(f"proj{k} done", flush=True)

if a.out.exists():
    shutil.rmtree(a.out)
dbm.save(a.out, pts, emb)
np.savez_compressed(a.out / "debias_proj.npz", mu=mu, sd=sd,
                    **{f"dirs{k}": hospital_dirs(Z, tss, everyone, k) for k in KS})
print(f"wrote {a.out}: {sorted(v for v in emb if '__fold' not in v)}")
