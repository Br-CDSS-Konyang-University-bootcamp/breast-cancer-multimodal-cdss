"""Build the embedding DB from H-optimus-0 tile features.

One row per patient. Three slide vectors, from three tile choices (same rules as the team's
module 1, `module1_recurrence/features/scripts/tile_sets.py`):

- all:     every tissue tile (comparison)
- tumor:   fixed rule, tumour-nucleus ratio >= 0.7 and >= 50 tumour nuclei per tile
- matched: tiles with >= 50 tumour nuclei, highest ratio first, added while the pooled ratio
           (tumour nuclei / all nuclei) stays at or above the patient's RNA-section tumour-nucleus %
           (rna_purity.csv); 80% when the patient has no value

Tumour nuclei per tile = round(tumor_ratio * n_cells). Vectors are the mean of the chosen tiles,
stored L2-normalised so cosine similarity is a dot product.

Files written to <out>:
    embeddings.npz   pid, vec_all / vec_tumor / vec_matched (N, D), n_all / n_tumor / n_matched
    patients.csv     the pool row of each patient in the DB (filters, outcomes, split, fold), purity
"""
from pathlib import Path

import numpy as np
import pandas as pd

MIN_RATIO = 0.7
MIN_NEOPLASTIC = 50
DEFAULT_PURITY = 0.8  # team: median RNA-section tumour-nucleus % of TCGA HR+/HER2- (515 patients)
MODES = ("all", "tumor", "matched")


def select(tumor_ratio, n_cells, mode, purity=None, min_ratio=MIN_RATIO, min_neoplastic=MIN_NEOPLASTIC):
    """Boolean mask of the tiles to use (mirrors the team's tile_sets.select)."""
    tumor_ratio, n_cells = np.asarray(tumor_ratio, dtype=float), np.asarray(n_cells)
    neo = np.rint(tumor_ratio * n_cells)
    if mode == "all":
        return np.ones(len(n_cells), dtype=bool)
    if mode == "tumor":
        return (tumor_ratio >= min_ratio) & (neo >= min_neoplastic)
    if mode != "matched":
        raise ValueError(mode)
    target = DEFAULT_PURITY if purity is None or np.isnan(purity) else purity
    cand = np.flatnonzero(neo >= min_neoplastic)
    order = cand[np.argsort(-tumor_ratio[cand], kind="stable")]
    # adding tiles in falling-ratio order, the pooled ratio only goes down: keep the part >= target
    cum = np.cumsum(neo[order]) / np.cumsum(n_cells[order])
    k = max(1, int((cum >= target).sum())) if len(order) else 0
    keep = np.zeros(len(n_cells), dtype=bool)
    keep[order[:k]] = True
    return keep


def l2(x: np.ndarray) -> np.ndarray:
    n = np.sqrt((x.astype(np.float64) ** 2).sum(axis=-1, keepdims=True))
    return (x / np.where(n == 0, 1, n)).astype(np.float32)


def slide_vectors(h5_path: Path, purity=None):
    """{mode: (mean vector or None, n tiles)} for the three tile choices."""
    import h5py

    with h5py.File(h5_path, "r") as f:
        feats = f["features"][:].astype(np.float32)
        tr, nc = f["tumor_ratio"][:], f["n_cells"][:]
    out = {}
    for mode in MODES:
        m = select(tr, nc, mode, purity)
        out[mode] = (feats[m].mean(axis=0) if m.any() else None, int(m.sum()))
    return out


def load_purity(path: Path | None) -> dict:
    if not path or not Path(path).exists():
        return {}
    p = pd.read_csv(path)
    return (p.set_index("patient_id").tumor_nuclei / 100).to_dict()


def build(pool_csv: Path, features_dirs, cohort_csv: Path | None = None, purity_csv: Path | None = None):
    """features_dirs: one folder or a list; a patient found in several uses the first folder's file."""
    pool = pd.read_csv(pool_csv, dtype={"pid": str, "tss": str})
    dirs = [features_dirs] if isinstance(features_dirs, (str, Path)) else list(features_dirs)
    files = {}
    for d in dirs:
        for p in sorted(Path(d).glob("*.h5")):
            files.setdefault(p.name[:12], p)
    purity = load_purity(purity_csv)
    rows, vecs, counts = [], {m: [] for m in MODES}, {m: [] for m in MODES}
    for _, r in pool.iterrows():
        h5 = files.get(r.pid)
        if h5 is None:
            continue
        sv = slide_vectors(h5, purity.get(r.pid))
        if sv["matched"][0] is None:
            continue  # not a single tile with >= 50 tumour nuclei
        r = r.copy()
        r["purity"] = purity.get(r.pid, np.nan)
        # matched is the main vector; when no tile reaches ratio 0.7 the fixed-rule vector falls back to it
        r["tumor_fallback"] = int(sv["tumor"][0] is None)
        if sv["tumor"][0] is None:
            sv["tumor"] = sv["matched"]
        rows.append(r)
        for m in MODES:
            vecs[m].append(sv[m][0])
            counts[m].append(sv[m][1])
    pts = pd.DataFrame(rows).reset_index(drop=True)
    if cohort_csv and Path(cohort_csv).exists():
        coh = pd.read_csv(cohort_csv, dtype={"pid": str})[["pid", "split", "fold"]]
        pts = pts.merge(coh, on="pid", how="left")
    emb = {"pid": pts.pid.to_numpy()}
    for m in MODES:
        emb[f"vec_{m}"] = l2(np.stack(vecs[m]))
        emb[f"n_{m}"] = np.array(counts[m])
    return pts, emb


def save(out: Path, pts: pd.DataFrame, emb: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / "embeddings.npz", **emb)
    pts.to_csv(out / "patients.csv", index=False)


def load(out: Path):
    emb = dict(np.load(out / "embeddings.npz", allow_pickle=True))
    pts = pd.read_csv(out / "patients.csv", dtype={"pid": str, "tss": str})
    assert list(emb["pid"]) == list(pts.pid), "embeddings and patients.csv are out of order"
    return pts, emb
