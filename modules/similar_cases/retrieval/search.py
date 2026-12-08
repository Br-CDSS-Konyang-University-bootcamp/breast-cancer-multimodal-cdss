"""Filter-then-rank search (pilot §8).

1. Keep DB patients with the same values as the query on the filter columns
   (default: subtype, pT group, pN group).
2. If fewer than k remain, drop the pT condition, then the pN condition. Subtype is never dropped.
3. Rank the remaining patients by cosine similarity of their H&E embedding to the query's.

Filter sets (FILTER_SETS) let the evaluation compare narrower and wider filters:
    full     subtype + pT + pN   (default)
    pn       subtype + pN
    subtype  subtype only

Similarity is computed element-wise (no BLAS), so it also runs on PCs where numpy's matrix
multiply is blocked.
"""
import numpy as np
import pandas as pd

FILTERS = ["subtype", "pt_group", "pn_group"]
RELAX_ORDER = ["pt_group", "pn_group"]  # dropped in this order when too few candidates
FILTER_SETS = {"full": FILTERS, "pn": ["subtype", "pn_group"], "subtype": ["subtype"]}


def candidates(db: pd.DataFrame, query: dict, k: int, allowed: np.ndarray | None = None,
               filters: list[str] | None = None):
    """Boolean mask of DB rows that pass the filters, and the filters actually used."""
    base = np.ones(len(db), dtype=bool) if allowed is None else allowed.copy()
    used = list(filters or FILTERS)
    for drop in [None] + RELAX_ORDER:
        if drop:
            if drop not in used:
                continue
            used.remove(drop)
        mask = base.copy()
        for f in used:
            mask &= (db[f] == query[f]).to_numpy()
        if mask.sum() >= k:
            return mask, used
    return mask, used


def cosine(vecs: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Vectors are already L2-normalised."""
    return (vecs * q[None, :]).sum(axis=1)


def search(db: pd.DataFrame, vecs: np.ndarray | None, query: dict, q_vec: np.ndarray | None, k: int = 5,
           allowed: np.ndarray | None = None, use_filter: bool = True, filters: list[str] | None = None):
    """Indices of the k nearest DB patients, best first, and the filters used.

    vecs/q_vec = None ranks the filtered candidates in DB order (used only to build baselines).
    """
    if use_filter:
        mask, used = candidates(db, query, k, allowed, filters)
    else:
        mask = np.ones(len(db), dtype=bool) if allowed is None else allowed.copy()
        used = []
    idx = np.flatnonzero(mask)
    if vecs is not None and len(idx):
        sims = cosine(vecs[idx], q_vec)
        idx = idx[np.argsort(-sims, kind="stable")]
    return idx[:k], used
