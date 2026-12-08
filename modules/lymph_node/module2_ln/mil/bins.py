"""3구간 확률 만들기: 이진 모델의 전이 확률 + 3구간 모델의 'N+ 중 3개 이상' 비율 (검증 세트에서 보정, 테스트에 그대로 적용)

왜 합치나
- 화면의 전이 확률(p_node_positive)과 판정은 이미 확정한 이진 모델(all_hoptimus0_clin5)에서 나온다.
- 3구간 모델의 확률을 따로 보여 주면 "전이 확률 14%인데 N0 확률은 50%"처럼 서로 안 맞는 숫자가 나올 수 있다.
- 그래서 3구간 모델에서는 'N+라면 3개 이상일 비율' q만 가져온다.
    P(N0)          = 1 − p
    P(N+ 1–2개)    = p × (1 − q)
    P(N+ 3개 이상) = p × q
  p = 보정된 이진 확률, q = 보정된 3개 이상 비율. 세 값의 합은 1이고 P(N0)는 화면의 전이 확률과 항상 맞는다.

규칙 (2026-11-17, 결과를 보기 전에 정함)
- q의 원래 값 = 3구간 모델의 p2 / (p1 + p2). 가중 손실 때문에 치우쳐 있으므로,
  검증 세트의 N+ 환자만으로 Platt 보정(로짓에 a·x + b, 목표 = 3개 이상 여부)을 맞춘다.
- 3구간은 판정을 바꾸지 않는 '참고 확률'이다. 3개 이상 경고 같은 새 임계값은 만들지 않는다.
- 테스트는 --eval-test일 때만, 검증에서 정한 a · b 그대로.

보고하는 값
- N+ 환자 안에서 3개 이상 vs 1–2개 AUC (q가 둘을 가르는 힘)
- 3개 이상 vs 나머지 AUC, 3구간 macro AUC (합친 확률 vs 3구간 모델 확률 그대로)
- 구간별 평균 예측 확률 vs 실제 비율 (보정이 맞는지)
한계: 3개 이상 환자가 검증 · 테스트에 수십 명뿐이라 구간이 넓다.

출력: outputs/bins/{run}/params.json, result_{split}.csv, bins_{split}.csv (환자별 3구간 확률)

실행: python mil/bins.py              # 검증 세트에서 보정
      python mil/bins.py --eval-test  # 마지막에 테스트
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR
from mil.calibrate import logit, sigmoid, fit_platt

N_BOOT = 2000


def load(run, split, prm):
    b = pd.read_csv(OUT_DIR / "mil" / run / f"{split}_pred.csv", dtype={"pid": str})[["pid", "y", "p_mean"]]
    t = pd.read_csv(OUT_DIR / "mil3" / run / f"{split}_pred.csv", dtype={"pid": str})
    m = b.merge(t[["pid", "y3", "p0_mean", "p1_mean", "p2_mean"]], on="pid", validate="one_to_one")
    assert len(m) == len(b) == len(t), "이진 · 3구간 예측의 환자가 다름"
    assert ((m["y3"] > 0).astype(int) == m["y"]).all(), "라벨이 맞지 않음"
    m["p_bin"] = sigmoid(prm["a"] * logit(m["p_mean"].to_numpy()) + prm["b"])
    m["q_raw"] = m["p2_mean"] / (m["p1_mean"] + m["p2_mean"])
    return m


def combine(m, a, b):
    q = sigmoid(a * logit(m["q_raw"].to_numpy()) + b)
    p = m["p_bin"].to_numpy()
    return np.stack([1 - p, p * (1 - q), p * q], axis=1), q


def auc_boot(y, s, rng):
    from sklearn.metrics import roc_auc_score
    a = roc_auc_score(y, s)
    v = []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(y), len(y))
        if y[i].min() != y[i].max():
            v.append(roc_auc_score(y[i], s[i]))
    lo, hi = np.percentile(v, [2.5, 97.5])
    return f"{a:.3f} ({lo:.3f}–{hi:.3f})"


def report(m, P, q, split):
    from sklearn.metrics import roc_auc_score
    rng = np.random.default_rng(0)
    y3 = m["y3"].to_numpy()
    raw = m[["p0_mean", "p1_mean", "p2_mean"]].to_numpy()
    pos = y3 > 0
    rows = [
        {"항목": "N+ 안에서 3개 이상 vs 1–2개 (q)", "n": int(pos.sum()), "값": auc_boot((y3[pos] == 2).astype(int), q[pos], rng)},
        {"항목": "3개 이상 vs 나머지 · 합친 확률", "n": len(y3), "값": auc_boot((y3 == 2).astype(int), P[:, 2], rng)},
        {"항목": "3개 이상 vs 나머지 · 3구간 모델 그대로", "n": len(y3), "값": auc_boot((y3 == 2).astype(int), raw[:, 2], rng)},
        {"항목": "3구간 macro AUC · 합친 확률", "n": len(y3), "값": f"{roc_auc_score(y3, P, multi_class='ovr', average='macro'):.3f}"},
        {"항목": "3구간 macro AUC · 3구간 모델 그대로", "n": len(y3), "값": f"{roc_auc_score(y3, raw / raw.sum(1, keepdims=True), multi_class='ovr', average='macro'):.3f}"},
    ]
    names = ["N0", "N+ 1–2개", "N+ 3개 이상"]
    for k in range(3):
        rows.append({"항목": f"{names[k]}: 평균 예측 확률 vs 실제 비율", "n": int((y3 == k).sum()),
                     "값": f"{P[:, k].mean():.1%} vs {(y3 == k).mean():.1%}"})
    res = pd.DataFrame(rows)
    print(f"\n===== 3구간 ({split}) =====")
    print(res.to_string(index=False))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="all_hoptimus0_clin5")
    ap.add_argument("--eval-test", action="store_true")
    args = ap.parse_args()
    prm = json.load(open(OUT_DIR / "calibration" / args.run / "params.json"))
    out = OUT_DIR / "bins" / args.run
    out.mkdir(parents=True, exist_ok=True)

    if args.eval_test:
        bp = json.load(open(out / "params.json"))
        split = "test"
    else:
        v = load(args.run, "val", prm)
        pos = v["y3"] > 0
        a, b = fit_platt(v.loc[pos, "q_raw"].to_numpy(), (v.loc[pos, "y3"] == 2).astype(int).to_numpy())
        bp = {"a": a, "b": b, "fit_on": "val N+", "n_fit": int(pos.sum()), "n_3plus": int((v["y3"] == 2).sum()),
              "binary_run": args.run, "rule": "P(N0)=1-p, P(1-2)=p(1-q), P(>=3)=pq"}
        json.dump(bp, open(out / "params.json", "w"), ensure_ascii=False, indent=2)
        print(f"q 보정 (검증 N+ {bp['n_fit']}명, 그중 3개 이상 {bp['n_3plus']}명): a = {a:.3f}, b = {b:.3f}")
        split = "val"

    m = load(args.run, split, prm)
    P, q = combine(m, bp["a"], bp["b"])
    report(m, P, q, split).to_csv(out / f"result_{split}.csv", index=False)
    pd.DataFrame({"pid": m["pid"], "y3": m["y3"], "p_n0": P[:, 0].round(4), "p_n1_2": P[:, 1].round(4),
                  "p_n3plus": P[:, 2].round(4)}).to_csv(out / f"bins_{split}.csv", index=False)
    print("저장 위치:", out)


if __name__ == "__main__":
    main()
