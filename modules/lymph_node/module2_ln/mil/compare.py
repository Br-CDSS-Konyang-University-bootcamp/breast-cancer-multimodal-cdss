"""모델 간 차이의 신뢰구간 — 같은 테스트 환자로 짝지어 비교 (paired bootstrap)

두 모델의 테스트 AUC 차이가 우연인지 본다. 환자를 복원추출로 다시 뽑을 때 두 모델에 같은 환자를 쓰므로,
환자 구성에서 오는 흔들림이 서로 상쇄되어 따로 잰 신뢰구간보다 정확하다.
고정 임계값(검증 세트에서 정한 값, outputs/calibration/*/params.json)이 있으면 그 지점의 특이도 · NPV 차이도 함께 본다.

읽는 법
- 차이의 95% 구간이 0을 포함하지 않으면 → 우연으로 보기 어려운 차이
- 0을 포함하면 → "차이가 있다고 말할 수 없음" (같다는 증명은 아님)

출력: outputs/compare/test_pairs.csv

실행: python mil/compare.py   (CPU, 1분 안쪽)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR

N_BOOT = 2000
# (보여 줄 이름, 예측 파일 종류, 이름) — 보정 결과 폴더 이름과 같다
MODELS = {
    "임상만(clin5)":     ("clinical", "clin5"),
    "사진·주석 영역":    ("mil", "tumor_hoptimus0"),
    "사진·조직 전체":    ("mil", "all_hoptimus0"),
    "사진+임상5":        ("mil", "all_hoptimus0_clin5"),
    "사진+임상8":        ("mil", "all_hoptimus0_clin8"),
    "사진·조직 전체(GenBio)": ("mil", "all_genbio"),     # 2026-11-30 encoder 비교 (PathoROB 강건성 상위)
}
PAIRS = [   # (A, B): A − B
    ("사진·조직 전체", "사진·주석 영역"),   # 차별점 ② 주석 없이
    ("사진·조직 전체", "임상만(clin5)"),    # 사진이 더해 주는 몫
    ("사진+임상5", "사진·조직 전체"),       # 임상 정보가 더해 주는 몫
    ("사진+임상5", "임상만(clin5)"),        # 최종 모델 vs 임상 비교 모델
    ("사진+임상8", "사진+임상5"),           # 임상 8개 vs 5개
    ("사진·조직 전체(GenBio)", "사진·조직 전체"),   # encoder: GenBio-PathFM vs H-optimus-0 (같은 설정)
]


def load_test(kind, name):
    if kind == "mil":
        f = OUT_DIR / "mil" / name / "test_pred.csv"
        if not f.exists():
            return None
        d = pd.read_csv(f, dtype={"pid": str})
        return d.set_index("pid")[["y", "p_mean"]].rename(columns={"p_mean": "p"})
    d = pd.read_csv(OUT_DIR / "baseline_clinical" / "predictions.csv", dtype={"pid": str})
    d = d[d["split"] == "test"]
    return d.set_index("pid")[["y", f"p_{name}"]].rename(columns={f"p_{name}": "p"})


def load_threshold(kind, name):
    """검증에서 정한 보정 공식과 임계값 → 보정 전 확률에 적용할 함수. 없으면 None"""
    f = OUT_DIR / "calibration" / (name if kind == "mil" else f"clinical_{name}") / "params.json"
    if not f.exists():
        return None
    prm = json.load(open(f))
    def flag(p):
        p = np.clip(p, 1e-6, 1 - 1e-6)
        pc = 1 / (1 + np.exp(-(prm["a"] * np.log(p / (1 - p)) + prm["b"])))
        return pc >= prm["threshold"]
    return flag


def spec_npv(y, flag):
    tn = ((~flag) & (y == 0)).sum()
    fn = ((~flag) & (y == 1)).sum()
    return tn / max((y == 0).sum(), 1), tn / max(tn + fn, 1)


def main():
    from sklearn.metrics import roc_auc_score
    preds = {k: load_test(*v) for k, v in MODELS.items()}
    flags = {k: load_threshold(*v) for k, v in MODELS.items()}
    missing = [k for k, v in preds.items() if v is None]
    if missing:
        print("테스트 예측이 없어 건너뜀:", missing)

    rng = np.random.default_rng(0)
    rows = []
    for a, b in PAIRS:
        if preds[a] is None or preds[b] is None:
            continue
        m = pd.merge(preds[a], preds[b], left_index=True, right_index=True, suffixes=("_a", "_b"))
        assert (m["y_a"] == m["y_b"]).all(), "두 모델의 정답이 다름 (환자 순서 · 라벨 확인)"
        y, pa, pb = m["y_a"].to_numpy(), m["p_a"].to_numpy(), m["p_b"].to_numpy()
        fa = flags[a](pa) if flags[a] else None
        fb = flags[b](pb) if flags[b] else None

        d_auc = roc_auc_score(y, pa) - roc_auc_score(y, pb)
        boot = {"auc": [], "spec": [], "npv": []}
        for _ in range(N_BOOT):
            i = rng.integers(0, len(y), len(y))
            if y[i].min() == y[i].max():
                continue
            boot["auc"].append(roc_auc_score(y[i], pa[i]) - roc_auc_score(y[i], pb[i]))
            if fa is not None and fb is not None:
                sa, na = spec_npv(y[i], fa[i])
                sb, nb = spec_npv(y[i], fb[i])
                boot["spec"].append(sa - sb)
                boot["npv"].append(na - nb)
        row = {"A": a, "B": b, "n": len(y), "auc_A": round(roc_auc_score(y, pa), 3), "auc_B": round(roc_auc_score(y, pb), 3)}
        for key, point in [("auc", d_auc)] + ([("spec", spec_npv(y, fa)[0] - spec_npv(y, fb)[0]),
                                                ("npv", spec_npv(y, fa)[1] - spec_npv(y, fb)[1])] if boot["spec"] else []):
            v = np.array(boot[key])
            lo, hi = np.percentile(v, [2.5, 97.5])
            p = min(1.0, 2 * min((v <= 0).mean(), (v >= 0).mean()))
            row.update({f"d_{key}": round(point, 3), f"d_{key}_ci": f"{lo:+.3f} ~ {hi:+.3f}", f"p_{key}": round(p, 3),
                        f"{key}_결론": "차이 있음" if lo > 0 or hi < 0 else "차이 있다고 말할 수 없음"})
        rows.append(row)

    out = OUT_DIR / "compare"
    out.mkdir(parents=True, exist_ok=True)
    res = pd.DataFrame(rows)
    res.to_csv(out / "test_pairs.csv", index=False)
    pd.set_option("display.width", 200)
    print(f"\n===== 테스트 세트 짝지은 비교 (bootstrap {N_BOOT}회, A − B) =====")
    for r in rows:
        print(f"\n[{r['A']}] − [{r['B']}]  (환자 {r['n']}명)")
        print(f"  AUC   {r['auc_A']:.3f} − {r['auc_B']:.3f} = {r['d_auc']:+.3f}  (95% 구간 {r['d_auc_ci']}, p={r['p_auc']})  → {r['auc_결론']}")
        if "d_spec" in r:
            print(f"  특이도 차이 {r['d_spec']:+.3f} ({r['d_spec_ci']}) → {r['spec_결론']}")
            print(f"  NPV   차이 {r['d_npv']:+.3f} ({r['d_npv_ci']}) → {r['npv_결론']}")
    print("\n저장:", out / "test_pairs.csv")


if __name__ == "__main__":
    main()
