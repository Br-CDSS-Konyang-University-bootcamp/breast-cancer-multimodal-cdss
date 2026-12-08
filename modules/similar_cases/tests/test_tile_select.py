"""Tile selection rules (same as the team's module 1 tile_sets.select)."""
import numpy as np

from retrieval.db import select


def test_tumor_rule_needs_ratio_and_50_tumour_nuclei():
    tr = np.array([0.9, 0.9, 0.6, 0.75])
    nc = np.array([100, 40, 200, 70])          # tumour nuclei: 90, 36, 120, 52
    assert list(select(tr, nc, "tumor")) == [True, False, False, True]


def test_matched_stops_before_pooled_ratio_drops_below_target():
    tr = np.array([0.95, 0.90, 0.85, 0.50, 0.30])
    nc = np.array([100, 100, 100, 100, 200])   # tumour nuclei 95, 90, 85, 50, 60
    keep = select(tr, nc, "matched", purity=0.70)
    # pooled: .95, .925, .90, .80, then (320/600)=.53 < .70 -> first four
    assert list(keep) == [True, True, True, True, False]


def test_matched_default_target_is_80_percent():
    tr = np.array([0.95, 0.85, 0.60])
    nc = np.array([100, 100, 100])             # pooled .95, .90, .80 -> all three at 0.8
    assert select(tr, nc, "matched").sum() == 3
    assert select(tr, nc, "matched", purity=0.85).sum() == 2


def test_matched_keeps_at_least_one_tile():
    tr = np.array([0.55, 0.52])
    nc = np.array([100, 100])
    assert select(tr, nc, "matched", purity=0.9).sum() == 1
