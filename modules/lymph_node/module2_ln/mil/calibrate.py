"""정직한 확률: 확률 보정 + 민감도 90% 임계값 고정 (검증 세트에서 정하고, 테스트에는 그대로 적용)

왜 보정이 필요한가
- MIL은 N+가 적은 걸 메우려고 가중 손실로 학습했기 때문에, 확률이 실제 전이 비율보다 높게 나오는 쪽으로 치우친다.
- 그래서 온도 하나만 바꾸는 temperature scaling보다, 기울기와 절편을 함께 맞추는 Platt 보정(로짓에 a·x + b)을 기본으로 쓴다.
  (temperature scaling 결과도 비교용으로 같이 출력)

입력
- MIL      : outputs/mil/{run}/val_pred.csv (· test_pred.csv), 열 p_mean (시드 평균)
- 임상 비교 모델: outputs/baseline_clinical/predictions.csv, 열 p_clin5 등 (--clinical clin5)

출력: outputs/calibration/{이름}/
- params.json      : 보정 방법 · a · b · T, 고정 임계값(보정된 확률 기준)
- result.csv       : 세트별 AUC · Brier · ECE(보정 전/후), 고정 임계값에서 민감도 · 특이도 · NPV
- reliability_val.png / reliability_test.png : 보정 곡선 (보정 전 / 후, 그림 글자는 영어). matplotlib이 없으면 건너뜀

실행 예
  python mil/calibrate.py --run all_hoptimus0                 # 검증 세트에서 보정 · 임계값 정하기
  python mil/calibrate.py --clinical clin5
  python mil/calibrate.py --run all_hoptimus0 --eval-test     # 마지막에: 정해 둔 값 그대로 테스트 계산
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR
from baselines.baseline_clinical import threshold_for_sensitivity, metrics_at, auc_ci

TARGET_SENS = 0.90
EPS = 1e-6


def logit(p):
    p = np.clip(p, EPS, 1 - EPS)
    return np.log(p / (1 - p))


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


def fit_platt(p, y):
    """로짓에 a·x + b를 맞춘다 (로지스틱 회귀, 정규화 없음)"""
    from sklearn.linear_model import LogisticRegression
    m = LogisticRegression(C=1e6, max_iter=1000).fit(logit(p)[:, None], y)
    return float(m.coef_[0, 0]), float(m.intercept_[0])


def fit_temperature(p, y):
    """로짓을 T로 나눈다. 음의 로그우도가 가장 작은 T를 격자 탐색"""
    z = logit(p)
    best = min(np.exp(np.linspace(np.log(0.1), np.log(10), 400)),
               key=lambda T: -np.mean(y * np.log(sigmoid(z / T) + EPS) + (1 - y) * np.log(1 - sigmoid(z / T) + EPS)))
    return float(best)


def ece(y, p, bins=10):
    """확률 구간 10개에서 '예측 평균'과 '실제 비율' 차이의 가중 평균 (0에 가까울수록 정직)"""
    idx = np.minimum((p * bins).astype(int), bins - 1)
    return float(sum(abs(p[idx == b].mean() - y[idx == b].mean()) * (idx == b).mean() for b in range(bins) if (idx == b).any()))


def brier(y, p):
    return float(np.mean((p - y) ** 2))


def load(args):
    if args.run:
        d = OUT_DIR / "mil" / args.run
        val = pd.read_csv(d / "val_pred.csv")
        test = pd.read_csv(d / "test_pred.csv") if (d / "test_pred.csv").exists() else None
        col = "p_mean"
        name = args.run
    else:
        pr = pd.read_csv(OUT_DIR / "baseline_clinical" / "predictions.csv")
        val, test = pr[pr["split"] == "val"], pr[pr["split"] == "test"]
        col = f"p_{args.clinical}"
        name = f"clinical_{args.clinical}"
    get = lambda df: (df["y"].to_numpy().astype(int), df[col].to_numpy()) if df is not None else None
    return name, get(val), get(test)


def plot(curves, path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib이 없어 그림은 건너뜀 (pip install matplotlib)")
        return
    fig, ax = plt.subplots(figsize=(4.5, 4.5))
    ax.plot([0, 1], [0, 1], "--", color="gray", lw=1, label="perfect")
    for label, (y, p) in curves.items():
        idx = np.minimum((p * 10).astype(int), 9)
        xs = [p[idx == b].mean() for b in range(10) if (idx == b).sum() >= 5]
        ys = [y[idx == b].mean() for b in range(10) if (idx == b).sum() >= 5]
        ax.plot(xs, ys, "o-", label=label)
    ax.set_xlabel("predicted probability (bin mean)")
    ax.set_ylabel("observed N+ rate")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    print("그림:", path)


def row(split, stage, y, p, t):
    a, lo, hi = auc_ci(y, p)
    m = metrics_at(y, p, t) if t is not None else {"sens": np.nan, "spec": np.nan, "npv": np.nan}
    return {"set": split, "stage": stage, "n": len(y), "n_pos": int(y.sum()), "auc": round(a, 3),
            "auc_ci": f"{lo:.3f}–{hi:.3f}", "brier": round(brier(y, p), 4), "ece": round(ece(y, p), 4),
            "mean_p": round(float(p.mean()), 3), "real_rate": round(float(y.mean()), 3),
            "sens": round(m["sens"], 3), "spec": round(m["spec"], 3), "npv": round(m["npv"], 3)}


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--run", help="outputs/mil 아래 폴더 이름 (예: all_hoptimus0)")
    g.add_argument("--clinical", help="임상 비교 모델 열 이름 (예: clin5)")
    ap.add_argument("--eval-test", action="store_true", help="검증에서 정해 둔 보정 · 임계값을 테스트에 그대로 적용")
    args = ap.parse_args()

    name, val, test = load(args)
    out = OUT_DIR / "calibration" / name
    out.mkdir(parents=True, exist_ok=True)

    if not args.eval_test:
        y, p = val
        a, b = fit_platt(p, y)
        T = fit_temperature(p, y)
        pc = sigmoid(a * logit(p) + b)
        t = threshold_for_sensitivity(y, pc, TARGET_SENS)
        json.dump({"method": "platt", "a": a, "b": b, "T": T, "threshold": t, "target_sens": TARGET_SENS,
                   "source": name}, open(out / "params.json", "w"), indent=2, ensure_ascii=False)
        pt = sigmoid(logit(p) / T)
        res = pd.DataFrame([row("val", "보정 전", y, p, None),
                            row("val", "temperature", y, pt, None),
                            row("val", "Platt (사용)", y, pc, t)])
        res.to_csv(out / "result.csv", index=False)
        plot({"before": (y, p), "after Platt": (y, pc)}, out / "reliability_val.png")
        print(f"\n[{name}] 검증 세트 {len(y)}명 (N+ {int(y.sum())}) — 보정 a={a:.3f}, b={b:.3f} (온도 T={T:.2f})")
        print(f"고정 임계값 (보정된 확률, 검증 민감도 ≥ {TARGET_SENS:.0%}): {t:.3f}")
        print(res.to_string(index=False))
        print("\n주의: 검증 세트의 보정 후 값은 같은 데이터로 맞췄으므로 좋게 나오는 게 당연함. 진짜 평가는 --eval-test")
        return

    if test is None:
        sys.exit("테스트 예측이 없습니다. MIL은 먼저 train_mil.py --eval-test를 실행하세요")
    prm = json.load(open(out / "params.json"))
    y, p = test
    pc = sigmoid(prm["a"] * logit(p) + prm["b"])
    res = pd.DataFrame([row("test", "보정 전", y, p, None), row("test", "Platt (검증에서 정한 값)", y, pc, prm["threshold"])])
    res.to_csv(out / "result_test.csv", index=False)
    plot({"before": (y, p), "after Platt": (y, pc)}, out / "reliability_test.png")
    print(f"\n[{name}] 테스트 세트 {len(y)}명 (N+ {int(y.sum())}) — 검증에서 정한 보정 · 임계값 {prm['threshold']:.3f} 그대로")
    print(res.to_string(index=False))


if __name__ == "__main__":
    main()
