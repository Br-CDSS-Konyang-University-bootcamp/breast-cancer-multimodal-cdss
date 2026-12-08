"""TCGA 외부 검증: encoder 두 개를 같은 환자끼리 비교 (짝지은 bootstrap, 정식 결과는 각자 그대로)

입력: outputs/tcga/eval/predictions.csv (H-optimus-0), outputs/tcga/eval_{encoder}/predictions.csv
출력: AUC · 민감도 · 특이도 · NPV 차이(B − A)의 95% 구간 (각자 BCNB 검증에서 정한 임계값 그대로)
실행: python tcga/compare_encoders.py --b genbio
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR

TCGA_DIR = OUT_DIR / "tcga"

N_BOOT = 2000


def rates(y, flag):
    tp, fn = ((flag == 1) & (y == 1)).sum(), ((flag == 0) & (y == 1)).sum()
    tn, fp = ((flag == 0) & (y == 0)).sum(), ((flag == 1) & (y == 0)).sum()
    return {"sens": tp / max(tp + fn, 1), "spec": tn / max(tn + fp, 1), "npv": tn / max(tn + fn, 1)}


def main():
    from sklearn.metrics import roc_auc_score
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", default="hoptimus0")
    ap.add_argument("--b", default="genbio")
    args = ap.parse_args()
    path = lambda e: TCGA_DIR / ("eval" if e == "hoptimus0" else f"eval_{e}") / "predictions.csv"
    a = pd.read_csv(path(args.a))[["pid", "y", "p_mean", "flag"]]
    b = pd.read_csv(path(args.b))[["pid", "y", "p_mean", "flag"]]
    m = a.merge(b, on="pid", suffixes=("_a", "_b"))
    assert (m["y_a"] == m["y_b"]).all(), "라벨이 다름"
    y = m["y_a"].to_numpy()
    pa, pb, fa, fb = (m[c].to_numpy() for c in ["p_mean_a", "p_mean_b", "flag_a", "flag_b"])

    point = {"auc": roc_auc_score(y, pb) - roc_auc_score(y, pa)}
    ra, rb = rates(y, fa), rates(y, fb)
    point.update({k: rb[k] - ra[k] for k in ra})
    rng = np.random.default_rng(0)
    boot = {k: [] for k in point}
    for _ in range(N_BOOT):
        i = rng.integers(0, len(y), len(y))
        if y[i].min() == y[i].max():
            continue
        boot["auc"].append(roc_auc_score(y[i], pb[i]) - roc_auc_score(y[i], pa[i]))
        ra, rb = rates(y[i], fa[i]), rates(y[i], fb[i])
        for k in ra:
            boot[k].append(rb[k] - ra[k])
    print(f"\n===== TCGA 짝지은 비교: [{args.b}] − [{args.a}] (환자 {len(y)}명, bootstrap {N_BOOT}회) =====")
    print(f"AUC {roc_auc_score(y, pa):.3f} → {roc_auc_score(y, pb):.3f}")
    for k, lab in [("auc", "AUC"), ("sens", "민감도"), ("spec", "특이도"), ("npv", "NPV")]:
        lo, hi = np.percentile(boot[k], [2.5, 97.5])
        print(f"  {lab:5s} 차이 {point[k]:+.3f} (95% 구간 {lo:+.3f} ~ {hi:+.3f}) → "
              f"{'차이 있음' if lo > 0 or hi < 0 else '차이 있다고 말할 수 없음'}")
    print("민감도 · 특이도 · NPV는 각자 BCNB 검증에서 정한 임계값 기준 (TCGA에서는 둘 다 보정이 맞지 않음)")


if __name__ == "__main__":
    main()
