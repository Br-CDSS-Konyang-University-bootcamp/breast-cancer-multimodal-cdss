"""판정 신뢰도 분석 (Step 5 · 1순위): 생검에 종양이 적게 찍히면 '저위험' 판정을 보류하면 더 안전한가

규칙 (2026-11-16, 결과를 보기 전에 정함)
1. 종양 면적 추정 (주석 없이 쓸 수 있는 값)
   - 학습 세트 슬라이드에서 종양 조각(종양 표시 안)과 비종양 조각(종양 표시에서 FAR 픽셀 이상 떨어진 조각)을
     슬라이드당 최대 PER 개씩 골라, 특징만으로 둘을 구분하는 로지스틱 회귀를 만든다.
   - 모든 슬라이드의 모든 조각에 적용 → 종양 확률 0.5 이상인 조각 비율 = 슬라이드별 '종양 추정 비율'.
   - 확인: 검증 · 테스트에서 추정 비율과 의사 종양 표시 비율의 순위 상관(Spearman).
2. 보류 기준 (검증 세트에서만 정함)
   - 최종 모델이 '저위험'이라고 한 환자 중 종양 추정 비율 < 기준이면 '판정 보류'.
   - 후보 기준 = 검증 저위험 환자의 종양 추정 비율 5 · 10 · … · 25번째 백분위수.
     보류 비율이 MAX_HOLD 이하인 후보 중 남은 저위험군의 NPV가 가장 높은 값 (같으면 보류가 적은 쪽).
3. 테스트에서는 정한 기준 그대로 적용하고, 보류 전후 NPV와 '보류한 환자 수'를 함께 보고한다.
4. 보조: 종양 추정 비율 중앙값 아래 / 위 두 묶음의 AUC, 놓친 환자(저위험인데 N+)의 종양 추정 비율.
한계: 테스트에서 놓친 환자는 3명 안팎이라, 결과는 통계적 증명이 아니라 '경향'으로 보고한다.

출력: outputs/reliability/{run}/
- tumor_estimate.csv : 슬라이드별 종양 추정 비율 · 의사 표시 비율 · 잉크 비율 · 조직 조각 수
- result.csv         : 검증 · 테스트별 보류 전후 결과

실행: python mil/reliability.py   (CPU 가능, 특징 읽기 포함 몇 분)
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR, COORDS_DIR, SUMMARY_CSV
from baselines.baseline_clinical import load_split
from wsi_pipeline.select_annotated import load_polygons, points_in_polygon
from mil.final import FINAL_RUN, encoder_of

PATCH = 256
FAR = 1024
PER = 50
MAX_HOLD = 0.25
EXCLUDE_TRAIN = {"125", "346", "572", "618", "732", "870"}   # 학습 제외 6장 (train_mil.py와 같음)


def min_edge_distance(pts, poly):
    """여러 점과 다각형 테두리 사이 최소 거리. pts (N, 2) → (N,)"""
    a, b = poly, np.roll(poly, -1, axis=0)                      # (E, 2)
    ab = b - a
    ap = pts[:, None, :] - a[None]                              # (N, E, 2)
    t = np.clip((ap * ab[None]).sum(-1) / ((ab ** 2).sum(-1)[None] + 1e-12), 0, 1)
    proj = a[None] + t[..., None] * ab[None]
    return np.linalg.norm(pts[:, None, :] - proj, axis=-1).min(axis=1)


def load_feats(pid, encoder):
    import h5py
    with h5py.File(OUT_DIR / f"features_{encoder}" / f"{pid}.h5", "r") as f:
        return f["features"][:].astype(np.float32)


def train_probe(train_pids, encoder, rng):
    """학습 세트에서 종양 / 비종양 조각 구분 모델"""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    X, y = [], []
    for pid in train_pids:
        polys = load_polygons(pid)
        if not polys:
            continue
        centers = pd.read_csv(COORDS_DIR / f"{pid}.csv")[["x", "y"]].to_numpy(dtype=float) + PATCH / 2
        inside = np.zeros(len(centers), bool)
        dist = np.full(len(centers), np.inf)
        for poly in polys:
            inside |= points_in_polygon(centers, poly)
            dist = np.minimum(dist, min_edge_distance(centers, poly))
        pos, neg = np.where(inside)[0], np.where(~inside & (dist >= FAR))[0]
        n = min(len(pos), len(neg), PER)
        if n == 0:
            continue
        f = load_feats(pid, encoder)
        for idx, lab in [(rng.choice(pos, n, replace=False), 1), (rng.choice(neg, n, replace=False), 0)]:
            X.append(f[idx])
            y.append(np.full(n, lab))
    X, y = np.concatenate(X), np.concatenate(y)
    print(f"종양 구분 모델 학습: 조각 {len(y)}개 (종양 {int(y.sum())}, 비종양 {int((y == 0).sum())})")
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, C=0.1)).fit(X, y)


def calibrated(p, prm):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return 1 / (1 + np.exp(-(prm["a"] * np.log(p / (1 - p)) + prm["b"])))


def npv_of(y, low):
    return (y[low] == 0).mean() if low.any() else np.nan


def summarize(name, y, p_cal, thr, est, cut):
    low = p_cal < thr
    hold = low & (est < cut)
    keep = low & ~hold
    return {"set": name, "n": len(y), "low_risk": int(low.sum()), "missed_N+": int((low & (y == 1)).sum()),
            "npv_before": round(npv_of(y, low), 3), "held": int(hold.sum()),
            "held_frac_of_low": round(hold.sum() / max(low.sum(), 1), 3),
            "held_N+": int((hold & (y == 1)).sum()), "low_after": int(keep.sum()),
            "missed_after": int((keep & (y == 1)).sum()), "npv_after": round(npv_of(y, keep), 3)}


def main():
    from scipy.stats import spearmanr
    from sklearn.metrics import roc_auc_score
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=FINAL_RUN)
    ap.add_argument("--encoder", default=None, help="종양 추정에 쓸 특징 (기본: --run 모델의 encoder)")
    args = ap.parse_args()
    args.encoder = args.encoder or encoder_of(args.run)
    rng = np.random.default_rng(0)
    out = OUT_DIR / "reliability" / args.run
    out.mkdir(parents=True, exist_ok=True)

    split = load_split()
    train = sorted([p for p, s in split.items() if s == "train" and p not in EXCLUDE_TRAIN], key=int)
    probe = train_probe(train, args.encoder, rng)

    ann = pd.read_csv(OUT_DIR / "annotated_v2" / "summary.csv", dtype={"pid": str}).set_index("pid")
    qual = pd.read_csv(SUMMARY_CSV, dtype={"pid": str}).set_index("pid")
    rows = []
    for pid in sorted(split, key=int):
        if split[pid] == "train":
            continue
        prob = probe.predict_proba(load_feats(pid, args.encoder))[:, 1]
        rows.append({"pid": pid, "split": split[pid], "tumor_est": round(float((prob >= 0.5).mean()), 4),
                     "tumor_annot": ann.loc[pid, "tumor_frac"] if ann.loc[pid, "status"] == "ok" else np.nan,
                     "ink_pct": qual.loc[pid, "ink_pct"], "n_patches": qual.loc[pid, "n_0.5"]})
    est = pd.DataFrame(rows)
    est.to_csv(out / "tumor_estimate.csv", index=False)
    for s in ["val", "test"]:
        e = est[(est["split"] == s)].dropna(subset=["tumor_annot"])
        r, _ = spearmanr(e["tumor_est"], e["tumor_annot"])
        print(f"{s}: 종양 추정 비율 중앙값 {e['tumor_est'].median():.1%} | 의사 표시 비율 중앙값 {e['tumor_annot'].median():.1%} | 순위 상관 {r:.2f}")

    prm = json.load(open(OUT_DIR / "calibration" / args.run / "params.json"))
    sets = {}
    for s in ["val", "test"]:
        pr = pd.read_csv(OUT_DIR / "mil" / args.run / f"{s}_pred.csv", dtype={"pid": str})
        m = pr.merge(est[["pid", "tumor_est"]], on="pid")
        sets[s] = (m["y"].to_numpy(), calibrated(m["p_mean"].to_numpy(), prm), m["tumor_est"].to_numpy())

    # 보류 기준: 검증 세트에서만
    y, pc, te = sets["val"]
    low = pc < prm["threshold"]
    cands = sorted(set(np.percentile(te[low], [5, 10, 15, 20, 25]).round(4)))
    best = None
    for c in cands:
        r = summarize("val", y, pc, prm["threshold"], te, c)
        if r["held_frac_of_low"] <= MAX_HOLD and (best is None or (r["npv_after"], -r["held"]) > (best[1]["npv_after"], -best[1]["held"])):
            best = (c, r)
    cut = best[0]
    print(f"\n보류 기준 (검증 세트에서 정함): 종양 추정 비율 < {cut:.1%}이면 '저위험 → 판정 보류'")

    res = [summarize(s, *sets[s][:2], prm["threshold"], sets[s][2], cut) for s in ["val", "test"]]
    pd.DataFrame(res).assign(cut=cut).to_csv(out / "result.csv", index=False)
    print("\n" + pd.DataFrame(res).to_string(index=False))

    y, pc, te = sets["test"]
    low = pc < prm["threshold"]
    missed = low & (y == 1)
    pct = [round((te < v).mean() * 100) for v in te[missed]]
    print(f"\n[테스트] 놓친 환자 {int(missed.sum())}명의 종양 추정 비율: {[f'{v:.1%}' for v in te[missed]]} "
          f"(테스트 전체 중 하위 {pct} 백분위)")
    med = np.median(te)
    for lab, g in [("종양 추정 적음 (중앙값 미만)", te < med), ("종양 추정 많음 (중앙값 이상)", te >= med)]:
        if y[g].min() != y[g].max():
            print(f"[테스트] {lab}: {int(g.sum())}명, AUC {roc_auc_score(y[g], pc[g]):.3f}")
    print("\n주의: 놓친 환자가 몇 명뿐이라 결과는 '경향'으로만 해석 · 저장 위치:", out)


if __name__ == "__main__":
    main()
