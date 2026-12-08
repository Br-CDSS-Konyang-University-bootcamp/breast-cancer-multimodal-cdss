import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from eval_outcomes import auc, c_index, spearman  # noqa: E402


def test_spearman_ignores_index_labels():
    a = np.array([1.0, 2.0, 3.0, 4.0])
    b = pd.Series([10.0, 20.0, 30.0, 40.0], index=[7, 3, 9, 1])  # subset of a bigger table
    assert spearman(a, b) == 1.0


def test_spearman_skips_missing():
    assert spearman([1, 2, np.nan, 4], [1, 2, 3, 4]) == 1.0


def test_auc_and_c_index_basic():
    assert auc([0.9, 0.8, 0.1, 0.2], [1, 1, 0, 0]) == 1.0
    assert auc([0.5, 0.5], [1, 0]) == 0.5
    # earlier event has the higher risk -> 1.0
    assert c_index([0.9, 0.5, 0.1], [10, 20, 30], [1, 1, 0]) == 1.0
