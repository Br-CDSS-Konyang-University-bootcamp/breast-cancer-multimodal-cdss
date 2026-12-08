"""Search logic on a tiny made-up DB (no files, no BLAS)."""
import numpy as np
import pandas as pd

from retrieval.db import l2
from retrieval.search import candidates, search


def tiny_db():
    db = pd.DataFrame({
        "pid": [f"P{i}" for i in range(8)],
        "subtype": ["HR+/HER2-"] * 6 + ["TNBC"] * 2,
        "pt_group": ["T1", "T1", "T1", "T2", "T2", "T1", "T1", "T1"],
        "pn_group": ["N0", "N0", "N1", "N0", "N0", "N0", "N0", "N0"],
    })
    vecs = l2(np.array([[1, 0], [0.9, 0.1], [1, 0], [0, 1], [0.1, 0.9], [0.5, 0.5], [1, 0], [1, 0]], dtype=np.float32))
    return db, vecs


def test_filter_keeps_same_subtype_pt_pn():
    db, _ = tiny_db()
    q = {"subtype": "HR+/HER2-", "pt_group": "T1", "pn_group": "N0"}
    mask, used = candidates(db, q, k=2)
    assert used == ["subtype", "pt_group", "pn_group"]
    assert list(db.pid[mask]) == ["P0", "P1", "P5"]


def test_relax_pt_first_never_subtype():
    db, _ = tiny_db()
    q = {"subtype": "HR+/HER2-", "pt_group": "T1", "pn_group": "N0"}
    mask, used = candidates(db, q, k=5)  # only 3 match all filters -> drop pT -> 5 (P0,P1,P3,P4,P5)
    assert used == ["subtype", "pn_group"]
    assert "P6" not in set(db.pid[mask]) and mask.sum() == 5


def test_rank_by_cosine_inside_filter():
    db, vecs = tiny_db()
    q = {"subtype": "HR+/HER2-", "pt_group": "T1", "pn_group": "N0"}
    idx, _ = search(db, vecs, q, vecs[0], k=3)
    assert list(db.pid[idx]) == ["P0", "P1", "P5"]


def test_wider_filter_sets():
    db, _ = tiny_db()
    q = {"subtype": "HR+/HER2-", "pt_group": "T1", "pn_group": "N0"}
    mask, used = candidates(db, q, k=2, filters=["subtype", "pn_group"])
    assert used == ["subtype", "pn_group"] and mask.sum() == 5      # P0,P1,P3,P4,P5
    mask, used = candidates(db, q, k=2, filters=["subtype"])
    assert used == ["subtype"] and mask.sum() == 6


def test_allowed_excludes_other_rows():
    db, vecs = tiny_db()
    q = {"subtype": "HR+/HER2-", "pt_group": "T1", "pn_group": "N0"}
    allowed = np.array([False] + [True] * 7)  # query's own hospital removed
    idx, _ = search(db, vecs, q, vecs[0], k=2, allowed=allowed)
    assert "P0" not in set(db.pid[idx])
